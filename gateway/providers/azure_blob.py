"""Azure Blob Storage adapter: the same interface as S3, over Azure's own (non-S3) API.

Mapping: S3 bucket -> Azure container, S3 object -> Azure blob. Proves the gateway is not
tied to one vendor's API: only this file knows Azure exists.
"""

from __future__ import annotations

import time

from azure.core.credentials import AzureNamedKeyCredential
from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
from azure.storage.blob.aio import BlobServiceClient, ContainerClient

from gateway.providers.base import ObjectInfo, ProviderError, ShardNotFoundError, StorageProvider

_PROBE_KEY = "__sovereignstripe_probe__"  # never written; shard keys are 32-char hex

# Fail fast on connect, like the S3 adapter: our placer/download/scrubber do their own retries.
_CONNECT_TIMEOUT_S = 2


class AzureBlobProvider(StorageProvider):
    def __init__(
        self,
        name: str,
        jurisdiction: str,
        endpoint: str,  # https://<account>.blob.core.windows.net
        container: str,
        account_name: str,
        account_key: str,
        create_container: bool = True,
        timeout_s: float = 15.0,
    ) -> None:
        super().__init__(name, jurisdiction)
        self.endpoint = endpoint
        self.bucket = container  # same attribute name as the S3 adapter
        self._credential = AzureNamedKeyCredential(account_name, account_key)
        self._create = create_container
        self._opts = {"connection_timeout": _CONNECT_TIMEOUT_S, "read_timeout": timeout_s, "retry_total": 0}
        self._service: BlobServiceClient | None = None
        self._container: ContainerClient | None = None

    async def open(self) -> None:
        if self._service is not None:
            return
        self._service = BlobServiceClient(self.endpoint, credential=self._credential, **self._opts)
        self._container = self._service.get_container_client(self.bucket)
        if self._create:
            try:
                await self._container.create_container()
            except ResourceExistsError:
                pass
            except AzureError as err:
                raise ProviderError(f"{self.name}: cannot access container") from err

    async def close(self) -> None:
        if self._service is not None:
            await self._service.close()
        self._service, self._container = None, None

    def _c(self) -> ContainerClient:
        if self._container is None:
            raise ProviderError(f"{self.name}: provider not open")
        return self._container

    async def put(self, key: str, data: bytes) -> None:
        try:
            await self._c().upload_blob(key, data, overwrite=True)
        except AzureError as err:
            raise ProviderError(f"{self.name}: put failed") from err

    async def get(self, key: str) -> bytes:
        try:
            stream = await self._c().download_blob(key)
            return await stream.readall()
        except ResourceNotFoundError as err:
            raise ShardNotFoundError(f"{self.name}: {key} not found") from err
        except AzureError as err:
            raise ProviderError(f"{self.name}: get failed") from err

    async def head(self, key: str) -> bool:
        try:
            return await self._c().get_blob_client(key).exists()
        except AzureError as err:
            raise ProviderError(f"{self.name}: head failed") from err

    async def delete(self, key: str) -> None:
        try:
            await self._c().delete_blob(key)
        except ResourceNotFoundError:
            pass  # deleting a missing key is not an error (same contract as S3)
        except AzureError as err:
            raise ProviderError(f"{self.name}: delete failed") from err

    async def probe(self) -> float:
        """Ask for a blob that never exists: BlobNotFound proves reachability, valid
        credentials and an existing container (ContainerNotFound is a failure)."""
        start = time.perf_counter()
        try:
            await self._c().get_blob_client(_PROBE_KEY).get_blob_properties()
        except ResourceNotFoundError as err:
            if getattr(err, "error_code", None) != "BlobNotFound":
                raise ProviderError(f"{self.name}: probe failed ({err.error_code})") from err
        except AzureError as err:
            raise ProviderError(f"{self.name}: probe failed") from err
        return (time.perf_counter() - start) * 1000

    async def list_objects(self) -> list[ObjectInfo]:
        try:
            return [ObjectInfo(b.name, b.last_modified) async for b in self._c().list_blobs()]
        except AzureError as err:
            raise ProviderError(f"{self.name}: list failed") from err
