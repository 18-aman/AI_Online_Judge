import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import List
from app.languages import Language
from app.services.ai_mentor import (CoachUnavailable, get_code_debug, get_code_explanation, get_code_review,
                                     get_complexity_analysis, get_mentor_hint)
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload
from app.services.catalog import Filters, catalog_query, page_rows, search_page, overview
from app.core.database import get_db
from app.models.problem import Problem, TestCase
from app.models.submission import Submission, ProblemRevision
from app.services.revisions import capture
from app.models.user import User, UserRole
from app.schemas.problem import ProblemResponse, ProblemDetailResponse, TestCaseResponse
from app.api.deps import get_current_user
from app.models.contest import Contest, ContestProblem
from app.services.catalog import require_open
from app.core.clock import utcnow

router = APIRouter(dependencies=[Depends(get_current_user)])

@router.get("/", response_model=List[ProblemResponse])
def get_problems(skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    query, _ = catalog_query(db, current_user.id)
    return [ProblemResponse.model_validate(p).model_copy(update={"user_status": status})
            for p, status in page_rows(query, skip, limit, compact=False)]


@router.post("/catalog")
def catalog(filters: Filters, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return search_page(db, user.id, filters)


@router.get("/catalog/overview")
def catalog_stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return overview(db, user.id)


@router.get("/{problem_id}", response_model=ProblemDetailResponse)
def get_problem(problem_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_open(db, problem_id, user)
    problem = db.query(Problem).options(
        selectinload(Problem.test_cases.and_(TestCase.is_hidden.is_(False))),
        selectinload(Problem.topics)).filter(Problem.id == problem_id, Problem.archived.is_(False)).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
        
    public_test_cases = [tc for tc in problem.test_cases if not tc.is_hidden]
    response_data = ProblemDetailResponse.model_validate(problem)
    response_data.test_cases = [TestCaseResponse.model_validate(tc) for tc in public_test_cases]
    return response_data

class SubmitCodeRequest(BaseModel):
    contest_id: uuid.UUID | None = None
    hint_level: int = Field(1, ge=1, le=3)
    code: str = Field(min_length=1, max_length=100_000)
    language: Language

@router.post("/{problem_id}/submit")
def submit_code(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    problem = db.query(Problem).filter_by(id=problem_id, archived=False).with_for_update().first()
    if not problem:
        raise HTTPException(404, "Problem unavailable.")
    now = utcnow()
    if request.contest_id:
        # Contest entries grade against the revision frozen at scheduling, never the live problem.
        revision_id = live_entry(db, request.contest_id, problem_id).revision_id or capture(db, problem_id)
    else:
        require_open(db, problem_id, current_user)
        revision_id = capture(db, problem_id)
    submission = Submission(
        revision_id=revision_id,
        contest_id=request.contest_id, created_at=now,
        id=uuid.uuid4(),
        problem_id=problem_id,
        user_id=current_user.id,
        code=request.code,
        language=request.language,
        next_dispatch_at=now + timedelta(minutes=2),
        status="PENDING"
    )
    db.add(submission)
    sid = submission.id
    db.commit()
    from app.worker import execute_submission
    try:
        execute_submission.delay(str(sid))
    except Exception:
        logging.warning("Initial dispatch failed for %s, queued for recovery", sid)
        db.query(Submission).filter_by(id=sid, status="PENDING").update({"next_dispatch_at": now})
        db.commit()
    return {"submission_id": str(sid), "status": "PENDING"}



def live_entry(db, contest_id, problem_id):
    """The contest's entry for a problem, if the contest is running now (server clock)."""
    contest = db.get(Contest, contest_id)
    if not contest or not (contest.start_time <= utcnow() < contest.end_time):
        raise HTTPException(409, "Contest is not active.")
    entry = db.get(ContestProblem, (contest.id, problem_id))
    if not entry:
        raise HTTPException(409, "Problem is outside this contest.")
    return entry


@router.get("/submissions/{submission_id}")
def get_submission_status(submission_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    sub = db.query(Submission).with_entities(Submission.id, Submission.user_id, Submission.problem_id,
        Submission.status, Submission.verdict, Submission.results, Submission.revision_id).filter(Submission.id == submission_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    if sub.user_id != current_user.id and current_user.role.value != "ADMIN":
        raise HTTPException(status_code=403, detail="Not authorized to view this submission")
    
    results = sub.results or []
    if current_user.role.value != "ADMIN" and results:
        public_ids = {str(tid) for tid, in db.query(TestCase.id).filter_by(
            problem_id=sub.problem_id, is_hidden=False)}
        if sub.revision_id:
            original = db.query(ProblemRevision.public_ids).filter_by(id=sub.revision_id).scalar()
            public_ids.intersection_update(original or [])
        results = visible_results(results, public_ids)
    return {
        "id": sub.id,
        "status": sub.status,
        "verdict": sub.verdict,
        "results": results
    }

def visible_results(results, public_ids):
    # Older submissions have no visibility marker. Treat missing/deleted IDs as private.
    safe = []
    for row in results:
        if row.get("id") in public_ids:
            safe.append(row)
        elif "id" not in row and row.get("status") == "Compilation Error":
            safe.append({"status": row["status"], "error": row.get("error")})
        else:
            metrics = {k: row[k] for k in ("runtime_ms", "memory_kb") if k in row}
            safe.append({"status": row["status"], "hidden": True, **metrics})
    return safe



def _coach(problem_id, request, db, user, ask, key, verdict=False):
    require_open(db, problem_id, user)
    problem = db.query(Problem).filter(Problem.id == problem_id).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
    extra = {}
    if verdict:
        latest = db.query(Submission.verdict).filter(
            Submission.user_id == user.id, Submission.problem_id == problem_id,
            Submission.status == "COMPLETED", Submission.contest_id.is_(None)).order_by(
            Submission.created_at.desc()).first()
        extra["verdict"] = latest[0] if latest else None
    try:
        return {key: ask(problem, request.code, request.language, **extra)}
    except CoachUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/{problem_id}/review")
def review_code(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    return _coach(problem_id, request, db, user, get_code_review, "review", verdict=True)


@router.post("/{problem_id}/complexity")
def analyze_complexity(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    return _coach(problem_id, request, db, user, get_complexity_analysis, "analysis")


@router.post("/{problem_id}/mentor")
def ask_mentor(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    ask = lambda problem, code, language, **extra: get_mentor_hint(problem, code, language, request.hint_level, **extra)
    return _coach(problem_id, request, db, user, ask, "hint", verdict=True)


@router.post("/{problem_id}/explain")
def explain_code(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    return _coach(problem_id, request, db, user, get_code_explanation, "message")


@router.post("/{problem_id}/debug")
def debug_code(problem_id: uuid.UUID, request: SubmitCodeRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    return _coach(problem_id, request, db, user, get_code_debug, "message", verdict=True)


class RunRequest(SubmitCodeRequest):
    custom_input: str | None = Field(None, max_length=50000)


@router.post("/{problem_id}/run", status_code=202)
def run_code(problem_id: uuid.UUID, request: RunRequest, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    from app.worker import execute_preview
    problem = db.get(Problem, problem_id)
    if not problem or problem.archived:
        raise HTTPException(404, "Problem unavailable.")
    revision = None
    if request.contest_id:
        entry = live_entry(db, request.contest_id, problem_id)
        revision = db.get(ProblemRevision, entry.revision_id) if entry.revision_id else None
    else:
        require_open(db, problem_id, user)
    if revision:
        schema = revision.payload["signature_schema"]
        has_examples = any(not c["is_hidden"] for c in revision.payload["cases"])
    else:
        schema = problem.signature_schema
        has_examples = db.query(TestCase.id).filter_by(problem_id=problem_id, is_hidden=False).first()
    if request.custom_input is None and not has_examples:
        raise HTTPException(409, "No examples available. Try custom input.")
    if request.custom_input is not None and schema:
        from app.services.contract import arguments
        try:
            arguments(schema, request.custom_input)
        except (ValueError, RecursionError) as exc:
            raise HTTPException(422, "Input does not match the function signature.") from exc
    # Namespace the result key by authenticated owner. Preview jobs never affect scores.
    nonce = uuid.uuid4()
    try:
        execute_preview.apply_async(args=[str(problem_id), request.language, request.code, request.custom_input, str(user.id)],
                                    kwargs={"revision": str(revision.id)} if revision else {},
                                    task_id=str(uuid.uuid5(user.id, str(nonce))), expires=180)
    except Exception as exc:
        raise HTTPException(503, "Preview queue unavailable.") from exc
    return {"run_id": nonce}


@router.get("/runs/{nonce}")
def preview_status(nonce: uuid.UUID, user: User = Depends(get_current_user)):
    from app.worker import execute_preview
    job = execute_preview.AsyncResult(str(uuid.uuid5(user.id, str(nonce))))
    if not job.ready():
        return {"status": "PENDING"}
    if not job.successful():
        raise HTTPException(503, "Preview failed. Please try again.")
    return job.result


@router.get("/{problem_id}/history")
def history(problem_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Submission.id, Submission.language, Submission.verdict, Submission.status,
                    Submission.created_at, ProblemRevision.number.label("version")).outerjoin(
                        ProblemRevision, Submission.revision_id == ProblemRevision.id).filter(
                        Submission.user_id == user.id, Submission.problem_id == problem_id).order_by(
                        Submission.created_at.desc()).limit(30)
    return [dict(row._mapping) for row in rows]


@router.get("/submissions/{submission_id}/source")
def source(submission_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(Submission).filter_by(id=submission_id, user_id=user.id).first()
    if not row:
        raise HTTPException(404, "Submission unavailable.")
    return {"code": row.code, "language": row.language}




def _peak_ms(results):
    """A submission's runtime: its slowest test case, or None when no case reported one."""
    times = [r.get("runtime_ms") for r in (results or []) if isinstance(r, dict) and r.get("runtime_ms") is not None]
    return max(times) if times else None


@router.get("/{problem_id}/insights")
def problem_insights(problem_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Solve statistics for everyone; the editorial and a runtime comparison after solving.

    Counts use judged submissions only. Runtime compares the player's fastest accepted
    submission with other players' fastest, in the same language: other languages differ.
    """
    require_open(db, problem_id, user)
    problem = db.query(Problem).filter(Problem.id == problem_id, Problem.archived.is_(False)).first()
    if not problem:
        raise HTTPException(404, "Problem unavailable.")
    judged = db.query(Submission).filter(Submission.problem_id == problem_id, Submission.status == "COMPLETED")
    total = judged.count()
    accepted = judged.filter(Submission.verdict == "Accepted")
    players = judged.with_entities(func.count(func.distinct(Submission.user_id))).scalar() or 0
    solvers = accepted.with_entities(func.count(func.distinct(Submission.user_id))).scalar() or 0
    languages = [{"language": lang, "solutions": n} for lang, n in accepted.with_entities(
        Submission.language, func.count()).group_by(Submission.language).order_by(func.count().desc(), Submission.language)]
    solved = accepted.filter(Submission.user_id == user.id).first() is not None
    result = {"players": players, "solvers": solvers, "submissions": total,
              "acceptance": round(accepted.count() / total, 3) if total else None, "languages": languages,
              "solved": solved, "editorial": None, "runtime": None}
    if not (solved or user.role == UserRole.ADMIN):
        return result
    result["editorial"] = problem.editorial
    mine = [(_peak_ms(r), lang) for r, lang in accepted.filter(Submission.user_id == user.id).with_entities(
        Submission.results, Submission.language)]
    mine = [m for m in mine if m[0] is not None]
    if mine:
        best, language = min(mine)
        fastest = {}
        for uid, results in accepted.filter(Submission.language == language).with_entities(
                Submission.user_id, Submission.results).order_by(Submission.created_at.desc()).limit(2000):
            peak = _peak_ms(results)
            if peak is not None and (uid not in fastest or peak < fastest[uid]):
                fastest[uid] = peak
        others = sorted(fastest.values())
        result["runtime"] = {"language": language, "yours_ms": best, "players": len(others),
                             "median_ms": others[len(others) // 2],
                             "faster_than": round(sum(t > best for t in others) / len(others), 3)}
    return result
