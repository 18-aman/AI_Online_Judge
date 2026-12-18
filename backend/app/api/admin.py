from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, field_validator
from app.services.contract import validate_signature, arguments
from app.models.submission import Submission, ProblemRevision, Rejudge
from app.services.revisions import capture
from datetime import datetime, timedelta, timezone
from typing import Literal
from typing import List
from app.languages import Language
import uuid

from app.core.database import get_db
from app.models.problem import Problem, TestCase
from app.services.judge import run_code_in_docker
from app.api.deps import get_current_admin_user

router = APIRouter(dependencies=[Depends(get_current_admin_user)])

class GenerateTestCasesRequest(BaseModel):
    reference_code: str = Field(min_length=1, max_length=100000)
    language: Language
    sample_count: int = Field(default=0, ge=0, le=200)
    inputs: List[str] = Field(min_length=1, max_length=200)

@router.post("/problems/{problem_id}/generate-testcases")
def generate_testcases(problem_id: uuid.UUID, request: GenerateTestCasesRequest, db: Session = Depends(get_db)):
    # Verify problem exists
    problem = db.query(Problem).filter(Problem.id == problem_id).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
        
    if request.sample_count > len(request.inputs) or len(set(request.inputs)) != len(request.inputs):
        raise HTTPException(422, "Provide unique inputs and a sample count within the batch size.")
    mock_test_cases = []
    for idx, inp in enumerate(request.inputs):
        if problem.signature_schema:
            try:
                arguments(problem.signature_schema, inp)
            except (ValueError, RecursionError) as exc:
                raise HTTPException(422, f"Invalid input for case {idx+1}") from exc
        tc = TestCase(
            id=uuid.uuid4(),
            problem_id=problem.id,
            input_data=inp,
            expected_output=None,
            is_hidden=(idx >= request.sample_count)
        )
        mock_test_cases.append(tc)
        
    if not mock_test_cases:
        raise HTTPException(status_code=400, detail="No valid inputs provided")
        
    memory, schema = problem.memory_limit, problem.signature_schema
    db.rollback()
    result = run_code_in_docker(request.language, request.reference_code, mock_test_cases, time_limit=5.0, memory_limit=memory, signature_schema=schema)
    
    if len(result["results"]) != len(mock_test_cases) or any(
        r["status"] != "Executed" for r in result["results"]
    ):
        raise HTTPException(status_code=400, detail=f"Reference solution failed ({result['status']})")
        
    # Serialize concurrent retries without holding a lock during reference execution.
    if not db.query(Problem.id).filter_by(id=problem_id).with_for_update().first():
        raise HTTPException(404, "Problem not found")
    existing = {tc.input_data: tc for tc in db.query(TestCase).filter_by(problem_id=problem_id)}
    saved_cases = []
    for case, row in zip(mock_test_cases, result["results"]):
        case.expected_output = row["output"].strip()
        previous = existing.get(case.input_data)
        if previous:
            if (previous.expected_output, previous.is_hidden) != (case.expected_output, case.is_hidden):
                db.rollback()
                raise HTTPException(409, "Existing input has different output or visibility.")
            continue
        db.add(case)
        saved_cases.append({"input": case.input_data, "generated_output": case.expected_output})
    capture(db, problem_id)
    db.commit()
    
    return {
        "message": f"Successfully generated {len(saved_cases)} test cases.",
        "cases": saved_cases
    }

@router.get("/problems/")
def admin_problems(db: Session = Depends(get_db)):
    return [{"id": p.id, "title": p.title, "difficulty": p.difficulty,
             "signature_schema": p.signature_schema, "has_custom_checker": p.has_custom_checker,
             "checker_code": p.checker_code, "published": p.published} for p in db.query(Problem).filter_by(archived=False).order_by(Problem.title)]


class UpdateCheckerRequest(BaseModel):
    has_custom_checker: bool
    checker_code: str

@router.put("/problems/{problem_id}/checker")
def update_checker(problem_id: uuid.UUID, request: UpdateCheckerRequest, db: Session = Depends(get_db)):
    problem = db.query(Problem).filter(Problem.id == problem_id).first()
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
        
    problem.has_custom_checker = request.has_custom_checker
    problem.checker_code = request.checker_code
    capture(db, problem_id, required=False)
    db.commit()
    return {"message": "Custom checker updated successfully."}



from app.models.problem import Topic, ProblemTopic

class CreateProblemRequest(BaseModel):
    title: str
    description: str
    difficulty: str
    topics: str
    time_limit: float = Field(default=1.0, gt=0, le=60)
    memory_limit: int = Field(default=256, ge=6, le=2048)
    signature_schema: dict | None = None
    published: bool = True

    @field_validator("signature_schema")
    @classmethod
    def valid_signature(cls, value):
        return validate_signature(value)

@router.post("/problems/")
def create_problem(request: CreateProblemRequest, db: Session = Depends(get_db)):
    prob = Problem(
        title=request.title,
        description=request.description,
        difficulty=request.difficulty,
        time_limit=request.time_limit,
        memory_limit=request.memory_limit,
        signature_schema=request.signature_schema,
        published=request.published,
    )
    db.add(prob)
    db.flush()
    
    topic_names = [t.strip() for t in request.topics.split(",") if t.strip()]
    for tname in topic_names:
        topic = db.query(Topic).filter(Topic.name == tname).first()
        if not topic:
            topic = Topic(id=uuid.uuid4(), name=tname)
            db.add(topic)
            db.flush()
        db.add(ProblemTopic(problem_id=prob.id, topic_id=topic.id))
        
    db.commit()
    return {"id": str(prob.id), "message": "Problem created successfully"}


from app.models import User

class RoleUpdateRequest(BaseModel):
    role: str

class ProblemUpdateRequest(BaseModel):
    title: str
    description: str
    difficulty: str
    time_limit: float = Field(gt=0, le=60)
    memory_limit: int = Field(ge=6, le=2048)
    topics: str

@router.put("/problems/{problem_id}")
def update_problem(problem_id: uuid.UUID, request: ProblemUpdateRequest, db: Session = Depends(get_db)):
    prob = db.query(Problem).filter(Problem.id == problem_id).first()
    if not prob:
        raise HTTPException(status_code=404, detail="Problem not found")
    prob.title = request.title
    prob.description = request.description
    prob.difficulty = request.difficulty
    prob.time_limit = request.time_limit
    prob.memory_limit = request.memory_limit
    
    # Update topics
    db.query(ProblemTopic).filter(ProblemTopic.problem_id == problem_id).delete()
    topic_names = [t.strip() for t in request.topics.split(",") if t.strip()]
    for tname in topic_names:
        topic = db.query(Topic).filter(Topic.name == tname).first()
        if not topic:
            topic = Topic(id=uuid.uuid4(), name=tname)
            db.add(topic)
            db.flush()
        db.add(ProblemTopic(problem_id=prob.id, topic_id=topic.id))
        
    capture(db, problem_id, required=False)
    db.commit()
    return {"message": "Problem updated successfully"}

class VisibilityRequest(BaseModel):
    published: bool


@router.put("/problems/{problem_id}/visibility")
def set_visibility(problem_id: uuid.UUID, request: VisibilityRequest, db: Session = Depends(get_db)):
    """Publish a draft, or return a problem to draft. Not grading data, so no new revision."""
    if not db.query(Problem).filter_by(id=problem_id).update({"published": request.published}):
        raise HTTPException(404, "Problem not found")
    db.commit()
    return {"id": problem_id, "published": request.published}


class EditorialRequest(BaseModel):
    editorial: str = Field("", max_length=20000)


@router.get("/problems/{problem_id}/editorial")
def get_editorial(problem_id: uuid.UUID, db: Session = Depends(get_db)):
    problem = db.get(Problem, problem_id)
    if not problem:
        raise HTTPException(404, "Problem not found")
    return {"id": problem_id, "editorial": problem.editorial or ""}


@router.put("/problems/{problem_id}/editorial")
def set_editorial(problem_id: uuid.UUID, request: EditorialRequest, db: Session = Depends(get_db)):
    """Explanations are not grading data, so editing one creates no revision."""
    problem = db.get(Problem, problem_id)
    if not problem:
        raise HTTPException(404, "Problem not found")
    text = request.editorial.strip() or None
    problem.editorial = text
    db.commit()
    return {"id": problem_id, "editorial": text or ""}


@router.delete("/problems/{problem_id}")
def delete_problem(problem_id: uuid.UUID, db: Session = Depends(get_db)):
    prob = db.query(Problem).filter(Problem.id == problem_id).first()
    if not prob:
        raise HTTPException(status_code=404, detail="Problem not found")
    from app.models import Contest, ContestProblem
    if db.query(ContestProblem).join(Contest).filter(ContestProblem.problem_id == problem_id,
            Contest.end_time > datetime.now(timezone.utc).replace(tzinfo=None)).first():
        raise HTTPException(409, "This problem is in an active or upcoming contest.")
    capture(db, problem_id, required=False)
    prob.archived = True
    db.commit()
    return {"message": "Problem archived. Submission history is preserved."}

@router.post("/problems/{problem_id}/restore")
def restore_problem(problem_id: uuid.UUID, db: Session = Depends(get_db)):
    problem = db.get(Problem, problem_id)
    if not problem:
        raise HTTPException(404, "Problem not found")
    problem.archived = False
    db.commit()
    return {"message": "Problem restored"}


@router.get("/users")
def list_users(db: Session = Depends(get_db)):
    users = db.query(User).all()
    return [{"id": str(u.id), "username": u.username, "role": u.role, "created_at": u.created_at} for u in users]

@router.put("/users/{user_id}/role")
def update_user_role(user_id: uuid.UUID, request: RoleUpdateRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.role = request.role
    db.commit()
    return {"message": f"User role updated to {request.role}"}

@router.get("/performance")
def performance(db: Session = Depends(get_db)):
    from app.services.monitor import snapshot
    return snapshot(db)


@router.get("/analytics")
def get_analytics(db: Session = Depends(get_db)):
    total_users = db.query(User).count()
    total_problems = db.query(Problem).count()
    total_submissions = db.query(Submission).count()
    from sqlalchemy import func
    statuses = dict(db.query(Submission.status, func.count(Submission.id)).group_by(Submission.status).all())
    oldest = db.query(func.min(Submission.created_at)).filter(Submission.status.in_(["RUNNING","PENDING"])).scalar()
    return {
        "submission_states": statuses,
        "oldest_unfinished_utc": oldest,
        "total_users": total_users,
        "total_problems": total_problems,
        "total_submissions": total_submissions
    }

@router.get("/submissions")
def get_all_submissions(skip: int = 0, db: Session = Depends(get_db)):
    rows = db.query(Submission.id, User.username, Problem.title.label("problem"),
        Submission.language, Submission.status, Submission.verdict, Submission.created_at,
        Submission.runner, ProblemRevision.number.label("version")).join(
        User, User.id == Submission.user_id).join(Problem, Problem.id == Submission.problem_id).outerjoin(
        ProblemRevision, ProblemRevision.id == Submission.revision_id).order_by(
        Submission.created_at.desc(), Submission.id).offset(max(0, skip)).limit(50)
    return [dict(row._mapping) for row in rows]


class RejudgeRequest(BaseModel):
    mode: Literal["original", "current"]


@router.post("/submissions/{sid}/rejudge", status_code=202)
def rejudge(sid: uuid.UUID, request: RejudgeRequest, db: Session = Depends(get_db),
            admin: User = Depends(get_current_admin_user)):
    from app.worker import execute_submission
    sub = db.query(Submission).filter_by(id=sid).with_for_update().first()
    if not sub:
        raise HTTPException(404, "Submission unavailable.")
    if sub.status not in ("COMPLETED", "FAILED"):
        raise HTTPException(409, "Wait until grading finishes.")
    if db.query(Rejudge.id).filter(Rejudge.submission_id == sid,
                                   Rejudge.status.in_(["PENDING", "RUNNING"])).first():
        raise HTTPException(409, "A rejudge is already running.")
    original = request.mode == "original"
    if original and (not sub.revision_id or not sub.runner):
        raise HTTPException(409, "No original grading environment was recorded. Choose current instead.")
    rid = uuid.uuid4()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    revision_id = sub.revision_id if original else capture(db, sub.problem_id)
    db.add(Rejudge(id=rid, submission_id=sid, requested_by=admin.id, mode=request.mode,
        revision_id=revision_id,
        runner=sub.runner if original else None, next_dispatch_at=now + timedelta(minutes=2)))
    db.commit()
    try:
        execute_submission.delay(str(rid), True)
    except Exception:
        db.query(Rejudge).filter_by(id=rid, status="PENDING").update({"next_dispatch_at": now})
        db.commit()
    return {"id": rid, "status": "PENDING"}


@router.get("/submissions/{sid}/rejudges")
def comparisons(sid: uuid.UUID, db: Session = Depends(get_db)):
    rows = db.query(Rejudge.id, Rejudge.status, Rejudge.verdict, Rejudge.created_at,
        Rejudge.mode, Rejudge.runner, ProblemRevision.number.label("version"),
        User.username.label("requested_by")).join(ProblemRevision, ProblemRevision.id == Rejudge.revision_id
        ).outerjoin(User, User.id == Rejudge.requested_by).filter(Rejudge.submission_id == sid
        ).order_by(Rejudge.created_at.desc()).limit(30)
    return [dict(row._mapping) for row in rows]
