import threading
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse

from azure.identity import DefaultAzureCredential
from azure.storage.blob import (
    BlobSasPermissions,
    BlobServiceClient,
    ContentSettings,
    generate_blob_sas,
)

from app.config import settings


class MemoryBlobPhotoStore:
    """In-memory object store stand-in for local unit testing without Azure."""

    def __init__(self):
        self._lock = threading.Lock()
        self._objects: Dict[str, Tuple[bytes, str]] = {}

    def upload(self, key: str, data: bytes, mime_type: str) -> None:
        with self._lock:
            self._objects[key] = (bytes(data), mime_type)

    def download(self, key: str) -> Tuple[bytes, str]:
        with self._lock:
            if key not in self._objects:
                raise KeyError(f"Blob not found: {key}")
            return self._objects[key]

    def generate_read_sas_url(self, key: str, ttl_minutes: int = 5) -> Optional[str]:
        return None

    def ping(self) -> bool:
        return True

    def clear(self) -> None:
        with self._lock:
            self._objects.clear()


class AzureBlobPhotoStore:
    """Azure Blob Storage client authenticated strictly via Managed Identity (no account keys)."""

    def __init__(self, account_url: str, container_name: str):
        self._account_url = account_url.rstrip("/")
        self._container_name = container_name
        parsed = urlparse(self._account_url)
        self._account_name = (parsed.hostname or "").split(".")[0]
        self._credential = DefaultAzureCredential()
        self._service_client = BlobServiceClient(
            account_url=self._account_url,
            credential=self._credential,
        )
        self._container_client = self._service_client.get_container_client(container_name)
        self._udk_lock = threading.Lock()
        self._udk = None
        self._udk_expiry: Optional[datetime] = None

    def upload(self, key: str, data: bytes, mime_type: str) -> None:
        self._container_client.upload_blob(
            name=key,
            data=data,
            overwrite=True,
            content_settings=ContentSettings(content_type=mime_type),
        )

    def download(self, key: str) -> Tuple[bytes, str]:
        blob_client = self._container_client.get_blob_client(key)
        props = blob_client.get_blob_properties()
        data = blob_client.download_blob().readall()
        content_type = (
            props.content_settings.content_type
            if props.content_settings and props.content_settings.content_type
            else "application/octet-stream"
        )
        return data, content_type

    def _get_user_delegation_key(self):
        now = datetime.now(timezone.utc)
        with self._udk_lock:
            if (
                self._udk is None
                or self._udk_expiry is None
                or self._udk_expiry - now < timedelta(minutes=15)
            ):
                key_start = now - timedelta(minutes=1)
                key_expiry = now + timedelta(minutes=60)
                self._udk = self._service_client.get_user_delegation_key(
                    key_start_time=key_start,
                    key_expiry_time=key_expiry,
                )
                self._udk_expiry = key_expiry
            return self._udk

    def generate_read_sas_url(self, key: str, ttl_minutes: int = 5) -> str:
        now = datetime.now(timezone.utc)
        udk = self._get_user_delegation_key()
        sas_token = generate_blob_sas(
            account_name=self._account_name,
            container_name=self._container_name,
            blob_name=key,
            user_delegation_key=udk,
            permission=BlobSasPermissions(read=True),
            start=now - timedelta(minutes=1),
            expiry=now + timedelta(minutes=ttl_minutes),
        )
        return f"{self._account_url}/{self._container_name}/{key}?{sas_token}"

    def ping(self) -> bool:
        return bool(self._container_client.exists())


_photo_store = None


def get_photo_store():
    global _photo_store
    if _photo_store is None:
        if settings.storage_account_url:
            _photo_store = AzureBlobPhotoStore(
                settings.storage_account_url, settings.storage_container_name
            )
        else:
            _photo_store = MemoryBlobPhotoStore()
    return _photo_store


def set_photo_store(store) -> None:
    global _photo_store
    _photo_store = store


def reset_photo_store() -> None:
    global _photo_store
    _photo_store = None
