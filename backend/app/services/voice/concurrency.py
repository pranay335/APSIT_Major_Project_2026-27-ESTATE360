"""Distributed Call Safety & Concurrency Coordinator.
Phase 14 — Multi-instance call turn and booking idempotency safety.

Provides distributed locking and idempotency tracking using Redis when available,
with clean, non-blocking fallback to local in-memory async primitives for single-instance
and development environments.
"""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import time
from typing import Any, AsyncIterator

from app.core.config import settings
from app.services.voice.observability import log_voice_event

logger = logging.getLogger(__name__)


class DistributedCallSafetyCoordinator:
    """Coordinates distributed locks and idempotency across multiple voice gateway instances.
    Guards turn processing, site visit booking, escalation creation, and call completion.
    """

    def __init__(self, redis_url: str | None = None):
        self.redis_url = redis_url or settings.estate360_redis_url
        self._redis_client: Any | None = None
        self._redis_checked: bool = False
        # Local fallback structures for single-instance / test mode
        self._local_locks: dict[str, asyncio.Lock] = {}
        self._local_idempotency_store: dict[str, dict[str, Any]] = {}

    async def _get_redis(self) -> Any | None:
        if self._redis_checked:
            return self._redis_client

        self._redis_checked = True
        if not self.redis_url:
            return None

        try:
            import redis.asyncio as aioredis
            client = aioredis.from_url(self.redis_url, decode_responses=True, socket_timeout=1.0)
            await client.ping()
            self._redis_client = client
            logger.info("Connected to Redis for distributed call safety: %s", self.redis_url)
            return self._redis_client
        except Exception as e:
            logger.debug("Redis unavailable (%s), using in-memory call safety coordinator.", e)
            self._redis_client = None
            return None

    def _get_local_lock(self, key: str) -> asyncio.Lock:
        if key not in self._local_locks:
            self._local_locks[key] = asyncio.Lock()
        return self._local_locks[key]

    @asynccontextmanager
    async def acquire_lock(
        self,
        lock_name: str,
        timeout_seconds: float = 5.0,
        expire_seconds: int = 10,
    ) -> AsyncIterator[bool]:
        """Acquires a distributed lock using Redis SET NX EX, or falls back to an in-memory lock.
        Yields True if acquired, False otherwise.
        """
        redis = await self._get_redis()
        lock_key = f"lock:call_safety:{lock_name}"

        if redis is not None:
            acquired = False
            token = f"{time.time()}"
            start = time.perf_counter()
            try:
                while time.perf_counter() - start < timeout_seconds:
                    res = await redis.set(lock_key, token, nx=True, ex=expire_seconds)
                    if res:
                        acquired = True
                        break
                    await asyncio.sleep(0.05)

                if acquired:
                    log_voice_event("distributed_lock_acquired", {"lock": lock_name, "mode": "redis"})
                    try:
                        yield True
                    finally:
                        # Clean release if token matches
                        try:
                            val = await redis.get(lock_key)
                            if val == token:
                                await redis.delete(lock_key)
                        except Exception:
                            pass
                else:
                    log_voice_event("distributed_lock_failed", {"lock": lock_name, "mode": "redis"})
                    yield False
            except Exception as e:
                logger.error("Redis lock error on %s: %s", lock_name, e)
                yield False
        else:
            lock = self._get_local_lock(lock_key)
            try:
                async with asyncio.timeout(timeout_seconds):
                    async with lock:
                        log_voice_event("distributed_lock_acquired", {"lock": lock_name, "mode": "in_memory"})
                        yield True
            except (TimeoutError, asyncio.TimeoutError):
                log_voice_event("distributed_lock_failed", {"lock": lock_name, "mode": "in_memory"})
                yield False

    async def check_and_set_idempotency(
        self,
        key: str,
        scope: str = "general",
        ttl_seconds: int = 3600,
        result_payload: dict[str, Any] | None = None,
    ) -> tuple[bool, dict[str, Any] | None]:
        """Checks if an operation with this idempotency key was already completed.
        Returns: (is_duplicate: bool, existing_payload: dict | None).
        If not duplicate, marks the key as in-progress / completed.
        """
        redis = await self._get_redis()
        idemp_key = f"idemp:{scope}:{key}"

        if redis is not None:
            try:
                import json
                existing = await redis.get(idemp_key)
                if existing:
                    try:
                        parsed = json.loads(existing)
                    except Exception:
                        parsed = {"stored": existing}
                    return True, parsed

                payload = result_payload or {"status": "in_progress", "timestamp": datetime.now(timezone.utc).isoformat()}
                await redis.set(idemp_key, json.dumps(payload), ex=ttl_seconds)
                return False, None
            except Exception as e:
                logger.error("Redis idempotency error on %s: %s", key, e)
                return False, None
        else:
            if idemp_key in self._local_idempotency_store:
                return True, self._local_idempotency_store[idemp_key]

            payload = result_payload or {"status": "in_progress", "timestamp": datetime.now(timezone.utc).isoformat()}
            self._local_idempotency_store[idemp_key] = payload
            return False, None


# Global singleton instance for injection or direct use
_coordinator: DistributedCallSafetyCoordinator | None = None


def get_call_safety_coordinator() -> DistributedCallSafetyCoordinator:
    global _coordinator
    if _coordinator is None:
        _coordinator = DistributedCallSafetyCoordinator()
    return _coordinator
