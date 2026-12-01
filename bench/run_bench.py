"""Evaluation benchmarks: run all experiments once, unattended, and write CSVs to bench/results/.

    .venv\\Scripts\\python bench\\run_bench.py          (needs the compose stack running)
    .venv\\Scripts\\python bench\\plot.py               (figures -> bench/figures/)

Kept deliberately small (real clouds bill per request; the uplink is slow, problems-log P22):
files of 1-16 MB, 2 repetitions. Each experiment starts its own gateway process on port 8002
with a separate database (sovereignstripe_bench), so the user's real data is never touched.
Configurations:
  real  = gateway/config/providers.yaml: local MinIO (IN) + Azure India (IN) + Cloudflare R2 (abroad)
  local = bench/providers-local.yaml:    3 local MinIO containers (no network), bucket ss-bench
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gateway.settings import Settings  # noqa: E402

OUT = ROOT / "bench" / "results"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
PORT = 8002
B = f"http://127.0.0.1:{PORT}"
MIB = 1024 * 1024
REPS = 2
LOCAL_CFG = str(ROOT / "bench" / "providers-local.yaml")
REAL_CFG = str(ROOT / "gateway" / "config" / "providers.yaml")
BAD_AZURE_KEY = "A" * 86 + "=="  # valid base64, wrong key
QUIET = {"SCRUB_INTERVAL_S": "0", "DEEP_SCRUB_INTERVAL_S": "0", "GC_INTERVAL_S": "0", "SWEEP_INTERVAL_S": "0"}


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def write_csv(name: str, rows: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    log(f"wrote {name} ({len(rows)} rows)")


class Gateway:
    """A gateway subprocess with its own settings; use as a context manager."""

    def __init__(self, cfg: str, **env: str) -> None:
        self.env = {**os.environ, **QUIET, "PROVIDERS_CONFIG": cfg, "DATABASE_URL": BENCH_DB, **env}

    def __enter__(self) -> httpx.Client:
        self.p = subprocess.Popen([PY, "-m", "uvicorn", "gateway.api.routes:app", "--host", "127.0.0.1",
                                   "--port", str(PORT)], cwd=ROOT, env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.c = httpx.Client(base_url=B, timeout=1200)
        for _ in range(90):
            try:
                self.c.get("/files", timeout=2)
                return self.c
            except httpx.HTTPError:
                time.sleep(1)
        raise RuntimeError("gateway did not start")

    def __exit__(self, *exc: object) -> None:
        self.c.close()
        self.p.kill()
        self.p.wait()


def timed(fn):  # type: ignore[no-untyped-def]
    t = time.perf_counter()
    r = fn()
    return r, time.perf_counter() - t


FAILURES: list[dict] = []  # real-cloud upload failures are results too (problems-log P22/P24)


def upload(c: httpx.Client, name: str, data: bytes, policy: str = "any", attempts: int = 2) -> tuple[dict, float]:
    """Upload; on a 503 (too few shards stored) record it and retry, like a client would."""
    for attempt in range(1, attempts + 1):
        r, dt = timed(lambda: c.post("/files", files={"file": (name, data)}, data={"policy": policy}))
        if r.status_code == 201:
            return r.json(), dt
        FAILURES.append({"file": name, "size_mb": len(data) // MIB, "attempt": attempt, "status": r.status_code,
                         "seconds": round(dt, 1), "detail": r.text[:160]})
        log(f"upload {name} attempt {attempt} failed after {dt:.0f}s: {r.text[:120]}")
    raise RuntimeError(f"upload {name} failed {attempts} times")


def download(c: httpx.Client, fid: str, data: bytes) -> tuple[bool, float]:
    r, dt = timed(lambda: c.get(f"/files/{fid}/download"))
    return r.status_code == 200 and r.content == data, dt


def placement(c: httpx.Client, fid: str) -> list[dict]:
    return c.get(f"/files/{fid}/placement").json()["segments"]


def delete_all(c: httpx.Client) -> None:
    for f in c.get("/files").json():
        c.delete(f"/files/{f['id']}")
    time.sleep(3)
    c.post("/admin/gc")


# ------------------------------------------------------------------------- experiments

def e_size(rows_storage: list[dict]) -> None:
    """Upload/download time vs file size, local vs real clouds; storage overhead from placement."""
    rows = []
    for cfg_name, cfg in (("local", LOCAL_CFG), ("real", REAL_CFG)):
        with Gateway(cfg) as c:
            for size in (1, 4, 16):
                for rep in range(REPS):
                    data = os.urandom(size * MIB)
                    meta, up = upload(c, f"size-{size}-{rep}.bin", data)
                    ok, down = download(c, meta["id"], data)
                    segs = placement(c, meta["id"])
                    stored = sum(s["size"] for g in segs for s in g["shards"])
                    rows.append({"config": cfg_name, "size_mb": size, "rep": rep, "upload_s": round(up, 3),
                                 "download_s": round(down, 3), "ok": ok, "segments": len(segs),
                                 "shard_requests_upload": 6 * len(segs)})
                    if cfg_name == "local" and rep == 0:
                        rows_storage.append({"size_mb": size, "file_bytes": len(data), "stored_bytes": stored,
                                             "overhead": round(stored / len(data), 4)})
                    log(f"size {cfg_name} {size} MB rep {rep}: up {up:.1f}s down {down:.1f}s ok={ok}")
            delete_all(c)
    write_csv("size_vs_time.csv", rows)


def e_availability() -> None:
    """Download a 4 MB recoverable_in_india file with each provider made unreachable in turn."""
    data = os.urandom(4 * MIB)
    with Gateway(REAL_CFG) as c:
        meta, _ = upload(c, "avail.bin", data, policy="recoverable_in_india")
    breaks = {"none": {}, "minio-in-1": {"MINIO_ROOT_PASSWORD": "wrong-password-x"},
              "azure-india": {"AZURE_STORAGE_KEY": BAD_AZURE_KEY},
              "r2": {"R2_SECRET_ACCESS_KEY": "wrong-secret-for-benchmark"}}
    rows = []
    for down_name, env in breaks.items():
        with Gateway(REAL_CFG, **env) as c:
            for rep in range(REPS):
                ok, dt = download(c, meta["id"], data)
                rows.append({"provider_down": down_name, "rep": rep, "ok": ok, "download_s": round(dt, 3)})
                log(f"availability down={down_name}: ok={ok} {dt:.1f}s")
    with Gateway(REAL_CFG) as c:
        delete_all(c)
    write_csv("availability.csv", rows)


def e_repair_and_tamper() -> None:
    """Local only: wipe one cloud's shards and time the scrubber; corrupt a shard and download."""
    import asyncio

    from gateway.providers.registry import ProviderRegistry

    async def wipe(name: str) -> int:
        reg = ProviderRegistry.from_yaml(LOCAL_CFG)
        p = reg[name]
        await p.open()
        try:
            objs = await p.list_objects()
            for o in objs:
                await p.delete(o.key)
            return len(objs)
        finally:
            await reg.close_all()

    async def corrupt(name: str, key: str, size: int) -> None:
        reg = ProviderRegistry.from_yaml(LOCAL_CFG)
        await reg[name].open()
        try:
            await reg[name].put(key, os.urandom(size))
        finally:
            await reg.close_all()

    rows = []
    with Gateway(LOCAL_CFG) as c:
        data = os.urandom(16 * MIB)
        meta, _ = upload(c, "repair.bin", data)
        for rep in range(REPS):
            lost = asyncio.run(wipe("minio-abroad"))
            report, dt = timed(lambda: c.post("/admin/scrub").json())
            ok, _ = download(c, meta["id"], data)
            rows.append({"test": "repair_after_cloud_wipe", "rep": rep, "shards_lost": lost,
                         "repaired": report["repaired"], "seconds": round(dt, 3), "ok_after": ok})
            log(f"repair rep {rep}: lost {lost}, repaired {report['repaired']} in {dt:.2f}s")
        sh = placement(c, meta["id"])[0]["shards"][0]
        asyncio.run(corrupt(sh["provider"], sh["object_key"], sh["size"]))
        ok, dt = download(c, meta["id"], data)
        flagged = placement(c, meta["id"])[0]["shards"][0]["status"]
        rows.append({"test": "tampered_shard_download", "rep": 0, "shards_lost": 1, "repaired": 0,
                     "seconds": round(dt, 3), "ok_after": ok and flagged == "CORRUPT"})
        log(f"tamper: download ok={ok}, shard flagged {flagged}")
        delete_all(c)
    write_csv("repair_tamper.csv", rows)


def e_latency_aware() -> None:
    """Real clouds: same 4 MB file, gateways alternating latency-aware reads off/on."""
    data = os.urandom(4 * MIB)
    with Gateway(REAL_CFG) as c:
        meta, _ = upload(c, "lat.bin", data)
    rows = []
    for rnd in range(REPS):
        for aware in ("false", "true"):
            with Gateway(REAL_CFG, LATENCY_AWARE_READS=aware) as c:
                download(c, meta["id"], data)  # warm-up: the tracker learns
                for i in range(2):
                    ok, dt = download(c, meta["id"], data)
                    rows.append({"latency_aware": aware, "round": rnd, "i": i, "ok": ok, "download_s": round(dt, 3)})
                read_ms = {p["name"]: p["read_ms"] for p in c.get("/providers").json()}
            log(f"latency-aware={aware} round {rnd}: {[r['download_s'] for r in rows[-2:]]} read_ms={read_ms}")
    with Gateway(REAL_CFG) as c:
        delete_all(c)
    write_csv("latency_aware.csv", rows)


def e_segment_size() -> None:
    """Real clouds: an 8 MB file with forced 1 / 4 / 16 MiB segments."""
    rows = []
    data = os.urandom(8 * MIB)
    for seg in (1, 4, 16):
        with Gateway(REAL_CFG, FIXED_SEGMENT_MB=str(seg)) as c:
            meta, up = upload(c, f"seg-{seg}.bin", data)
            ok, down = download(c, meta["id"], data)
            rows.append({"segment_mb": seg, "segments": meta["segment_count"],
                         "shard_requests_upload": 6 * meta["segment_count"], "upload_s": round(up, 3),
                         "download_s": round(down, 3), "ok": ok})
            log(f"segment {seg} MB: {meta['segment_count']} segments, up {up:.1f}s down {down:.1f}s")
            delete_all(c)
    write_csv("segment_size.csv", rows)


def probe_network() -> dict:
    """Context for the results: per-provider probe latency at benchmark time."""
    with Gateway(REAL_CFG) as c:
        samples: dict[str, list[float]] = {}
        for _ in range(5):
            for p in c.get("/providers").json():
                if p["latency_ms"] is not None:
                    samples.setdefault(p["name"], []).append(p["latency_ms"])
            time.sleep(1)
    return {k: round(sorted(v)[len(v) // 2], 1) for k, v in samples.items()}


def ensure_bench_db() -> str:
    url = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/sovereignstripe_bench"
    subprocess.run(["docker", "compose", "-f", str(ROOT / "deploy/docker-compose.yml"), "--env-file", str(ROOT / ".env"),
                    "exec", "-T", "postgres", "psql", "-U", os.environ["POSTGRES_USER"], "-d", "postgres", "-c",
                    "CREATE DATABASE sovereignstripe_bench"], capture_output=True)
    return url


if __name__ == "__main__":
    Settings.from_env()  # loads .env
    BENCH_DB = ensure_bench_db()
    started = time.time()
    storage: list[dict] = []
    env = {"started": datetime.now().isoformat(timespec="seconds"), "probe_median_ms": probe_network()}
    log(f"probe medians: {env['probe_median_ms']}")
    e_size(storage)
    write_csv("storage_overhead.csv", storage)
    e_repair_and_tamper()
    e_availability()
    e_latency_aware()
    e_segment_size()
    if FAILURES:
        write_csv("upload_failures.csv", FAILURES)
    env["upload_failures"] = len(FAILURES)
    env["minutes"] = round((time.time() - started) / 60, 1)
    (OUT / "environment.json").write_text(json.dumps(env, indent=2))
    log(f"done in {env['minutes']} min")
