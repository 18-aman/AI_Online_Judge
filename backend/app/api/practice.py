from datetime import date, datetime, time, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_admin_user, get_current_user
from app.core.database import get_db
from app.models import Contest, ContestProblem, DailyChallenge, Submission, User, Problem, ProblemRevision, TestCase
from app.models.comment import Comment
from app.models.user import UserRole
from app.services.catalog import embargoed_ids, listed, require_open
from app.services.revisions import capture

router = APIRouter(dependencies=[Depends(get_current_user)])


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Message(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.get("/problems/{problem_id}/comments")
def comments(problem_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_open(db, problem_id, user)
    rows = db.query(Comment.id, Comment.body, User.username).join(User).filter(
        Comment.problem_id == problem_id).order_by(Comment.created_at.desc()).limit(50)
    return [dict(row._mapping) for row in rows]


@router.post("/problems/{problem_id}/comments", status_code=201)
def post_comment(problem_id: UUID, message: Message, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    require_open(db, problem_id, user)
    if not message.body.strip() or not db.get(Problem, problem_id):
        raise HTTPException(400, "Provide a comment for an existing problem.")
    row = Comment(problem_id=problem_id, user_id=user.id, body=message.body.strip())
    db.add(row)
    db.commit()
    return {"id": row.id}


class Schedule(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    start: AwareDatetime
    end: AwareDatetime
    problems: list[UUID] = Field(min_length=1, max_length=20)
    mode: Literal["practice", "rated"] = "practice"


@router.post("/contests", dependencies=[Depends(get_current_admin_user)], status_code=201)
def schedule(data: Schedule, db: Session = Depends(get_db)):
    start, end = [d.astimezone(timezone.utc).replace(tzinfo=None) for d in (data.start, data.end)]
    now = utcnow()
    if start >= end or end <= now or not data.title.strip():
        raise HTTPException(422, "Choose a title and a valid time window ending in the future.")
    if data.mode == "rated" and start <= now:
        raise HTTPException(422, "Rated contests must be scheduled before they start.")
    count = db.query(Problem).filter(Problem.id.in_(data.problems), Problem.archived.is_(False), Problem.test_cases.any()).count()
    if count != len(data.problems):
        raise HTTPException(422, "Choose distinct problems with tests.")
    if data.mode == "rated":
        if db.query(embargoed_ids().where(ContestProblem.problem_id.in_(data.problems)).exists()).scalar():
            raise HTTPException(422, "A problem is already reserved for another unfinished rated contest.")
        practiced = db.query(Submission.id).join(User, User.id == Submission.user_id).filter(
            Submission.problem_id.in_(data.problems), User.role != UserRole.ADMIN).first()
        if practiced:
            raise HTTPException(422, "Rated contests need unseen problems. A selected problem already has player submissions.")
    # Freeze grading data for every problem before saving, so the event is created whole or not at all.
    pins = {p: capture(db, p) for p in data.problems}
    row = Contest(title=data.title.strip(), start_time=start, end_time=end, mode=data.mode,
                  problems=[ContestProblem(problem_id=p, points=100, revision_id=pins[p]) for p in data.problems])
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/contests/{contest_id}/problems/{problem_id}")
def contest_problem(contest_id: UUID, problem_id: UUID, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """The statement and examples exactly as pinned for this contest."""
    contest = db.get(Contest, contest_id)
    entry = db.get(ContestProblem, (contest_id, problem_id)) if contest else None
    if not entry or (utcnow() < contest.start_time and user.role != UserRole.ADMIN):
        raise HTTPException(404, "Contest problem unavailable.")
    if entry.revision_id:
        data = db.get(ProblemRevision, entry.revision_id).payload
        examples = [c for c in data["cases"] if not c["is_hidden"]]
        title, description, difficulty = data["title"], data["description"], data["difficulty"]
        limits = (data["time_limit"], data["memory_limit"], data["signature_schema"])
    else:
        # Contests scheduled before pinning show the live problem, as they always did.
        problem = db.get(Problem, problem_id)
        examples = [dict(id=str(c.id), input_data=c.input_data, expected_output=c.expected_output)
                    for c in db.query(TestCase).filter_by(problem_id=problem_id, is_hidden=False).order_by(TestCase.id)]
        title, description, difficulty = problem.title, problem.description, problem.difficulty
        limits = (problem.time_limit, problem.memory_limit, problem.signature_schema)
    return {"id": problem_id, "title": title, "description": description, "difficulty": difficulty,
            "time_limit": limits[0], "memory_limit": limits[1], "signature_schema": limits[2], "topics": [],
            "test_cases": [{"id": c["id"], "input_data": c["input_data"], "expected_output": c["expected_output"]}
                           for c in examples],
            "mode": contest.mode, "assistance": contest.mode != "rated"}


@router.get("/contests")
def contests(db: Session = Depends(get_db)):
    now = utcnow()
    rows = db.query(Contest).options(selectinload(Contest.problems).joinedload(ContestProblem.problem))
    return [{"id": c.id, "title": c.title, "start": c.start_time.isoformat()+"Z",
             "end": c.end_time.isoformat()+"Z", "mode": c.mode,
             "state": "Upcoming" if now < c.start_time else "Live" if now < c.end_time else "Finished",
             "problems": [{"id": p.problem_id, "title": p.problem.title, "points": p.points}
                          for p in c.problems] if now >= c.start_time else []}
            for c in rows.order_by(Contest.start_time.desc())]


def standings(contest, entries):
    """Rank (user_id, username, problem_id, verdict, submitted_at) rows, oldest first.

    Players are keyed by user ID so ratings follow the account, not the display name.
    """
    points = {p.problem_id: p.points for p in contest.problems}
    players = {}
    solved = set()
    wrong = {}
    for uid, name, problem, verdict, submitted in entries:
        key = (uid, problem)
        if problem not in points or key in solved:
            continue
        player = players.setdefault(uid, {"user_id": uid, "username": name, "score": 0, "penalty": 0})
        if verdict != "Accepted":
            wrong[key] = wrong.get(key, 0) + 1
            continue
        solved.add(key)
        player["score"] += points[problem]
        player["penalty"] += int((submitted-contest.start_time).total_seconds()//60) + 20*wrong.get(key, 0)
    board = sorted(players.values(), key=lambda p: (-p["score"], p["penalty"], p["username"]))
    for i, row in enumerate(board):
        tied = i and (row["score"], row["penalty"]) == (board[i-1]["score"], board[i-1]["penalty"])
        row["rank"] = board[i-1]["rank"] if tied else i+1
    return board


@router.get("/contests/{contest_id}/standings")
def leaderboard(contest_id: UUID, db: Session = Depends(get_db)):
    contest = db.get(Contest, contest_id)
    if not contest:
        raise HTTPException(404, "Contest unavailable.")
    entries = db.query(User.id, User.username, Submission.problem_id, Submission.verdict, Submission.created_at).join(
        Submission, Submission.user_id == User.id).filter(
        Submission.contest_id == contest_id, Submission.status == "COMPLETED",
        Submission.created_at >= contest.start_time, Submission.created_at < contest.end_time
    ).order_by(Submission.created_at, Submission.id)
    return [{k: v for k, v in row.items() if k != "user_id"} for row in standings(contest, entries)]


def daily_problem(db, today):
    """Return today's persisted challenge, assigning one on first request of the UTC day."""
    row = db.get(DailyChallenge, today)
    if row:
        problem = db.query(Problem).filter(Problem.id == row.problem_id, *listed()).first()
        if problem:
            return problem
    available = db.query(Problem).filter(*listed()).order_by(Problem.id)
    count = available.count()
    if not count:
        return None
    problem = available.offset(today.toordinal() % count).first()
    try:
        if row:
            row.problem_id = problem.id
        else:
            db.add(DailyChallenge(day=today, problem_id=problem.id))
        db.commit()
    except IntegrityError:
        # Another request assigned today's challenge first; use theirs.
        db.rollback()
        return db.get(Problem, db.get(DailyChallenge, today).problem_id)
    return problem


@router.get("/practice")
def practice(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = utcnow().date()
    daily = daily_problem(db, today)
    accepted = Submission.verdict == "Accepted"
    days = {d if isinstance(d, date) else date.fromisoformat(d) for d, in db.query(
        func.date(Submission.created_at)).filter(Submission.user_id == user.id, accepted).distinct()}
    done = bool(daily) and db.query(Submission.id).filter(
        Submission.user_id == user.id, Submission.problem_id == daily.id, accepted,
        Submission.created_at >= datetime.combine(today, time.min)).first() is not None
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return {"streak": streak, "daily": {"id":daily.id, "title":daily.title, "done":done, "difficulty":daily.difficulty,
            "topics":[{"id":t.id,"name":t.name} for t in daily.topics]} if daily else None}

def rate_field(board, ratings):
    # Pairwise Elo, normalized so a single event can change a rating by at most 32.
    if len(board) < 2:
        return
    updates = {}
    for player in board:
        key = player["user_id"]
        rating = ratings.get(key, 1200)
        delta = 0.0
        for opponent in board:
            if opponent is player:
                continue
            other = ratings.get(opponent["user_id"], 1200)
            expected = 1 / (1 + 10 ** ((other - rating) / 400))
            actual = 0.5 if player["rank"] == opponent["rank"] else float(player["rank"] < opponent["rank"])
            delta += actual - expected
        updates[key] = rating + round(32 * delta / (len(board) - 1))
    ratings.update(updates)


@router.get("/ratings")
def ratings_table(db: Session = Depends(get_db)):
    from collections import defaultdict
    now = utcnow()
    rated = (Contest.mode == "rated", Contest.end_time <= now)
    events = db.query(Contest).options(selectinload(Contest.problems)).filter(
        *rated).order_by(Contest.end_time, Contest.id)
    entries = db.query(Submission.contest_id, User.id, User.username, Submission.problem_id,
                       Submission.verdict, Submission.created_at).select_from(Submission).join(
        User, User.id == Submission.user_id).join(Contest, Contest.id == Submission.contest_id).filter(
        *rated, Submission.created_at >= Contest.start_time,
        Submission.created_at < Contest.end_time, Submission.status == "COMPLETED"
    ).order_by(Submission.created_at, Submission.id)
    groups = defaultdict(list)
    names = {}
    for event_id, uid, name, *entry in entries:
        groups[event_id].append((uid, name, *entry))
        names[uid] = name
    ratings = {}
    for event in events:
        rate_field(standings(event, groups[event.id]), ratings)
    return [{"username": names[uid], "rating": score} for uid, score in
            sorted(ratings.items(), key=lambda item: (-item[1], names[item[0]]))[:100]]
