from datetime import datetime, timezone


def utcnow():
    """Current UTC time without tzinfo, matching the naive UTC values stored in the database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
