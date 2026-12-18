import time
from uuid import UUID, uuid4
from datetime import datetime, timedelta, timezone
import logging
from app.core.config import settings
from celery import Celery, signals
from celery.worker.state import active_requests
from app.services.resources import budget, builds
from app.services.monitor import pulse, record
from app.core.database import SessionLocal
from app.models.problem import Problem
from app.models.submission import Submission, ProblemRevision, Rejudge
from app.services.revisions import grading_args
from app.services.judge import run_code_in_docker
from app.services.live import announce
from app.core.clock import utcnow

celery_app = Celery(
    "online_judge_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    result_expires=600,
    worker_prefetch_multiplier=1,
    task_track_started=True,
)

slots = None


@signals.worker_init.connect
def worker_capacity(sender, **kwargs):
    global slots
    slots = sender.concurrency


@signals.heartbeat_sent.connect
def report_worker(**kwargs):
    with budget.cv:
        reserved = budget.capacity - budget.available
        waiting = len(budget.waiters)
    with builds.lock:
        used = builds.size
    pulse("worker", active=len(active_requests), slots=slots, waiting=waiting,
          reserved_mb=reserved, budget_mb=budget.capacity,
          cache_bytes=used, cache_limit=builds.capacity)


@celery_app.task(name="execute_preview")
def execute_preview(problem_id, language, code, custom_input, owner=None, revision=None):
    """Run examples or custom input. Never scores. A contest run passes its pinned revision."""
    from app.models.problem import TestCase
    from types import SimpleNamespace
    from uuid import UUID
    custom = [TestCase(id="custom", input_data=custom_input, expected_output=None)] if custom_input is not None else None
    with SessionLocal() as db:
        if revision:
            row = db.get(ProblemRevision, UUID(revision))
            if not row:
                return {"status": "Problem unavailable", "results": []}
            data = row.payload
            cases = custom or [SimpleNamespace(**c) for c in data["cases"] if not c["is_hidden"]]
            checker = data["checker"] if custom is None else None
            args = (language, code, cases, data["time_limit"], checker, data["signature_schema"], data["memory_limit"])
        else:
            problem = db.get(Problem, UUID(problem_id))
            if not problem:
                return {"status": "Problem unavailable", "results": []}
            cases = custom or db.query(TestCase).filter_by(
                problem_id=problem.id, is_hidden=False).order_by(TestCase.id).all()
            checker = problem.checker_code if custom is None and problem.has_custom_checker else None
            args = (language, code, cases, problem.time_limit, checker, problem.signature_schema, problem.memory_limit)
    start = time.monotonic()
    result = run_code_in_docker(*args, cache_owner=owner)
    if not execute_preview.request.called_directly:
        record("run", language, result, time.monotonic() - start)
    return result


MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=5)




@celery_app.task(name="execute_submission", acks_late=True, reject_on_worker_lost=True, ignore_result=True)
def execute_submission(submission_id: str, rejudge=False):
    model = Rejudge if rejudge else Submission
    sid, token = UUID(submission_id), uuid4()
    with SessionLocal.begin() as db:
        claimed = db.query(model).filter_by(id=sid, status="PENDING").filter(
            model.attempts < MAX_ATTEMPTS).update({
                "status": "RUNNING", "lease_id": token, "attempts": model.attempts + 1,
                "next_dispatch_at": utcnow() + LEASE})
        if not claimed:
            return
        row = db.get(model, sid)
        submission = db.get(Submission, row.submission_id) if rejudge else row
        owner = str(submission.user_id) if submission.user_id else None
        # A rejudge never changes official standings; only a correction does.
        contest_id = None if rejudge else submission.contest_id
        provenance = dict(row.runner or {})
        attempt = row.attempts
        wait_ms = max(0, round((utcnow() - row.created_at).total_seconds() * 1000)) if attempt == 1 and row.created_at else None
        if not row.revision_id:
            row.status, row.verdict = "FAILED", "Missing problem revision"
            row.lease_id = row.next_dispatch_at = None
            return
        revision = db.get(ProblemRevision, row.revision_id)
        args = grading_args(submission, revision)

    def owned(session):
        return session.query(model).filter_by(id=sid, status="RUNNING", lease_id=token)

    last = time.monotonic()

    def renew():
        nonlocal last
        if time.monotonic() - last < 60:
            return True
        with SessionLocal.begin() as session:
            last = time.monotonic()
            return bool(owned(session).update({"next_dispatch_at": utcnow() + LEASE}))

    start = time.monotonic()
    try:
        result = run_code_in_docker(*args, heartbeat=renew, cache_owner=owner, provenance=provenance)
    except Exception:
        logging.exception("Submission execution failed for %s", sid)
        result = {"status": "Internal Judge Error", "results": []}

    verdict = result["status"]
    retry = verdict == "Internal Judge Error" and attempt < MAX_ATTEMPTS
    failed = verdict in ("Error", "Internal Judge Error", "Invalid Input", "Runner version changed", "Runner image unavailable")
    with SessionLocal.begin() as db:
        saved = owned(db).update({
            "status": "PENDING" if retry else ("FAILED" if failed else "COMPLETED"),
            "lease_id": None,
            "next_dispatch_at": utcnow() + timedelta(seconds=10 * attempt) if retry else None,
            "verdict": None if retry else verdict,
            "runner": provenance or None,
            "results": None if retry else result["results"],
        })
    if saved and contest_id:
        announce(contest_id)
    if saved and not execute_submission.request.called_directly:
        record("rejudge" if rejudge else "submit", args[0], result, time.monotonic() - start, wait_ms)
