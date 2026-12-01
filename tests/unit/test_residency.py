"""India-residency placement policies: any, recoverable_in_india, india_only."""

import io
import os
from collections import Counter
from pathlib import Path

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st

from gateway.api.routes import create_app
from gateway.db.models import ShardStatus
from gateway.placement import policy as residency
from gateway.placement.placer import plan
from gateway.placement.policy import Policy, PolicyError
from gateway.settings import Settings
from gateway.workers.scrubber import Scrubber
from tests.fakes import memory_registry
from tests.unit.test_service import FAST_KDF, SEG, make_service, read_all

# memory_registry marks names containing "abroad" as NON_IN, everything else IN.
FOUR = ("in-1", "in-2", "abroad-1", "abroad-2")
INDIA = {"in-1", "in-2"}


def india_count(assignment: list[str | None]) -> int:
    return sum(p in INDIA for p in assignment)


@given(st.integers(0, 50))
def test_recoverable_in_india_always_keeps_k_shards_in_india(offset: int) -> None:
    a = plan(6, FOUR, cap=2, offset=offset, in_providers=INDIA, min_in=4)
    assert None not in a and max(Counter(a).values()) <= 2
    assert india_count(a) >= 4


def test_plain_round_robin_can_leave_too_few_shards_in_india() -> None:
    """Why the policy is needed: with 2 Indian + 2 foreign providers, 'any' can leave only 2
    of 6 shards in India, so the file could NOT be rebuilt from India alone."""
    assert min(india_count(plan(6, FOUR, 2, offset)) for offset in range(4)) == 2


def test_policy_any_matches_the_old_round_robin() -> None:
    assert plan(6, ["a", "b", "c"], 2) == ["a", "b", "c", "a", "b", "c"]
    assert plan(6, ["a", "b"], 2) == ["a", "b", "a", "b", None, None]


def test_aliases_and_unknown_names() -> None:
    assert residency.parse("sensitive") is Policy.RECOVERABLE_IN_INDIA
    assert residency.parse("standard") is Policy.ANY
    assert residency.parse("India_Only") is Policy.INDIA_ONLY
    with pytest.raises(PolicyError, match="unknown policy"):
        residency.parse("eu_only")


def test_india_only_is_impossible_with_two_indian_providers() -> None:
    with pytest.raises(PolicyError, match="at least 3 providers"):
        residency.check_feasible(Policy.INDIA_ONLY, in_providers=2, cap=2, k=4, m=2)
    residency.check_feasible(Policy.INDIA_ONLY, in_providers=3, cap=2, k=4, m=2)


async def test_sensitive_file_survives_losing_every_foreign_cloud(tmp_path: Path) -> None:
    reg = memory_registry(*FOUR)
    svc = await make_service(tmp_path, reg)
    data = os.urandom(SEG * 5)
    f = await svc.upload("results.pdf", io.BytesIO(data), policy="recoverable_in_india")
    for seg in await svc.repo.get_placement(f.id):
        assert sum(sh.provider_id in INDIA for sh in seg.shards) >= 4
    for name in ("abroad-1", "abroad-2"):
        reg[name].down = True  # type: ignore[attr-defined]  # every non-Indian cloud gone
    assert await read_all(svc, f.id) == data


async def test_reroute_keeps_shards_in_india(tmp_path: Path) -> None:
    reg = memory_registry("in-1", "in-2", "in-3", "abroad-1", "abroad-2")
    reg["in-2"].down = True  # type: ignore[attr-defined]
    svc = await make_service(tmp_path, reg)
    f = await svc.upload("x", io.BytesIO(os.urandom(SEG * 2)), policy="recoverable_in_india")
    india = {"in-1", "in-2", "in-3"}
    for seg in await svc.repo.get_placement(f.id):
        stored = [sh.provider_id for sh in seg.shards if sh.status is ShardStatus.STORED]
        assert sum(p in india for p in stored) >= 4 and "in-2" not in stored


async def test_india_only_upload_refused_before_storing_anything(tmp_path: Path) -> None:
    reg = memory_registry("in-1", "in-2", "abroad")
    svc = await make_service(tmp_path, reg)
    with pytest.raises(PolicyError):
        await svc.upload("x", io.BytesIO(b"data"), policy="india_only")
    assert await svc.repo.list_files(include_deleted=True) == []
    assert sum(len(p.blobs) for p in reg.values()) == 0  # type: ignore[attr-defined]


async def test_india_only_with_three_indian_providers(tmp_path: Path) -> None:
    reg = memory_registry("in-1", "in-2", "in-3", "abroad")
    svc = await make_service(tmp_path, reg)
    f = await svc.upload("x", io.BytesIO(os.urandom(SEG)), policy="india_only")
    assert "abroad" not in {sh.provider_id for seg in await svc.repo.get_placement(f.id) for sh in seg.shards}


async def test_scrubber_repair_does_not_move_a_shard_abroad(tmp_path: Path) -> None:
    # Foreign providers first: a plain "least-loaded" repair would pick abroad-1.
    reg = memory_registry("abroad-1", "abroad-2", "in-1", "in-2", "in-3")
    svc = await make_service(tmp_path, reg)
    f = await svc.upload("x", io.BytesIO(os.urandom(SEG)), policy="recoverable_in_india")
    (seg,) = await svc.repo.get_placement(f.id)
    india = {"in-1", "in-2", "in-3"}
    assert sum(sh.provider_id in india for sh in seg.shards) == 4  # exactly the quota
    victim = next(sh for sh in seg.shards if sh.provider_id == "in-1")
    await svc.repo.set_shard_statuses({victim.id: ShardStatus.CORRUPT})
    reg["in-1"].down = True  # type: ignore[attr-defined]  # can't rewrite it in place

    report = await Scrubber(svc.repo, reg, svc.placer).run()
    assert report.repaired == 1
    (seg,) = await svc.repo.get_placement(f.id)
    moved = next(sh for sh in seg.shards if sh.id == victim.id)
    assert moved.provider_id in {"in-2", "in-3"}  # stayed in India
    assert sum(sh.provider_id in india for sh in seg.shards if sh.status is ShardStatus.STORED) >= 4


async def test_api_rejects_bad_policies_with_400(tmp_path: Path) -> None:
    settings = Settings(f"sqlite+aiosqlite:///{tmp_path / 'm.db'}", Path("unused"), "pw", FAST_KDF)
    app = create_app(settings, memory_registry("in-1", "in-2", "abroad"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            for bad, msg in (("eu_only", "unknown policy"), ("india_only", "at least 3 providers")):
                r = await c.post("/files", files={"file": ("a", b"x")}, data={"policy": bad})
                assert r.status_code == 400 and msg in r.json()["detail"]
