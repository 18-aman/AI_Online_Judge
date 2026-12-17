from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import load_only, selectinload

from app.models import Contest, ContestProblem, Problem, ProblemTopic, Submission, Topic
from app.models.problem import Difficulty
from app.models.user import UserRole


def embargoed_ids():
    """Problems reserved for a rated contest that has not finished yet.

    They stay out of the public catalog, recommendations, the daily challenge and every
    problem-scoped endpoint (statement, runs, AI coach, comments) until the contest ends.
    Contestants reach them only through the contest-scoped endpoint while it is live.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return select(ContestProblem.problem_id).join(Contest, Contest.id == ContestProblem.contest_id).where(
        Contest.mode == "rated", Contest.end_time > now)


def listed():
    """Filter clauses for problems any signed-in user may browse and practice."""
    return (Problem.archived.is_(False), Problem.published.is_(True), Problem.test_cases.any(),
            Problem.id.not_in(embargoed_ids()))


def require_open(db, problem_id, user):
    """404 for non-admins when a problem is a draft or reserved for an unfinished rated contest."""
    if user.role == UserRole.ADMIN:
        return
    if db.query(Problem.id).filter(Problem.id == problem_id, Problem.published.is_(False)).first() or             db.query(embargoed_ids().where(ContestProblem.problem_id == problem_id).exists()).scalar():
        raise HTTPException(404, "Problem unavailable.")


class Filters(BaseModel):
    search: str = Field("", max_length=200)
    topic: str = Field("", max_length=50)
    difficulty: Difficulty | None = None
    status: Literal["TODO", "ATTEMPTED", "SOLVED"] | None = None
    saved: list[UUID] | None = Field(None, max_length=10000)
    skip: int = Field(0, ge=0)
    limit: int = Field(20, ge=1, le=200)
    random: bool = False


def catalog_query(db, user_id):
    # A single row per attempted problem. Failed infrastructure jobs do not count.
    attempts = db.query(Submission.problem_id, func.max(case(
        (Submission.verdict == "Accepted", 1), else_=0)).label("solved")
    ).filter(Submission.user_id == user_id, Submission.status == "COMPLETED").group_by(
        Submission.problem_id).subquery()
    state = case((attempts.c.solved == 1, "SOLVED"),
                 (attempts.c.solved == 0, "ATTEMPTED"), else_="TODO").label("user_status")
    query = db.query(Problem, state).outerjoin(attempts, attempts.c.problem_id == Problem.id).filter(*listed())
    return query, state


def page_rows(query, skip, limit, compact=True):
    query = query.options(selectinload(Problem.topics))
    if compact:
        query = query.options(load_only(Problem.id, Problem.title, Problem.difficulty))
    return query.order_by(Problem.created_at, Problem.id).offset(skip).limit(limit).all()


def overview(db, user_id):
    query, state = catalog_query(db, user_id)
    stats = query.with_entities(Problem.difficulty, func.count(), func.sum(
        case((state == "SOLVED", 1), else_=0))).group_by(Problem.difficulty)
    counts = {level.value: {"total": total, "solved": solved} for level,total,solved in stats}
    topics = db.query(Topic.name).join(ProblemTopic, Topic.id == ProblemTopic.topic_id).join(
        Problem, Problem.id == ProblemTopic.problem_id).filter(*listed()).distinct().order_by(Topic.name)
    return {"counts": counts, "topics": [name for name, in topics]}


def search_page(db, user_id, filters):
    query, state = catalog_query(db, user_id)
    if filters.status:
        query = query.filter(state == filters.status)
    if filters.difficulty:
        query = query.filter(Problem.difficulty == filters.difficulty)
    if filters.topic:
        query = query.filter(Problem.topics.any(Topic.name == filters.topic))
    if filters.saved is not None:
        query = query.filter(Problem.id.in_(filters.saved))
    if term := filters.search.strip():
        query = query.filter(Problem.title.icontains(term, autoescape=True) |
                             Problem.topics.any(Topic.name.icontains(term, autoescape=True)))
    if filters.random:
        return {"id": query.with_entities(Problem.id).order_by(func.random()).limit(1).scalar()}
    total = query.with_entities(func.count(Problem.id)).scalar()
    rows = page_rows(query, filters.skip, filters.limit)
    return {"total": total, "items": [
        {"id": p.id, "title": p.title, "difficulty": p.difficulty, "user_status": status,
         "topics": [{"id": t.id, "name": t.name} for t in p.topics]} for p,status in rows]}
