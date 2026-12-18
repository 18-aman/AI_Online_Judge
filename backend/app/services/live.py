"""Contest change notices for live standings (server-sent events).

Publishers call announce(contest_id) after committing a change that can move the standings:
a contest verdict, finalization or a correction. The stream endpoint recomputes on a notice
and also every 15 seconds, so a missed notice (Redis down, publisher crash) only delays an
update, never loses it. Notices carry no data; standings are always read from the database.
"""
from redis import RedisError

CHANNEL = "judge:contest:{}"


def announce(contest_id):
    if not contest_id:
        return
    from app.services.monitor import connection
    try:
        connection().publish(CHANNEL.format(contest_id), "changed")
    except RedisError:
        pass
