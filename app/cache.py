import json
import logging
from typing import Any, Dict, Optional

import redis

from app.config import settings

logger = logging.getLogger("studifoto")


class NoOpFeedCache:
    """Disabled feed cache used when Redis caching is turned off."""

    enabled = False

    def get(self, user_id: int) -> Optional[Dict[str, Any]]:
        return None

    def set(self, user_id: int, payload: Dict[str, Any]) -> None:
        return None

    def invalidate(self) -> None:
        return None


class RedisFeedCache:
    """
    Cache-aside per-user feed store in shared Redis with O(1) atomic generation-counter
    invalidation so write mutations immediately maintain read-your-own-writes consistency
    across all stateless app instances.
    """

    VERSION_KEY = "studifoto:feed:ver"
    KEY_PREFIX = "studifoto:feed:v"
    enabled = True

    def __init__(self, redis_url: str, ttl_seconds: int = 60, client: Optional[Any] = None):
        self._ttl_seconds = ttl_seconds
        self._client = client or redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )

    def _current_version(self) -> str:
        val = self._client.get(self.VERSION_KEY)
        return str(val) if val is not None else "0"

    def _key(self, version: str, user_id: int) -> str:
        return f"{self.KEY_PREFIX}{version}:u{user_id}"

    def get(self, user_id: int) -> Optional[Dict[str, Any]]:
        try:
            ver = self._current_version()
            raw = self._client.get(self._key(ver, user_id))
            if not raw:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.warning(f"Feed cache GET failed (failing open to DB): {exc}")
            return None

    def set(self, user_id: int, payload: Dict[str, Any]) -> None:
        try:
            ver = self._current_version()
            self._client.setex(
                self._key(ver, user_id),
                self._ttl_seconds,
                json.dumps(payload),
            )
        except Exception as exc:
            logger.warning(f"Feed cache SET failed (continuing): {exc}")

    def invalidate(self) -> None:
        try:
            self._client.incr(self.VERSION_KEY)
        except Exception as exc:
            logger.warning(f"Feed cache INVALIDATE failed (continuing): {exc}")


_feed_cache: Optional[Any] = None


def get_feed_cache():
    global _feed_cache
    if _feed_cache is None:
        if settings.feed_cache_enabled:
            _feed_cache = RedisFeedCache(
                settings.redis_url, settings.feed_cache_ttl_seconds
            )
        else:
            _feed_cache = NoOpFeedCache()
    return _feed_cache


def set_feed_cache(cache: Any) -> None:
    global _feed_cache
    _feed_cache = cache


def reset_feed_cache() -> None:
    global _feed_cache
    _feed_cache = None
