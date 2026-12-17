"""Shared fixed-window quotas for expensive operations."""
from functools import lru_cache

from fastapi import HTTPException, Request
from redis import Redis, RedisError
from app.core.config import settings

QUOTAS = {
    "login": ("auth", 15), "register": ("auth", 15),
    "rejudge": ("execution", 20),
    "run": ("execution", 20), "submit": ("execution", 20),
    "generate-testcases": ("generation", 4), "comments": ("comments", 8),
    **{action: ("coach", 10) for action in
       ("mentor", "debug", "review", "complexity", "explain", "interview")},
}


@lru_cache
def store():
    return Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)


def quota(request: Request):
    if not (settings.HARDENED or settings.RATE_LIMITS) or request.method != "POST":
        return
    action = request.url.path.rstrip("/").split("/")[-1]
    if action not in QUOTAS:
        return
    group, limit = QUOTAS[action]
    host = request.client.host if request.client else "unknown"
    key = f"quota:{group}:{host}"
    try:
        count, _, ttl = store().pipeline().incr(key).expire(key, 60, nx=True).ttl(key).execute()
    except RedisError as exc:
        raise HTTPException(503, "Request limiter unavailable") from exc
    if count > limit:
        raise HTTPException(429, f"Too many requests. Retry in {max(1, ttl)} seconds.",
                            headers={"Retry-After": str(max(1, ttl))})
