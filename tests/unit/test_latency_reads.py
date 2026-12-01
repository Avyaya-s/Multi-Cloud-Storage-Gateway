"""Latency-aware downloads: fetch shards from the fastest providers first."""

import io
import os
from pathlib import Path

import pytest

from gateway.placement.scorer import LatencyTracker
from tests.fakes import memory_registry
from tests.unit.test_service import SEG, make_service, read_all


def test_ewma_and_failure_penalty() -> None:
    t = LatencyTracker(alpha=0.5, failure_penalty_s=10)
    assert t.estimate("a") is None and t.rank_key("a") == 0.0  # unknown: try it first
    t.record("a", 1.0)
    t.record("a", 3.0)
    assert t.estimate("a") == pytest.approx(2.0)  # 0.5*3 + 0.5*1
    t.record("a", 0.0, ok=False)
    assert t.estimate("a") == pytest.approx(6.0)  # 0.5*10 + 0.5*2


def test_stale_estimates_are_forgotten() -> None:
    t = LatencyTracker(max_age_s=0)
    t.record("slow", 5.0)
    assert t.estimate("slow") is None  # expired: will be re-measured, so recovery is noticed


async def _slow_cloud_setup(tmp_path: Path, latency_aware: bool):
    reg = memory_registry("fast-1", "fast-2", "slow")
    svc = await make_service(tmp_path, reg)
    svc.latency_aware = latency_aware
    reg["slow"].get_delay_s = 0.05  # type: ignore[attr-defined]
    data = os.urandom(SEG * 6)
    f = await svc.upload("x", io.BytesIO(data))
    return reg, svc, f, data


async def test_learns_to_avoid_the_slow_provider(tmp_path: Path) -> None:
    reg, svc, f, data = await _slow_cloud_setup(tmp_path, latency_aware=True)
    assert await read_all(svc, f.id) == data  # first download measures everyone
    assert svc.latency.estimate("slow") > svc.latency.estimate("fast-1")  # type: ignore[operator]
    reg["slow"].get_calls = 0  # type: ignore[attr-defined]
    assert await read_all(svc, f.id) == data
    assert reg["slow"].get_calls == 0  # type: ignore[attr-defined]  # 4 shards came from the fast two


async def test_without_it_the_slow_provider_keeps_being_used(tmp_path: Path) -> None:
    reg, svc, f, data = await _slow_cloud_setup(tmp_path, latency_aware=False)
    await read_all(svc, f.id)
    reg["slow"].get_calls = 0  # type: ignore[attr-defined]
    assert await read_all(svc, f.id) == data
    assert reg["slow"].get_calls > 0  # type: ignore[attr-defined]


async def test_still_falls_back_when_the_fast_providers_fail(tmp_path: Path) -> None:
    reg, svc, f, data = await _slow_cloud_setup(tmp_path, latency_aware=True)
    await read_all(svc, f.id)
    reg["fast-1"].down = True  # type: ignore[attr-defined]
    assert await read_all(svc, f.id) == data  # needs the slow one now, and gets it
