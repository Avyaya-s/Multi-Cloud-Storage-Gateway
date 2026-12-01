"""Check one storage provider on its own before the gateway relies on it.

    .venv\\Scripts\\python scripts\\check_provider.py r2
    .venv\\Scripts\\python scripts\\check_provider.py minio-in-1 --size-mb 4 --probes 10

Works even while the provider is `enabled: false` in providers.yaml. Credentials come from
.env exactly as for the gateway and are never printed. Every step is timed, and the number
of requests is counted because real clouds bill (and rate-limit) per request.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gateway.providers.registry import build_provider, load_configs  # noqa: E402
from gateway.settings import REPO_ROOT, Settings  # noqa: E402


class Check:
    def __init__(self) -> None:
        self.requests = 0
        self.failed = False

    async def step(self, label: str, coro, requests: int = 1):  # type: ignore[no-untyped-def]
        start = time.perf_counter()
        try:
            result = await coro
        except Exception as err:
            self.failed = True
            cause = err.__cause__ or err
            print(f"  FAIL {label:<34} {type(cause).__name__}: {cause}")
            raise
        finally:
            self.requests += requests
        print(f"  ok   {label:<34} {(time.perf_counter() - start) * 1000:8.1f} ms")
        return result


async def run(name: str, size_mb: float, probes: int) -> int:
    Settings.from_env()  # loads .env (credentials) the same way the gateway does
    configs = {c.name: c for c in load_configs(REPO_ROOT / "gateway/config/providers.yaml")}
    if name not in configs:
        print(f"unknown provider {name!r}; known: {', '.join(configs)}")
        return 2
    cfg = configs[name]
    print(f"{name}: {cfg.endpoint}  bucket={cfg.bucket}  jurisdiction={cfg.jurisdiction}"
          f"  enabled={cfg.enabled}")
    if "<" in cfg.endpoint or "<" in cfg.bucket:
        print("  endpoint or bucket still has a placeholder (<...>); edit providers.yaml first")
        return 2

    provider = build_provider(cfg)
    c = Check()
    key = f"check-{uuid.uuid4().hex}"
    data = os.urandom(int(size_mb * 1024 * 1024))
    try:
        await c.step("connect (+ bucket check)", provider.open())
        latencies = [await c.step(f"probe {i + 1}/{probes}", provider.probe()) for i in range(probes)]
        await c.step(f"put {size_mb:g} MB", provider.put(key, data))
        assert await c.step("head (exists?)", provider.head(key)), "object missing right after put"
        back = await c.step(f"get {size_mb:g} MB", provider.get(key))
        assert hashlib.sha256(back).digest() == hashlib.sha256(data).digest(), "downloaded bytes differ"
        print("  ok   content identical (SHA-256)")
        keys = [o.key for o in await c.step("list bucket", provider.list_objects())]
        assert key in keys, "new object not visible in listing"
        await c.step("delete", provider.delete(key))
        assert not await c.step("head after delete", provider.head(key)), "object still there after delete"
    except Exception:
        print(f"\nFAILED after {c.requests} requests. Add this to docs/problems-log.md if it is new.")
        return 1
    finally:
        await provider.close()

    print(f"\nprobe latency ms: min {min(latencies):.1f}  median {statistics.median(latencies):.1f}"
          f"  max {max(latencies):.1f}")
    print(f"requests used: {c.requests}   (left behind: none, test object deleted)")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("provider", help="name from gateway/config/providers.yaml, e.g. r2")
    parser.add_argument("--size-mb", type=float, default=1.0, help="test object size (default 1)")
    parser.add_argument("--probes", type=int, default=5, help="latency probes (default 5)")
    args = parser.parse_args()
    sys.exit(asyncio.run(run(args.provider, args.size_mb, args.probes)))


if __name__ == "__main__":
    main()
