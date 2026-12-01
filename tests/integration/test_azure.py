"""Azure adapter against Azurite, Microsoft's local Azure Storage emulator.

    docker compose -f deploy/docker-compose.yml --env-file .env --profile azure up -d azurite

Skipped when Azurite is not running. The account name/key below are Azurite's published,
well-known development credentials (not secrets).
"""

from __future__ import annotations

import os
import uuid

import pytest

from gateway.providers.azure_blob import AzureBlobProvider
from gateway.providers.base import ProviderError, ShardNotFoundError
from tests.integration.conftest import _port_open

pytestmark = pytest.mark.skipif(not _port_open(10000), reason="azurite not running")

ACCOUNT = "devstoreaccount1"
KEY = "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
ENDPOINT = f"http://127.0.0.1:10000/{ACCOUNT}"


def provider(container: str, create: bool = True) -> AzureBlobProvider:
    return AzureBlobProvider("azurite", "IN", ENDPOINT, container, ACCOUNT, KEY, create_container=create)


async def test_full_contract() -> None:
    p = provider(f"ss-{uuid.uuid4().hex[:12]}")
    await p.open()
    try:
        assert await p.probe() >= 0
        data = os.urandom(300_000)
        await p.put("k1", data)
        assert await p.head("k1") and await p.get("k1") == data
        await p.put("k1", b"overwritten")  # overwrite must be allowed (scrubber repairs in place)
        assert await p.get("k1") == b"overwritten"
        assert [o.key for o in await p.list_objects()] == ["k1"]
        await p.delete("k1")
        await p.delete("k1")  # deleting a missing key is not an error
        assert not await p.head("k1")
        with pytest.raises(ShardNotFoundError):
            await p.get("k1")
    finally:
        await p._c().delete_container()
        await p.close()


async def test_probe_fails_for_a_missing_container() -> None:
    p = provider("no-such-container-xyz", create=False)
    await p.open()
    try:
        with pytest.raises(ProviderError, match="ContainerNotFound"):
            await p.probe()
    finally:
        await p.close()
