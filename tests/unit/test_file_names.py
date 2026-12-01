"""File names are stored encrypted in the metadata database."""

import io
import os
import uuid
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import text

from gateway.core import crypto
from gateway.db.repo import Repo, make_engine
from gateway.placement.placer import Placer
from gateway.service import FileService, unlock_kek
from tests.fakes import memory_registry
from tests.unit.test_service import FAST_KDF, make_service

KEY = os.urandom(32)


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=300))
def test_name_round_trip(name: str) -> None:
    fid = uuid.uuid4()
    assert crypto.decrypt_name(KEY, fid, crypto.encrypt_name(KEY, fid, name)) == name


def test_ciphertext_is_bound_to_its_file_and_key() -> None:
    fid = uuid.uuid4()
    blob = crypto.encrypt_name(KEY, fid, "exam-results.pdf")
    assert b"exam" not in blob
    assert crypto.encrypt_name(KEY, fid, "exam-results.pdf") != blob  # random nonce each time
    with pytest.raises(InvalidTag):
        crypto.decrypt_name(KEY, uuid.uuid4(), blob)  # copied onto another file's row
    with pytest.raises(InvalidTag):
        crypto.decrypt_name(os.urandom(32), fid, blob)  # wrong key
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(InvalidTag):
        crypto.decrypt_name(KEY, fid, tampered)


def test_name_key_is_separate_from_other_keys() -> None:
    kek = os.urandom(32)
    assert crypto.derive_name_key(kek) not in (kek, crypto.derive_content_hmac_key(kek))


async def test_database_never_holds_the_plaintext_name(tmp_path: Path) -> None:
    svc = await make_service(tmp_path, memory_registry("a", "b", "c"))
    f = await svc.upload("Confidential-Salaries-2026.xlsx", io.BytesIO(b"data"))
    async with svc.repo.engine.connect() as conn:
        columns = [r[1] for r in (await conn.execute(text("PRAGMA table_info(files)"))).all()]
        raw = (await conn.execute(text("SELECT * FROM files"))).all()
    assert "name" not in columns
    assert b"Salaries" not in repr(raw).encode() and "Salaries" not in repr(raw)
    assert svc.name_of(f) == "Confidential-Salaries-2026.xlsx"


async def test_old_plaintext_database_is_migrated(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'old.db'}"
    engine = make_engine(url)
    async with engine.begin() as conn:  # the files table as it looked before encryption
        await conn.execute(text(
            "CREATE TABLE files (id CHAR(32) PRIMARY KEY, name VARCHAR(1024) NOT NULL, size BIGINT,"
            " content_hmac VARCHAR(64), policy VARCHAR(32), wrapped_dek BLOB, nonce_prefix BLOB,"
            " segment_count INTEGER, status VARCHAR(8), created_at DATETIME)"))
        fid = uuid.uuid4()
        await conn.execute(text(
            "INSERT INTO files VALUES (:id, 'old-report.pdf', 1, NULL, 'standard', x'00', x'00', 1,"
            " 'ACTIVE', '2026-01-01 00:00:00')"), {"id": fid.hex})

    repo = Repo(engine)
    await repo.create_schema()
    reg = memory_registry("a")
    await repo.sync_providers(reg.configs)
    svc = FileService(repo, reg, Placer(reg), await unlock_kek(repo, "pw", FAST_KDF))
    assert await svc.migrate_plaintext_names() == 1
    assert await svc.migrate_plaintext_names() == 0  # idempotent

    f = await repo.get_file(fid)
    assert f is not None and svc.name_of(f) == "old-report.pdf"
    async with engine.connect() as conn:
        columns = [r[1] for r in (await conn.execute(text("PRAGMA table_info(files)"))).all()]
    assert "name" not in columns
