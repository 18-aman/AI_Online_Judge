"""Live contest standings as server-sent events.

GET /contests/{id}/standings/stream sends the standings (same body as /standings) at once,
then again whenever they change: on a notice from app.services.live, and on a 15-second
recheck that also covers state changes such as the contest ending. Unchanged rechecks send a
keep-alive comment. A stream ends after 10 minutes; clients reconnect.

The route authenticates with the bearer token but holds no database session while it waits:
each recompute opens a short one, so open streams never exhaust the connection pool.
"""
import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from redis import RedisError

from app.api.deps import get_current_user, oauth2_scheme
from app.core.config import settings
from app.core.database import SessionLocal
from app.services.live import CHANNEL

router = APIRouter()
RECHECK = 15
LIFETIME = 600


def _authenticate(token):
    with SessionLocal() as db:
        return get_current_user(token, db).id


def _standings(contest_id):
    from app.api.practice import leaderboard
    with SessionLocal() as db:
        return json.dumps(jsonable_encoder(leaderboard(contest_id, db)), sort_keys=True)


@router.get("/contests/{contest_id}/standings/stream")
async def standings_stream(contest_id: UUID, request: Request, token: str = Depends(oauth2_scheme)):
    await run_in_threadpool(_authenticate, token)
    first = await run_in_threadpool(_standings, contest_id)  # 404 before streaming if unknown

    async def events():
        from redis.asyncio import Redis
        client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(CHANNEL.format(contest_id))
        except (RedisError, OSError):
            pubsub = None
        last = first
        yield f"data: {first}\n\n"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + LIFETIME
        try:
            while loop.time() < deadline and not await request.is_disconnected():
                if pubsub is not None:
                    try:
                        await pubsub.get_message(ignore_subscribe_messages=True, timeout=RECHECK)
                        # Several verdicts often land together: drain them before recomputing.
                        while await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.3):
                            pass
                    except (RedisError, OSError):
                        pubsub = None
                else:
                    await asyncio.sleep(RECHECK)
                current = await run_in_threadpool(_standings, contest_id)
                if current != last:
                    last = current
                    yield f"data: {current}\n\n"
                else:
                    yield ": keep-alive\n\n"
        finally:
            try:
                if pubsub is not None:
                    await pubsub.aclose()
                await client.aclose()
            except (RedisError, OSError):
                pass

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
