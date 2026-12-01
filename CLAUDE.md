# SovereignStripe: Multi-Cloud Striped Storage Gateway

Cloud Computing course project (RVCE, IS355TBD). A gateway that encrypts files,
erasure-codes them with Reed–Solomon RS(4,2), and spreads the shards across
several storage providers so that any one provider can fail without data loss,
and no provider ever holds readable data.

## Tech stack
- Python 3.11+, FastAPI, asyncio
- Crypto: `cryptography` (AES-256-GCM), `argon2-cffi` (Argon2id)
- Erasure coding: `zfec` (use `zfec.easyfec`)
- Storage: `aioboto3` for S3-compatible providers (MinIO, Cloudflare R2); Google Drive API later
- Metadata: PostgreSQL + SQLAlchemy (async); SQLite is fine for early tests
- Workers: APScheduler
- Tests: pytest, pytest-asyncio, Hypothesis
- Deployment: Docker Compose (gateway, postgres, 3x MinIO, toxiproxy)

## Repository layout
```
gateway/
  service.py    FileService: upload/download/delete orchestration (pipeline + placer + repo)
  settings.py   env/.env settings
  api/          routes.py, auth.py
  core/         chunker.py, crypto.py, erasure.py, pipeline.py
  placement/    policy.py, placer.py, scorer.py
  providers/    base.py, s3_compat.py, gdrive.py, registry.py
  workers/      health.py, scrubber.py, rebalancer.py, gc.py
  db/           models.py, repo.py
  config/       providers.yaml, policies.yaml
dashboard/
deploy/         docker-compose.yml, toxiproxy.json
tests/          unit/, integration/, chaos/
bench/
```

## Core design (do not change without discussion)
- Files are split into segments; never load a whole file into memory. Size-adaptive
  (chunker.choose_segment_size, approved 2026-12-03): 4 MiB, or 16 MiB for files > 64 MiB
  (4x fewer requests on per-request-billed clouds); chosen from the upload's size hint and
  stored in `files.segment_size` (old rows NULL = 4 MiB). Downloads don't need it: each segment
  row stores its own length. FIXED_SEGMENT_MB=1/4/16 forces a size for benchmarks.
- Envelope encryption:
  - Random 256-bit DEK per file; random 4-byte nonce prefix per file.
  - Each segment: AES-256-GCM, nonce = prefix (4 B) + seg_index (8 B big-endian).
  - AAD = file_id bytes + seg_index (8 B) + is_last (1 B) — prevents reordering and truncation.
  - DEK wrapped with a KEK (AES-GCM, random nonce, AAD b"dek-wrap"); KEK derived from an
    admin passphrase via Argon2id. Only the wrapped DEK is stored. KEK never persisted.
  - files.content_hmac uses an HMAC-SHA256 key derived from the KEK with HKDF-SHA256
    (`cryptography` library), info=b"content-hmac". Never use the KEK directly for anything
    other than DEK wrapping; every other key is derived via HKDF with its own info label.
  - File names are stored only as `files.name_ct` = AES-GCM(HKDF(KEK, info=b"file-name"),
    name, AAD = b"file-name" + file_id), so a name cannot be moved to another row. The API
    decrypts via `FileService.name_of`. Old databases are migrated at startup (plaintext
    `name` column encrypted, then dropped). File sizes are NOT hidden (shard sizes reveal them).
- Encrypt FIRST, then erasure-code the ciphertext. Never the other way round.
- RS(4,2): k=4 data shards, m=2 parity shards; any 4 of 6 rebuild a segment.
- Each shard: SHA-256 fingerprint stored; object key = random UUID (no file names in the cloud).
- Placement rule: at most m shards of any segment on one provider.
- Metadata is write-ahead: rows inserted as PENDING before upload; file becomes ACTIVE
  (6/6 shards), DEGRADED (>= k+1, repair queued), or upload rolls back.
- Upload re-routing: a failed shard upload (after retries) is re-routed to any provider
  still under the m-shards-per-segment cap. With 3 providers there is no valid target, so
  re-routing is a no-op there; it works automatically once a 4th provider is configured.
  After re-routing: every segment >= k+1 shards stored -> DEGRADED + repair queued;
  any segment < k+1 -> roll back (delete uploaded shards) and return an error.
- On download: fetch k shards in parallel, verify SHA-256, decode, then decrypt (tag check).
  A failed fetch, failed hash or InvalidTag = treat shard as missing, fall back to the
  remaining shards, log CORRUPT for hash/tag failures.
- Scrubber (gateway/workers/scrubber.py): quick = HEAD each STORED shard, deep = download +
  SHA-256. Rebuilds MISSING/CORRUPT shards WITHOUT any key (RS decode of verified shards ->
  re-encode -> rebuilt shard must match its stored SHA-256), same provider first, else any
  provider under the cap. An unreachable provider is NOT data loss (its shards are left alone).
  Before re-pointing a shard row elsewhere, the old location is written to `orphans` (for the GC).
  DEGRADED -> ACTIVE when every shard is STORED again. Runs on APScheduler (SCRUB_INTERVAL_S,
  DEEP_SCRUB_INTERVAL_S) and via POST /admin/scrub?deep=.
- Garbage collector (gateway/workers/gc.py): deletes `orphans`, shards of FAILED/DELETED
  files, and uploads still PENDING after 1 h (marked FAILED; finalize_file only succeeds while
  PENDING, so they are never resurrected). Rows are removed only after the provider confirms.
  Opt-in sweep deletes bucket objects no row/orphan mentions, older than 1 h (list first, then
  read known keys); assumes one gateway per bucket. GC_INTERVAL_S, SWEEP_INTERVAL_S,
  POST /admin/gc?sweep=.
- Latency-aware downloads (gateway/placement/scorer.py, LatencyTracker): FileService records
  every shard fetch time per provider (EWMA, failures = 30 s penalty, estimates expire after
  5 min); download ranks shards by (failed-in-this-download, estimate), unknown = 0 so it gets
  measured. LATENCY_AWARE_READS (default true) turns it off for A/B tests. /providers shows read_ms.
- Hedged reads are NOT core: optional setting HEDGED_READS (default false), added later
  for benchmarking.
- Residency policies (gateway/placement/policy.py), stored per file in `files.policy`:
  any (alias standard), recoverable_in_india (alias sensitive): >= k shards per segment on
  jurisdiction-IN providers, india_only: all k+m. plan() fills the India quota first (so the
  low-index data shards are Indian), then round-robin. Re-route/repair may only go abroad while
  the quota is met. Impossible policies (india_only needs 3 IN providers) -> PolicyError,
  HTTP 400, before anything is stored.
- Extension (not built yet): provider health scoring (EWMA + circuit breaker), rebalancer.

## Rules
- Never write custom crypto; use the `cryptography` library primitives only.
- Never log, print or return keys (DEK, KEK, passphrase).
- Secrets come from environment variables / `.env` (never committed).
- Every core module gets unit tests; crypto and erasure code get property-based tests.
- Keep functions small and typed (type hints everywhere).
- Git: no `Co-Authored-By` trailers (or any AI attribution) in commit messages.
  Never push; the user pushes themselves.

## Commands
- Virtualenv: `.venv` (Python 3.13); `.venv/Scripts/python -m pip install -r requirements.txt`
- Run tests: `pytest -q` (integration tests auto-skip when the compose stack is down)
- Start stack: `docker compose -f deploy/docker-compose.yml --env-file .env up -d`
- Run API: `uvicorn gateway.api.routes:app --reload` (http://127.0.0.1:8000/docs)
- Dashboard (React + Vite + Recharts, in `dashboard/`): `npm install` once, then
  `npm run build` -> served by the gateway at http://127.0.0.1:8000/ui/ ; or
  `npm run dev` -> http://127.0.0.1:5173/ui/ with hot reload (proxies the API to :8000).
  It only reads `/files`, `/files/{id}/placement`, `/providers`, `/events` and calls upload/download/delete
  and /admin/scrub, /admin/gc. Design: LIGHT THEME ONLY (user's choice). Inter for UI, Instrument
  Serif for display type (both local @fontsource). Colour encodes jurisdiction (warm = India,
  cool = abroad, ui.ts providerColor); shards drawn as "stripes" (row per segment, parity hatched).
  Hash routing (router.ts): `#/` landing page (pages/Landing.tsx, animated hero, live status),
  `#/app` dashboard (pages/Dashboard.tsx: sidebar + views/Overview, FilesView (search, multi-select
  + bulk delete), CloudsView (maintenance actions), ActivityView (filters, grouped by day)),
  components/FileDrawer (stripe map), UploadDialog (policy cards), Bits (Logo, Sparkline, Badge,
  toasts). Polling lives in data.ts (useGatewayData). The gateway sends `Cache-Control: no-cache`
  for /ui/index.html so a rebuild is picked up without a hard refresh.

## Providers in use (gateway/config/providers.yaml)
- minio-in-1 (local Docker, IN) + azure-india (Azure Blob, India South Central, IN) +
  r2 (Cloudflare R2, NON_IN). minio-in-2/minio-abroad are disabled; aws-mumbai is prepared but off.
- Adapters: `s3_compat.py` (MinIO, R2, AWS) and `azure_blob.py` (Azure, different API).
  Real-cloud probes GET a never-existing key (object-level permission only, problems-log P15).
- Credentials only in .env: R2_ACCESS_KEY_ID/R2_SECRET_ACCESS_KEY, AZURE_STORAGE_ACCOUNT/
  AZURE_STORAGE_KEY. Check any provider alone: `.venv\Scripts\python scripts\check_provider.py <name>`.
- Integration tests still use their own local MinIO configs (all three containers must run);
  `tests/integration/test_azure.py` needs Azurite: compose `--profile azure up -d azurite`.
- Real clouds bill per request: Azure for Students credit, R2 free tier (watch scrub intervals).

## Local environment notes
- Ports: Postgres 127.0.0.1:5433 (5432 is taken by a local Postgres service);
  MinIO API/console: in-1 9010/9011, in-2 9020/9021, abroad 9030/9031, extra 9040/9041.
- Always use `127.0.0.1`, never `localhost`, in endpoints/URLs: on this Windows machine
  `localhost` tries IPv6 first and costs 5-20 s per new connection.
- Official minio/minio images are no longer pullable; compose uses Chainguard's MinIO
  build pinned by digest. `minio-extra` (compose profile "extra") is only for tests.
- KEK salt, Argon2id params and a verifier live in the `kek_meta` table; a wrong
  SS_ADMIN_PASSPHRASE is refused at startup.


## Problems log
docs/problems-log.md records real problems (symptom, cause, fix, lesson). The faculty asked us
to face and document problems; add an entry whenever something breaks or forces a design change.

## Background documents
- docs/synopsis.tex: submitted synopsis (objectives, methodology)
- docs/dpr-technical.md: detailed design, workflows, data model, APIs, test plan
- docs/dpr-problem-solution.md: problems, existing work, proposed solution
If these documents and CLAUDE.md disagree, CLAUDE.md wins.