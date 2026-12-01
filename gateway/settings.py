"""Runtime settings from environment variables (and .env in development)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from gateway.core.crypto import KdfParams

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    database_url: str
    providers_config: Path
    admin_passphrase: str = field(repr=False)
    kdf: KdfParams = KdfParams()
    scrub_interval_s: int = 0  # quick scrub (HEAD every shard); 0 = off
    deep_scrub_interval_s: int = 0  # deep scrub (download + SHA-256 every shard); 0 = off
    gc_interval_s: int = 0  # garbage collection (orphans, dead files, stale uploads); 0 = off
    sweep_interval_s: int = 0  # GC + sweep of untracked bucket objects; 0 = off
    latency_aware_reads: bool = True  # downloads fetch from the fastest providers first
    fixed_segment_mb: int = 0  # 0 = size-adaptive segments; e.g. 1/4/16 forces a size (benchmarks)

    @classmethod
    def from_env(cls, env_file: Path | None = REPO_ROOT / ".env") -> Settings:
        if env_file is not None and env_file.exists():
            load_dotenv(env_file, override=False)
        passphrase = os.environ.get("SS_ADMIN_PASSPHRASE", "")
        if not passphrase:
            raise RuntimeError("SS_ADMIN_PASSPHRASE is not set (see .env.example)")
        return cls(
            database_url=os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./gateway.db"),
            providers_config=Path(
                os.environ.get("PROVIDERS_CONFIG", REPO_ROOT / "gateway/config/providers.yaml")
            ),
            admin_passphrase=passphrase,
            scrub_interval_s=int(os.environ.get("SCRUB_INTERVAL_S", "300")),
            deep_scrub_interval_s=int(os.environ.get("DEEP_SCRUB_INTERVAL_S", "3600")),
            gc_interval_s=int(os.environ.get("GC_INTERVAL_S", "600")),
            sweep_interval_s=int(os.environ.get("SWEEP_INTERVAL_S", "86400")),
            latency_aware_reads=os.environ.get("LATENCY_AWARE_READS", "true").lower() != "false",
            fixed_segment_mb=int(os.environ.get("FIXED_SEGMENT_MB", "0")),
        )
