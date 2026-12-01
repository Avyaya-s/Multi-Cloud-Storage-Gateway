"""Size-adaptive segment sizes."""

import io
import os
from pathlib import Path

import httpx

from gateway.api.routes import create_app
from gateway.core.chunker import LARGE_SEGMENT, MIB, SEGMENT_SIZE, choose_segment_size
from gateway.db.repo import Repo, make_engine
from gateway.placement.placer import Placer
from gateway.service import FileService, unlock_kek
from gateway.settings import Settings
from tests.fakes import memory_registry
from tests.unit.test_service import FAST_KDF, read_all


def test_tiers() -> None:
    assert choose_segment_size(None) == SEGMENT_SIZE  # size unknown: default
    assert choose_segment_size(0) == SEGMENT_SIZE
    assert choose_segment_size(2 * MIB) == SEGMENT_SIZE  # small files are one segment anyway
    assert choose_segment_size(64 * MIB) == SEGMENT_SIZE
    assert choose_segment_size(64 * MIB + 1) == LARGE_SEGMENT
    assert choose_segment_size(10 * 1024 * MIB) == LARGE_SEGMENT  # capped


def test_large_files_need_4x_fewer_requests() -> None:
    size = 1024 * MIB  # 1 GiB, 6 shard requests per segment
    assert (size // SEGMENT_SIZE * 6, size // LARGE_SEGMENT * 6) == (1536, 384)


async def _adaptive_service(tmp_path: Path) -> FileService:
    reg = memory_registry("a", "b", "c")
    repo = Repo(make_engine(f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"))
    await repo.create_schema()
    await repo.sync_providers(reg.configs)
    return FileService(repo, reg, Placer(reg, backoff_s=0), await unlock_kek(repo, "pw", FAST_KDF))


async def test_size_hint_picks_the_segment_size_and_it_is_recorded(tmp_path: Path) -> None:
    svc = await _adaptive_service(tmp_path)
    small = await svc.upload("small", io.BytesIO(b"x" * 1000), size_hint=1000)
    big = await svc.upload("big", io.BytesIO(b"y" * 1000), size_hint=100 * MIB)  # hint only
    assert (small.segment_size, big.segment_size) == (SEGMENT_SIZE, LARGE_SEGMENT)
    assert await read_all(svc, big.id) == b"y" * 1000  # a wrong hint never breaks correctness


async def test_fixed_size_overrides_adaptive(tmp_path: Path) -> None:
    svc = await _adaptive_service(tmp_path)
    svc.segment_size = 1 * MIB
    data = os.urandom(3 * MIB + 5)
    f = await svc.upload("x", io.BytesIO(data), size_hint=200 * MIB)
    assert (f.segment_size, f.segment_count) == (MIB, 4)
    assert await read_all(svc, f.id) == data


async def test_api_reports_segment_size_and_honours_fixed_setting(tmp_path: Path) -> None:
    settings = Settings(f"sqlite+aiosqlite:///{tmp_path / 'm.db'}", Path("unused"), "pw", FAST_KDF,
                        fixed_segment_mb=1)
    app = create_app(settings, memory_registry("in-1", "in-2", "abroad"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            meta = (await c.post("/files", files={"file": ("f", os.urandom(2 * MIB + 1))})).json()
            assert (meta["segment_size"], meta["segment_count"]) == (MIB, 3)
