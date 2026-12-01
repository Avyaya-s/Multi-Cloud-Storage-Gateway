"""HTTP API. Run with: uvicorn gateway.api.routes:app --reload

No authentication yet (JWT comes with api/auth.py): bind to localhost only.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Any
from urllib.parse import quote

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from gateway.core.chunker import SEGMENT_SIZE
from gateway.db.models import File
from gateway.db.repo import Repo, make_engine
from gateway.placement.placer import Placer
from gateway.placement.policy import PolicyError
from gateway.providers.registry import ProviderRegistry
from gateway.service import (
    FileNotAvailableError,
    FileService,
    NotEnoughShardsError,
    UploadFailedError,
    unlock_kek,
)
from gateway.settings import REPO_ROOT, Settings
from gateway.workers.gc import GarbageCollector, GcBusyError
from gateway.workers.scrubber import Scrubber, ScrubBusyError

log = logging.getLogger(__name__)


class FileOut(BaseModel):
    id: uuid.UUID
    name: str
    size: int
    policy: str
    status: str
    segment_count: int | None
    segment_size: int  # bytes per segment (size-adaptive)
    created_at: datetime

    @classmethod
    def of(cls, f: File, name: str) -> FileOut:
        return cls(
            id=f.id, name=name, size=f.size, policy=f.policy, status=f.status.value,
            segment_count=f.segment_count, segment_size=f.segment_size or SEGMENT_SIZE,
            created_at=f.created_at,
        )


class ShardOut(BaseModel):
    shard_index: int
    provider: str | None
    status: str
    object_key: str
    size: int


class SegmentOut(BaseModel):
    seg_index: int
    plain_len: int
    shards: list[ShardOut]


class PlacementOut(BaseModel):
    file_id: uuid.UUID
    segments: list[SegmentOut]


class EventOut(BaseModel):
    id: int
    ts: datetime
    type: str
    details: dict[str, Any]


class ProviderOut(BaseModel):
    name: str
    type: str
    jurisdiction: str
    endpoint: str
    up: bool
    latency_ms: float | None
    read_ms: float | None  # smoothed shard-fetch time from real downloads (None = not measured)
    shards: dict[str, int]  # shard status -> count


class ScrubOut(BaseModel):
    deep: bool
    files: int
    shards_checked: int
    missing_found: int
    corrupt_found: int
    unreachable: int
    repaired: int
    unrepaired: int
    healed_files: list[str]
    duration_s: float


class GcOut(BaseModel):
    sweep: bool
    orphans_deleted: int
    orphans_kept: int
    stale_uploads: int
    objects_deleted: int
    objects_kept: int
    files_removed: int
    swept: int
    sweep_skipped: list[str]
    duration_s: float


def _start_scheduler(scrubber: Scrubber, gc: GarbageCollector, cfg: Settings) -> AsyncIOScheduler:
    """Background workers; a run that overlaps another of its kind is skipped, not queued."""
    scheduler = AsyncIOScheduler()

    async def job(name: str, run: Callable[[], Awaitable[object]]) -> None:
        try:
            await run()
        except (ScrubBusyError, GcBusyError):
            log.info("scheduled %s skipped: still running from last time", name)
        except Exception:
            log.exception("scheduled %s failed", name)

    jobs = [
        ("scrub-quick", cfg.scrub_interval_s, lambda: scrubber.run(deep=False)),
        ("scrub-deep", cfg.deep_scrub_interval_s, lambda: scrubber.run(deep=True)),
        ("gc", cfg.gc_interval_s, lambda: gc.run(sweep=False)),
        ("gc-sweep", cfg.sweep_interval_s, lambda: gc.run(sweep=True)),
    ]
    for name, seconds, run in jobs:
        if seconds > 0:
            scheduler.add_job(job, "interval", seconds=seconds, args=[name, run], id=name,
                              max_instances=1, coalesce=True)
    scheduler.start()
    return scheduler


PROBE_TIMEOUT_S = 3.0
DASHBOARD_DIST = REPO_ROOT / "dashboard" / "dist"


def create_app(settings: Settings | None = None, registry: ProviderRegistry | None = None) -> FastAPI:
    """Build the app; tests inject settings and/or a provider registry."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg = settings or Settings.from_env()
        reg = registry or ProviderRegistry.from_yaml(cfg.providers_config)
        engine = make_engine(cfg.database_url)
        repo = Repo(engine)
        await repo.create_schema()
        await repo.sync_providers(reg.configs)
        kek = await unlock_kek(repo, cfg.admin_passphrase, cfg.kdf)
        await reg.open_all()
        placer = Placer(reg)
        app.state.service = FileService(
            repo, reg, placer, kek, latency_aware=cfg.latency_aware_reads,
            segment_size=cfg.fixed_segment_mb * 1024 * 1024 or None,
        )
        await app.state.service.migrate_plaintext_names()
        app.state.scrubber = Scrubber(repo, reg, placer)
        app.state.gc = GarbageCollector(repo, reg, placer)
        scheduler = _start_scheduler(app.state.scrubber, app.state.gc, cfg)
        try:
            yield
        finally:
            scheduler.shutdown(wait=False)
            await reg.close_all()
            await engine.dispose()

    app = FastAPI(title="SovereignStripe", version="0.1.0", lifespan=lifespan)

    def svc() -> FileService:
        return app.state.service

    @app.post("/files", status_code=status.HTTP_201_CREATED, response_model=FileOut)
    async def upload(file: UploadFile, policy: str = Form("any")) -> FileOut:
        """policy: any | recoverable_in_india | india_only (aliases: standard, sensitive)."""
        try:
            stored = await svc().upload(file.filename or "unnamed", file.file, policy, size_hint=file.size)
        except PolicyError as err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(err)) from err
        except UploadFailedError as err:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(err)) from err
        return FileOut.of(stored, svc().name_of(stored))

    @app.get("/files", response_model=list[FileOut])
    async def list_files() -> list[FileOut]:
        return [FileOut.of(f, svc().name_of(f)) for f in await svc().repo.list_files()]

    @app.get("/files/{file_id}", response_model=FileOut)
    async def get_file(file_id: uuid.UUID) -> FileOut:
        f = await svc().repo.get_file(file_id)
        if f is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found")
        return FileOut.of(f, svc().name_of(f))

    @app.get("/files/{file_id}/download")
    async def download(file_id: uuid.UUID) -> StreamingResponse:
        try:
            f, body = await svc().open_download(file_id)
        except FileNotAvailableError as err:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found or not available") from err
        except NotEnoughShardsError as err:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(err)) from err
        headers = {
            "Content-Length": str(f.size),  # lets clients detect a mid-stream failure
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(svc().name_of(f))}",
        }
        return StreamingResponse(body, media_type="application/octet-stream", headers=headers)

    @app.get("/files/{file_id}/placement", response_model=PlacementOut)
    async def placement(file_id: uuid.UUID) -> PlacementOut:
        if await svc().repo.get_file(file_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found")
        segments = await svc().repo.get_placement(file_id)
        return PlacementOut(
            file_id=file_id,
            segments=[
                SegmentOut(
                    seg_index=s.seg_index, plain_len=s.plain_len,
                    shards=[
                        ShardOut(shard_index=sh.shard_index, provider=sh.provider_id,
                                 status=sh.status.value, object_key=sh.object_key, size=sh.size)
                        for sh in s.shards
                    ],
                )
                for s in segments
            ],
        )

    @app.delete("/files/{file_id}", status_code=status.HTTP_202_ACCEPTED)
    async def delete_file(file_id: uuid.UUID, background: BackgroundTasks) -> dict[str, str]:
        try:
            await svc().soft_delete(file_id)
        except FileNotAvailableError as err:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found") from err
        background.add_task(svc().purge, file_id)
        return {"id": str(file_id), "status": "DELETED"}

    @app.get("/events", response_model=list[EventOut])
    async def list_events(limit: int = Query(50, ge=1, le=500)) -> list[EventOut]:
        """Most recent first."""
        return [
            EventOut(id=e.id, ts=e.ts, type=e.type, details=e.details_json)
            for e in await svc().repo.recent_events(limit)
        ]

    @app.get("/providers", response_model=list[ProviderOut])
    async def list_providers() -> list[ProviderOut]:
        """Each provider's live reachability (one probe now) and how many shards it holds."""
        registry = svc().registry
        counts = await svc().repo.shard_counts()

        async def probe(name: str) -> float | None:
            try:
                return await asyncio.wait_for(registry[name].probe(), PROBE_TIMEOUT_S)
            except Exception:  # down, unreachable or timed out
                return None

        latencies = await asyncio.gather(*(probe(c.name) for c in registry.configs))
        return [
            ProviderOut(
                name=c.name, type=c.type, jurisdiction=c.jurisdiction, endpoint=c.endpoint,
                up=ms is not None, latency_ms=ms, shards=counts.get(c.name, {}),
                read_ms=None if (est := svc().latency.estimate(c.name)) is None else est * 1000,
            )
            for c, ms in zip(registry.configs, latencies)
        ]

    @app.post("/admin/scrub", response_model=ScrubOut)
    async def scrub(deep: bool = False) -> ScrubOut:
        """Check every live file's shards now and rebuild missing/corrupt ones.

        deep=false: HEAD each shard (fast). deep=true: download and SHA-256 each shard.
        No authentication yet (JWT comes later): the API listens on 127.0.0.1 only.
        """
        try:
            report = await app.state.scrubber.run(deep=deep)
        except ScrubBusyError as err:
            raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from err
        return ScrubOut(**asdict(report))

    @app.post("/admin/gc", response_model=GcOut)
    async def collect_garbage(sweep: bool = False) -> GcOut:
        """Delete objects no live file needs: orphans, leftovers of failed uploads and deletes,
        stale uploads. sweep=true also deletes untracked bucket objects older than an hour.
        No authentication yet (JWT comes later): the API listens on 127.0.0.1 only.
        """
        try:
            report = await app.state.gc.run(sweep=sweep)
        except GcBusyError as err:
            raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from err
        return GcOut(**asdict(report))

    if DASHBOARD_DIST.is_dir():  # built with `npm run build` in dashboard/
        app.mount("/ui", StaticFiles(directory=DASHBOARD_DIST, html=True), name="ui")

        @app.middleware("http")
        async def no_stale_dashboard(request: Request, call_next):  # type: ignore[no-untyped-def]
            """index.html must never be cached: after a rebuild it names new asset files
            (assets/ have content hashes in their names, so those may be cached forever)."""
            response = await call_next(request)
            if request.url.path in ("/ui", "/ui/", "/ui/index.html"):
                response.headers["Cache-Control"] = "no-cache"
            return response

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/ui/" if DASHBOARD_DIST.is_dir() else "/docs")

    return app


app = create_app()
