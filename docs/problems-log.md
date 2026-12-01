# Problems Log

Real problems hit while building SovereignStripe: what we saw, why it happened, how we fixed it, and
what we learned. Add an entry whenever something breaks, surprises us, or forces a design change; the
"Challenges" chapter of the report is written from this file.

**Template**

```
## P<n>. <short title>  (<date>, <area>)
- Symptom:  what we actually observed
- Cause:    the root cause, once found
- Fix:      what we changed (file / commit)
- Lesson:   what this taught us about cloud systems
- Status:   fixed | workaround | open
```

---

## P1. Official MinIO Docker images could not be pulled  (Phase 2, deployment)
- Symptom: `docker pull minio/minio` and the quay.io mirror both failed, so the compose stack could not start.
- Cause: MinIO stopped publishing free community images in 2025 and moved features to its paid edition.
- Fix: switched to Chainguard's MinIO build, pinned by image digest in `deploy/docker-compose.yml`.
- Lesson: self-hosting does not remove vendor risk: the software supplier can change terms too. Pin
  images by digest so a moved tag cannot silently change what runs.
- Status: workaround

## P2. Port 5432 already in use  (Phase 2, deployment)
- Symptom: the Postgres container would not start; port 5432 was taken.
- Cause: a locally installed PostgreSQL Windows service already listened on 5432.
- Fix: compose maps Postgres to 127.0.0.1:5433; `.env` and the docs use 5433.
- Lesson: a developer laptop is a shared environment; never assume default ports are free.
- Status: fixed

## P3. Integration tests took 222 s instead of about a minute  (Phase 2, networking)
- Symptom: every new connection to MinIO stalled for seconds; the 3 integration tests took 222 s.
- Cause: on this Windows machine `localhost` resolves to IPv6 (::1) first; nothing listened there, so
  each connection waited for the IPv6 attempt to fail before falling back to IPv4.
- Fix: use `127.0.0.1` everywhere (providers.yaml, .env, tests, dashboard proxy), and rank shards on
  already-failed providers last during a download. Tests dropped to about 62 s.
- Lesson: measure before guessing. A name-resolution detail cost more time than all the crypto and
  erasure coding together. Recorded as a rule in CLAUDE.md.
- Status: fixed

## P4. A stopped container takes about 2 s to refuse each connection  (Phase 2, fault tolerance)
- Symptom: downloads with `minio-abroad` stopped took about 4.6 s instead of 0.4 s.
- Cause: on Windows, connecting to a stopped container's port is not refused instantly; the boto
  client also retried by default.
- Fix: short `connect_timeout` (2 s), a single attempt in botocore (our own retry logic decides), and
  per-download ranking so a provider that failed once is tried last for the rest of that download.
- Lesson: "down" is rarely instant in real networks; a failure can cost seconds, so the system must
  remember failures instead of paying for them again and again (motivation for health scoring).
- Status: workaround (health scoring will improve it)

## P5. One transient failure doomed every later segment of an upload  (Phase 2, placement)
- Symptom: with 3 providers, a single failed put marked the provider "bad", and every later segment
  had only 2 providers to use, so the whole upload rolled back.
- Cause: excluding failed providers is only safe while the remaining providers can still hold all 6
  shards under the 2-per-provider cap.
- Fix: `service._upload_segment` excludes failed providers only if `healthy * cap >= shards`.
- Lesson: a rule that is sensible with many providers can be harmful with few. Test with the minimum
  configuration.
- Status: fixed

## P6. Flaky DEGRADED tests  (Phase 2, testing)
- Symptom: the "one shard fails, file is DEGRADED" test passed sometimes and failed sometimes.
- Cause: the fake provider failed "the next N puts" with a shared counter. Uploads run in parallel
  with retries, so which shard consumed the failures varied from run to run.
- Fix: the fake now poisons one specific object key (`poison_first_key`), which fails on every retry.
- Lesson: concurrency makes counters non-deterministic; tests must fail a specific thing, not "the
  next N calls".
- Status: fixed

## P7. A rolled-back upload left rows behind  (Phase 2, consistency)
- Symptom: after a rollback with a provider down, the file was FAILED but some shard rows remained.
  We first thought this was a bug.
- Cause: the provider was unreachable, so the rollback could not confirm the delete; a put that
  errored might still have stored the object.
- Fix: none needed. This is the intended write-ahead behaviour: rows that may point at a real object
  are kept for the garbage collector. The test was corrected to expect it.
- Lesson: in distributed systems "I don't know whether it happened" is a real third outcome besides
  success and failure. Metadata must record what *might* exist, not only what surely exists.
- Status: by design (garbage collector cleans up)

## P8. Deleting files while clouds were down left orphaned shards  (dashboard testing, consistency)
- Symptom: after deleting two PDFs, 16 objects were still in the `minio-in-1` and `minio-abroad`
  buckets, and their shard rows stayed in the database.
- Cause: those containers were stopped at the moment of the delete, so the background purge could not
  remove the objects.
- Fix: rows are kept (same reasoning as P7) and the garbage collector retries. On 2026-11-19 its
  first real run deleted all 18 leftover objects (16 from the PDFs, 2 rows from `new.txt`) and
  removed the 3 dead files in 0.2 s; each bucket was left with exactly the 6 shards of the one
  live file.
- Lesson: deletes in multi-cloud storage are not atomic; "delete" must be a retried process, not a
  single call.
- Status: fixed (garbage collector)

## P9. A cloud that is down at gateway startup stays DOWN until restart  (dashboard testing, health)
- Symptom: after starting a stopped MinIO container, the dashboard kept showing it as DOWN.
- Cause: `open_all()` logs a provider that fails to open and moves on; nothing reopens it later, so
  its client stays `None` and every probe fails.
- Fix: planned with health checks (reconnect on probe).
- Lesson: startup is just one moment; components must recover from failures that happen at any time,
  including before they started.
- Status: open (health scoring)

## P11. Scrubber repaired the shard but never marked the file healed  (scrubber, 2026-11-19)
- Symptom: in the test "DEGRADED upload is healed", the report said `repaired: 1` but the file stayed
  DEGRADED and `healed_files` was empty.
- Cause: `_repair_shard` removes each fixed shard from the `bad` set, and the caller then compared
  `repaired == len(bad)`, a set that had just shrunk to 0, so 1 == 0 and the segment looked incomplete.
- Fix: snapshot the list to repair first and return `not bad` at the end (`gateway/workers/scrubber.py`).
- Lesson: mutating a collection that the caller also uses for bookkeeping is an easy bug to write; the
  test was written for the exact outcome (file back to ACTIVE), not just "something was repaired".
- Status: fixed

## P12. Design questions the scrubber forced us to answer  (scrubber, 2026-11-19)
- A provider that does not answer: data loss or not? We chose NOT. Its shards are marked
  "unreachable" and left alone; otherwise a 2-minute outage would trigger a full rebuild of a cloud's
  data. Moving data off a persistently failing provider is the rebalancer's job.
- Repair needs no key: lost shards are rebuilt from ciphertext with Reed-Solomon, and each rebuilt
  shard must match its SHA-256 from upload time before it is stored. The scrubber can run even if
  the gateway were locked.
- A quick scrub (HEAD) cannot see bit rot (object exists, bytes wrong); only a deep scrub (download +
  SHA-256) can, at the cost of downloading everything (egress on real clouds). Hence two schedules:
  quick every 5 min, deep every hour.
- Moving a shard to another provider leaves the old copy behind. It is recorded in a new `orphans`
  table BEFORE the shard row is re-pointed (write-ahead), so no object is ever untracked.
- With 3 providers every cloud already holds 2 shards per segment, so a shard can only be repaired
  on its own provider; if that provider refuses writes, the shard stays MISSING until it recovers.
  A 4th provider gives repairs somewhere else to go.
- Open: a file deleted while a repair is mid-upload can leave one untracked object (the scrubber
  re-checks the file status before writing, which narrows but does not close the window).

## P13. Rows with no provider kept dead files alive forever  (garbage collector, 2026-11-19)
- Symptom: found while designing the GC. A rolled-back upload with nowhere to place some shards
  (e.g. only 2 providers) left a FAILED file row that could never be removed.
- Cause: shard rows with `provider_id = NULL` point at nothing, so no delete ever "confirms" them,
  and `forget_shards` only removes the file once no shard rows remain.
- Fix: `forget_shards` also drops provider-less rows. A test reproduces it; with the old code the
  test fails, with the fix it passes (checked by temporarily restoring the old function).
- Lesson: cleanup logic must handle every state a row can be in, including "never placed".
- Status: fixed

## P14. Garbage collection design decisions  (garbage collector, 2026-11-19)
- Metadata rows are removed only AFTER the provider confirms the delete; a down provider keeps its
  rows until a later run. Deleting a key that is already gone is not an error, so every run is safe
  to repeat.
- Stale uploads: a file still PENDING an hour after it started is treated as crashed and cleaned.
  Risk: a genuinely slow upload. Guard: finishing an upload now only succeeds if the file is still
  PENDING, so an abandoned upload is rolled back instead of resurrected.
- The sweep (delete objects no row mentions) is the only step that can destroy data that metadata
  does not know about, so it: lists the bucket BEFORE reading known keys (write-ahead means every
  real object already has a row), ignores objects younger than 1 hour, runs only once a day, and
  assumes each bucket belongs to this gateway alone. Two gateways with different databases on one
  bucket would delete each other's data. Not run on the real data without asking.
- This also closes P12's delete-during-repair window: any untracked object it leaves is swept.

## P15. First real cloud: R2 refused our health probe with 403  (Cloudflare R2, 2026-12-01)
- Symptom: `check_provider.py r2` connected fine (343 ms), then the very first latency probe failed:
  `ClientError (403) when calling the HeadBucket operation: Forbidden`.
- Cause: the probe asked "does the bucket exist?" (HeadBucket), a bucket-level operation. Our R2
  API token is deliberately least-privilege: Object Read & Write on one bucket only. Local MinIO
  never showed this because there we use the admin (root) account, which may do anything.
- Fix: the probe now GETs a key that never exists and expects `NoSuchKey`. That proves the cloud
  is reachable, the bucket exists and the credentials work, with object permission only. GET
  rather than HEAD, because a HEAD 404 has no body and cannot tell a missing key from a missing
  bucket (checked: a wrong bucket name is now reported as `NoSuchBucket` instead of "healthy").
- Lesson: testing only with admin credentials hides permission problems. A real cloud with a
  properly scoped token is the first honest test of what the code actually needs.
- Correction (same day): the next run failed with `SignatureDoesNotMatch`: the Access Key ID had
  been pasted into both `.env` lines. A HEAD response has no body, so a bad signature shows only
  as "403"; the first failure was most likely this, not permissions. The probe change stays
  (it needs less permission and now detects a wrong bucket). Lesson: a bare 403 on a HEAD
  request is ambiguous; check credentials before concluding "permissions".
- Status: fixed

## P16. Real-cloud transfers are 100x slower than local; the network, not R2  (2026-12-01)
- Measured with `check_provider.py` (put/get one object) from the team laptop:

  | object | MinIO local put/get | R2 put/get |
  |---|---|---|
  | 0.1 MB | - | 0.82 s / 0.72 s |
  | 1 MB | 0.04 s / 0.05 s | 5.4-7.0 s / 4.5-5.3 s |
  | 4 MB | - | 18.4 s / 16.3 s |

  R2 probe latency: median ~155 ms, first request up to ~0.9 s (TLS connection setup).
- Cause: time grows linearly with size, so it is bandwidth, not latency: ~0.22 MB/s. A plain
  4 MB transfer to Cloudflare's public speed-test endpoint gave the same (~0.25 MB/s both ways),
  so the limit is the laptop's internet connection, not R2.
- Consequences for the design: one 1 MB shard on R2 takes ~5-7 s, so with R2 in the set every
  segment waits for its slowest shard; downloads should prefer fast providers (motivates
  latency-aware shard ranking / health scoring / hedged reads); read_timeout (15 s) is close to
  the time of a 4 MB transfer.
- Update (later the same day): R2 1 MB put/get took 1.0 s / 1.2 s (probe median 281 ms), about
  5x faster than in the morning, on the same laptop. The connection's speed varies a lot over the
  day. Lesson: benchmark providers in alternating rounds at the same time and report the spread
  (min/median/max), never a single run.
- Status: open (finding; benchmarks must state the network they ran on)

## P17. Azure for Students forbids most regions, including Central India  (Azure, 2026-12-01)
- Symptom: creating the storage account in Central India failed with `RequestDisallowedByAzure`:
  the subscription may only deploy to a policy-defined set of regions.
- Cause: Azure for Students assigns an "allowed regions" policy. Ours (Policy > Authoring >
  Assignments) allowed only: indiasouthcentral, eastasia, polandcentral, uaenorth, indonesiacentral.
- Fix: used India South Central (Hyderabad). Measured from the laptop: probe median 60 ms
  (R2: ~155-280 ms), 1 MB put/get 1.2 s / 0.8 s.
- Lesson: on free and student tiers *the provider decides where your data may live*. For a
  project about data residency (DPDP), the jurisdiction of a "free" cloud is not guaranteed and
  must be checked per account. AWS's free plan similarly offered no easy way to pick Mumbai.
- Status: fixed (workaround)

## P18. One more adapter: Azure Blob speaks a different API  (Azure, 2026-12-01)
- Azure Blob is not S3-compatible, so a second adapter was written (`providers/azure_blob.py`,
  ~100 lines: container = bucket, blob = object). Nothing else in the gateway changed, which is
  evidence for the "no vendor lock-in" claim: the provider interface held.
- Tested first against Azurite (Microsoft's local emulator, compose profile `azure`), then on the
  real account: all `check_provider.py` steps passed on the first try.
- Status: done

## P19. File names were stored in plain text  (security review, 2026-12-02)
- Symptom: shard contents were encrypted, but `files.name` held names like
  "Confidential-Salaries.xlsx" in the clear; anyone with a database dump could read them.
- Fix: names are encrypted with their own HKDF-derived key (info "file-name"), bound to the
  file id. Existing databases are migrated at startup. Verified on the real Postgres: the
  column was converted and dropped, and a full `pg_dump` no longer contains the name.
- Not fixed, on purpose: file sizes. Each shard's size (in the DB and in every cloud) reveals the
  file size anyway; hiding it would need padding, which costs storage. Stated as a limitation.
- Lesson: "encrypted" must be checked for every place data lands, including metadata.
- Status: fixed (names); sizes are a documented limitation

## P20. India-residency policy: two surprises while building it  (2026-12-02)
- Round-robin is worse than expected: with 2 Indian + 2 foreign providers, plain placement left
  as few as **2 of 6** shards in India for some segments (our test first assumed 3), so those
  segments could not be rebuilt from India at all. Hence placement fills the India quota first.
- Our first re-route rule was too strict: a failed Indian shard could only move to another Indian
  provider, even when India already held its 4. An upload rolled back that could have succeeded.
  Correct rule: while fewer than the quota are stored in India, re-route only to India;
  afterwards anywhere. Same rule for scrubber repairs; a test proves that without it a repair
  moves the shard abroad.
- Real-cloud result: a recoverable_in_india file (2 shards each on local MinIO, Azure India, R2)
  downloaded byte-identical in 1.0 s with R2 refusing our credentials. india_only is refused
  with HTTP 400 because only 2 Indian providers exist (it needs 3).
- Status: done

## P21. Latency-aware downloads: a small gain, and ping latency lied  (2026-12-02)
- Built: downloads fetch shards from the providers with the lowest smoothed (EWMA) shard-fetch
  time, measured on real downloads; estimates expire after 5 min so a recovered provider is
  re-tried. Switch: LATENCY_AWARE_READS (default true).
- Real-cloud A/B (10 MB file, alternating gateways, 2 rounds x 2 downloads each, first download
  of each gateway excluded): OFF median 1.73 s (1.55-1.84), ON median 1.60 s (1.39-1.72).
  About 8% faster, but the ranges overlap: not a significant result with n=4 on a fast network.
- Surprise: learned fetch times per ~1 MB shard were local 35 ms, R2 457 ms, Azure India
  1149 ms, although Azure answers a probe fastest (~60 ms vs ~280 ms for R2). Round-trip latency
  and transfer throughput are different things; the tracker uses real fetch times, not probes.
- Lesson: report effect sizes with their spread; a feature can be correct and still not help
  much under the conditions you happen to measure. Repeat on a slow network for the report.
- Status: done (to be re-measured in the evaluation)

## P22. Uploads failed on a slow uplink: a timeout chosen for localhost  (2026-12-02)
- Symptom: three uploads in a row returned 503 "only 3/6 shards stored, unavailable:
  azure-india, r2" after ~94 s, while downloads and probes worked and the clouds were "up".
- Measured: the connection had become asymmetric: 1 MB download ~1 s, but 1 MB upload 9.8 s to
  R2 and 4.7 s to Azure. A real upload sends 4 shards to the real clouds at once over that
  uplink, so single shard PUTs exceeded the 15 s request timeout, chosen when every
  "cloud" was a local container answering in milliseconds.
- Fix: request timeout is now per provider (`timeout_s` in providers.yaml): 15 s for local
  MinIO (fail fast), 120 s for real clouds. Retest: 9.5 MB upload succeeded in 40.7 s (one shard
  still failed -> file DEGRADED -> repaired by the scrubber); 0.35 MB file in 2.1 s.
- Lesson: a fixed timeout encodes an assumption about the network. Upload and download speeds
  can differ by 10x on the same connection; test both directions.
- Status: fixed (scaling the timeout with shard size would be better still)

## P23. Size-adaptive segments: our first plan was backwards for small files  (2026-12-03)
- Plan: "~1 MB segments for small files, 4 MB medium, 16 MB large".
- Mistake caught before coding: a file under 4 MB is already ONE segment (6 requests). Cutting a
  2 MB file into 1 MB segments doubles that to 12 requests, and on real clouds each request is
  billed and costs ~150-300 ms. Smaller segments only buy less memory, a faster first byte and
  a smaller repair unit, none of which matter for small files.
- Built instead: 4 MiB by default, 16 MiB above 64 MiB (a 1 GiB file: 384 shard requests
  instead of 1536). Capped at 16 MiB: bigger shards take longer per request on a slow uplink
  (P22) and the segment is held in memory while encrypted and coded.
- Lesson: count the real cost unit (requests, not bytes) before "optimising".
- Status: done; to be measured (1 vs 4 vs 16 MiB) in the evaluation

## P10. Small tooling surprises  (Phases 1-2)
- `python-dotenv` crashed (`AssertionError` in `find_dotenv`) when a script was fed through stdin:
  load `.env` from an explicit path instead of searching for it.
- `pytestmark` placed in `conftest.py` had no effect: pytest applies it per test module only.
- A test checking that a secret never appears in a repr used the secret `"p"`, which matched inside
  the word `S3CompatProvider`: secrets in tests must be distinctive strings.
- The dashboard test gateway would not start because a teammate's older gateway already held port
  8000; tested on 8001 instead of killing someone else's process.
- Lesson: most lost time comes from the environment, not the algorithm.
