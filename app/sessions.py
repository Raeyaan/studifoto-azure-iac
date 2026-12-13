import json
import secrets
import threading
import time
from typing import Any, Dict, Optional

import redis

from app.config import settings


class MemorySessionStore:
    """Process-local in-RAM session store (stateful per container/VM)."""

    def __init__(self, ttl_seconds: int):
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._sessions: Dict[str, tuple[Dict[str, Any], float]] = {}

    def create(self, payload: Dict[str, Any]) -> str:
        sid = secrets.token_urlsafe(32)
        expires_at = time.time() + self._ttl_seconds
        with self._lock:
            self._sessions[sid] = (dict(payload), expires_at)
        return sid

    def get(self, sid: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            entry = self._sessions.get(sid)
            if not entry:
                return None
            payload, expires_at = entry
            if expires_at < now:
                self._sessions.pop(sid, None)
                return None
            return dict(payload)

    def delete(self, sid: str) -> None:
        with self._lock:
            self._sessions.pop(sid, None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def ping(self) -> bool:
        return True


class RedisSessionStore:
    """Shared Redis-backed session store for stateless app instances."""

    KEY_PREFIX = "studifoto:session:"

    def __init__(self, redis_url: str, ttl_seconds: int, client: Optional[Any] = None):
        self._ttl_seconds = ttl_seconds
        self._client = client or redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    def _key(self, sid: str) -> str:
        return f"{self.KEY_PREFIX}{sid}"

    def create(self, payload: Dict[str, Any]) -> str:
        sid = secrets.token_urlsafe(32)
        self._client.setex(self._key(sid), self._ttl_seconds, json.dumps(payload))
        return sid

    def get(self, sid: str) -> Optional[Dict[str, Any]]:
        raw = self._client.get(self._key(sid))
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    def delete(self, sid: str) -> None:
        self._client.delete(self._key(sid))

    def ping(self) -> bool:
        return bool(self._client.ping())


_session_store: Optional[Any] = None


def get_session_store():
    global _session_store
    if _session_store is None:
        if settings.session_backend == "redis":
            _session_store = RedisSessionStore(
                settings.redis_url, settings.session_ttl_seconds
            )
        else:
            _session_store = MemorySessionStore(settings.session_ttl_seconds)
    return _session_store


def set_session_store(store: Any) -> None:
    global _session_store
    _session_store = store


def reset_session_store() -> None:
    global _session_store
    _session_store = None
