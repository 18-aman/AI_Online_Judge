"""Republish missed deliveries and reclaim expired worker leases."""
import logging
import time
from datetime import timedelta

from app.core.database import SessionLocal
from app.models.submission import Submission, Rejudge
from app.services.contests import finalize_due
from app.services.monitor import pulse
from app.worker import MAX_ATTEMPTS, execute_submission, utcnow


def recover_due():
    for model in (Submission, Rejudge):
        recover_model(model)


def recover_model(model):
    now = utcnow()
    ready = []
    with SessionLocal.begin() as db:
        rows = db.query(model).filter(
            model.status.in_(["PENDING", "RUNNING"]),
            model.next_dispatch_at <= now
        ).order_by(model.next_dispatch_at).limit(50).with_for_update(skip_locked=True)
        for row in rows:
            row.lease_id = None
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "FAILED"
                row.verdict = "Internal Judge Error"
                row.next_dispatch_at = None
            else:
                row.status = "PENDING"
                row.next_dispatch_at = now + timedelta(minutes=2)
                ready.append(str(row.id))

    # Commit before contacting Redis. A crash here leaves a future retry scheduled.
    for sid in ready:
        try:
            execute_submission.apply_async(args=[sid, True] if model is Rejudge else [sid], retry=False)
        except Exception:
            logging.warning("Broker unavailable, will retry outstanding submissions")
            break


if __name__ == "__main__":
    while True:
        try:
            recover_due()
            finalize_due(SessionLocal)
            pulse("dispatcher")
        except Exception:
            logging.exception("Submission recovery failed")
        time.sleep(10)
