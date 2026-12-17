"""Bounded, best-effort telemetry for the local judge worker."""
from datetime import datetime, timezone
from functools import lru_cache
import json
from math import ceil
import time

from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import func

from app.core.config import settings
from app.models.submission import Submission

PREFIX = "judge:monitor:v1:"
SAMPLES = PREFIX + "samples"
WINDOW = 900
LIMIT = 500


@lru_cache
def connection():
    return Redis.from_url(settings.REDIS_URL, socket_timeout=0.4, socket_connect_timeout=0.4,
                          retry=Retry(NoBackoff(), 0), decode_responses=True)


def pulse(service, **values):
    try:
        connection().set(PREFIX + service, json.dumps(values), ex=35 if service == "dispatcher" else 15)
    except RedisError:
        pass


def record(kind, language, result, elapsed, wait_ms=None):
    metrics = result.get("metrics", {})
    sample = dict(at=int(time.time()), kind=kind, language=language,
                  ms=round(elapsed * 1000), wait=wait_ms, cache=metrics.get("cache", "bypass"),
                  build=metrics.get("build_ms", 0), error=result["status"] == "Internal Judge Error")
    try:
        pipe = connection().pipeline()
        pipe.lpush(SAMPLES, json.dumps(sample)).ltrim(SAMPLES, 0, LIMIT - 1).expire(SAMPLES, WINDOW).execute()
    except RedisError:
        pass


def percentile(values, p):
    return sorted(values)[ceil(len(values) * p / 100) - 1] if values else None


def summarize(samples, now):
    recent = [r for r in samples if 0 <= now - r["at"] < WINDOW]
    times = [r["ms"] for r in recent]
    waits = [r["wait"] for r in recent if r["wait"] is not None]
    hits = sum(r["cache"] == "hit" for r in recent)
    builds = [r["build"] for r in recent if r["cache"] == "miss"]
    buckets = [0] * 15
    groups = {}
    for row in recent:
        buckets[14 - (now - row["at"]) // 60] += 1
        groups.setdefault(row["language"], []).append(row["ms"])
    return {
        "count": len(recent), "submissions": sum(r["kind"] == "submit" for r in recent),
        "rejudges": sum(r["kind"] == "rejudge" for r in recent),
        "errors": sum(r["error"] for r in recent), "hits": hits, "misses": len(builds),
        "p50": percentile(times, 50), "p95": percentile(times, 95),
        "wait_p95": percentile(waits, 95), "build_p50": percentile(builds, 50),
        "buckets": buckets,
        "languages": [{"name": name, "jobs": len(values), "p95": percentile(values, 95)}
                      for name, values in sorted(groups.items(), key=lambda pair: -len(pair[1]))]
    }


def snapshot(db):
    rows = db.query(Submission.status, func.count(), func.min(Submission.created_at)).filter(
        Submission.status.in_(["PENDING", "RUNNING"])).group_by(Submission.status).all()
    now = datetime.now(timezone.utc)
    counts = {status: n for status, n, _ in rows}
    oldest = next((stamp for status, _, stamp in rows if status == "PENDING"), None)
    data = {"at": now, "pending": counts.get("PENDING", 0), "running": counts.get("RUNNING", 0),
            "oldest_seconds": max(0, int((now.replace(tzinfo=None) - oldest).total_seconds())) if oldest else None}
    try:
        pipe = connection().pipeline(transaction=False)
        worker, dispatcher, queue, samples = (pipe.get(PREFIX + "worker").exists(PREFIX + "dispatcher")
            .llen("celery").lrange(SAMPLES, 0, LIMIT - 1).execute())
        return {**data, "redis": True, "worker": json.loads(worker) if worker else None,
                "dispatcher": bool(dispatcher), "queue": queue,
                "recent": summarize([json.loads(s) for s in samples], int(now.timestamp()))}
    except RedisError:
        return {**data, "redis": False, "worker": None, "dispatcher": None, "queue": None, "recent": None}


def readiness(db):
    """Per-dependency readiness. Liveness stays at /health; this answers "can we judge work?".

    The worker and dispatcher are ready only while their heartbeat keys are fresh
    (15 s and 35 s expiry), so a stopped process turns readiness off within a minute.
    """
    from sqlalchemy import text
    checks = {"database": False, "redis": False, "worker": False, "dispatcher": False}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        db.rollback()
    try:
        redis = connection()
        redis.ping()
        checks["redis"] = True
        checks["worker"] = bool(redis.exists(PREFIX + "worker"))
        checks["dispatcher"] = bool(redis.exists(PREFIX + "dispatcher"))
    except RedisError:
        pass
    return checks
