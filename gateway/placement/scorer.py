"""Read-latency tracking per provider, used to fetch shards from the fastest providers first.

Each provider's shard-fetch time is smoothed with an EWMA (exponentially weighted moving
average): new = alpha * sample + (1 - alpha) * old, so recent behaviour counts most. A failed
fetch counts as a large penalty sample. Estimates expire after `max_age_s`: a provider that was
slow is then tried again, so one that recovers is noticed (no permanent exclusion).
"""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class _Estimate:
    seconds: float
    updated: float


class LatencyTracker:
    def __init__(self, alpha: float = 0.3, failure_penalty_s: float = 30.0, max_age_s: float = 300.0) -> None:
        self.alpha = alpha
        self.failure_penalty_s = failure_penalty_s
        self.max_age_s = max_age_s
        self._est: dict[str, _Estimate] = {}

    def record(self, provider: str, seconds: float, ok: bool = True) -> None:
        sample = seconds if ok else self.failure_penalty_s
        now = time.monotonic()
        old = self._estimate_entry(provider, now)
        value = sample if old is None else self.alpha * sample + (1 - self.alpha) * old.seconds
        self._est[provider] = _Estimate(value, now)

    def estimate(self, provider: str) -> float | None:
        """Expected seconds per shard fetch, or None if unknown or stale."""
        entry = self._estimate_entry(provider, time.monotonic())
        return None if entry is None else entry.seconds

    def rank_key(self, provider: str) -> float:
        """Sort key: unknown/stale providers rank as 0 so they get (re)measured first."""
        est = self.estimate(provider)
        return 0.0 if est is None else est

    def snapshot(self) -> dict[str, float]:
        now = time.monotonic()
        return {p: e.seconds for p in self._est if (e := self._estimate_entry(p, now)) is not None}

    def _estimate_entry(self, provider: str, now: float) -> _Estimate | None:
        entry = self._est.get(provider)
        if entry is None or now - entry.updated > self.max_age_s:
            return None
        return entry
