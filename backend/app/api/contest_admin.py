"""Admin-only contest operations: finalization, bulk rejudges, corrections and the audit log."""
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin_user
from app.core.database import get_db
from app.models import Contest, ContestAudit, Rejudge, Submission, User
from app.services.contests import NotReady, correct, finalize, state, utcnow
from app.services.revisions import capture

router = APIRouter(dependencies=[Depends(get_current_admin_user)])

MAX_BULK_REJUDGE = 500


class FinalizeRequest(BaseModel):
    force: bool = False


@router.post("/contests/{contest_id}/finalize")
def finalize_contest(contest_id: uuid.UUID, request: FinalizeRequest, db: Session = Depends(get_db),
                     admin: User = Depends(get_current_admin_user)):
    try:
        contest = finalize(db, contest_id, admin=admin, force=request.force)
    except NotReady as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"id": contest.id, "state": state(contest)}


class BulkRejudge(BaseModel):
    mode: Literal["original", "current"] = "current"


@router.post("/contests/{contest_id}/rejudge", status_code=202)
def rejudge_contest(contest_id: uuid.UUID, request: BulkRejudge, db: Session = Depends(get_db),
                    admin: User = Depends(get_current_admin_user)):
    """Queue a non-scoring rejudge of every judged contest submission.

    Rejudges never change official verdicts. Apply them with a correction once reviewed.
    """
    from app.worker import execute_submission
    contest = db.get(Contest, contest_id)
    if not contest or utcnow() < contest.end_time:
        raise HTTPException(409, "Rejudge a contest after it ends.")
    busy = db.query(Rejudge.submission_id).filter(Rejudge.status.in_(["PENDING", "RUNNING"]))
    rows = db.query(Submission).filter(Submission.contest_id == contest_id,
                                       Submission.status.in_(["COMPLETED", "FAILED"]),
                                       Submission.id.not_in(busy)).limit(MAX_BULK_REJUDGE + 1).all()
    if len(rows) > MAX_BULK_REJUDGE:
        raise HTTPException(422, f"Too many submissions to rejudge at once (limit {MAX_BULK_REJUDGE}).")
    if request.mode == "original" and any(not r.revision_id or not r.runner for r in rows):
        raise HTTPException(409, "Some submissions have no recorded grading environment. Choose current instead.")
    now = utcnow()
    current = {pid: capture(db, pid) for pid in {r.problem_id for r in rows}} if request.mode == "current" else {}
    queued = []
    for sub in rows:
        rid = uuid.uuid4()
        original = request.mode == "original"
        db.add(Rejudge(id=rid, submission_id=sub.id, requested_by=admin.id, mode=request.mode,
                       revision_id=sub.revision_id if original else current[sub.problem_id],
                       runner=sub.runner if original else None, next_dispatch_at=now + timedelta(minutes=2)))
        queued.append(rid)
    db.commit()
    for rid in queued:
        try:
            execute_submission.delay(str(rid), True)
        except Exception:
            # The dispatcher republishes anything still pending.
            db.query(Rejudge).filter(Rejudge.id.in_(queued), Rejudge.status == "PENDING").update(
                {"next_dispatch_at": now}, synchronize_session=False)
            db.commit()
            break
    return {"queued": len(queued)}


class Correction(BaseModel):
    reason: str = Field(min_length=10, max_length=2000)


@router.post("/contests/{contest_id}/corrections")
def correct_contest(contest_id: uuid.UUID, request: Correction, db: Session = Depends(get_db),
                    admin: User = Depends(get_current_admin_user)):
    contest = db.get(Contest, contest_id)
    if contest and db.query(Rejudge.id).join(Submission, Submission.id == Rejudge.submission_id).filter(
            Submission.contest_id == contest_id, Rejudge.status.in_(["PENDING", "RUNNING"])).first():
        raise HTTPException(409, "Wait for running rejudges to finish before correcting results.")
    try:
        correct(db, contest_id, admin, request.reason.strip())
    except NotReady as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"id": contest_id, "corrected": True}


@router.get("/contests/{contest_id}/audit")
def audit_log(contest_id: uuid.UUID, db: Session = Depends(get_db)):
    rows = db.query(ContestAudit.id, ContestAudit.action, ContestAudit.reason, ContestAudit.changes,
                    ContestAudit.created_at, User.username.label("admin")).outerjoin(
        User, User.id == ContestAudit.admin_id).filter(ContestAudit.contest_id == contest_id).order_by(
        ContestAudit.created_at.desc()).limit(50)
    return [dict(r._mapping) for r in rows]


@router.post("/submissions/{sid}/retry", status_code=202)
def retry_failed(sid: uuid.UUID, db: Session = Depends(get_db)):
    """Re-grade an infrastructure failure against the same pinned revision.

    Only FAILED submissions qualify: a real verdict is never retried.
    """
    updated = db.query(Submission).filter_by(id=sid, status="FAILED").update(
        {"status": "PENDING", "attempts": 0, "verdict": None, "results": None,
         "lease_id": None, "next_dispatch_at": utcnow()})
    if not updated:
        raise HTTPException(409, "Only submissions that failed to grade can be retried.")
    db.commit()
    return {"id": sid, "status": "PENDING"}
