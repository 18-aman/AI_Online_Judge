from datetime import datetime, timezone, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_admin_user, get_current_user
from app.core.database import get_db
from app.models import Contest, ContestProblem, Submission, User, Problem
from app.models.comment import Comment

router = APIRouter(dependencies=[Depends(get_current_user)])


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Message(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.get("/problems/{problem_id}/comments")
def comments(problem_id: UUID, db: Session = Depends(get_db)):
    rows = db.query(Comment.id, Comment.body, User.username).join(User).filter(
        Comment.problem_id == problem_id).order_by(Comment.created_at.desc()).limit(50)
    return [dict(row._mapping) for row in rows]


@router.post("/problems/{problem_id}/comments", status_code=201)
def post_comment(problem_id: UUID, message: Message, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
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


@router.post("/contests", dependencies=[Depends(get_current_admin_user)], status_code=201)
def schedule(data: Schedule, db: Session = Depends(get_db)):
    start, end = [d.astimezone(timezone.utc).replace(tzinfo=None) for d in (data.start, data.end)]
    if start >= end or end <= utcnow() or not data.title.strip():
        raise HTTPException(422, "Choose a title and a valid time window ending in the future.")
    count = db.query(Problem).filter(Problem.id.in_(data.problems), Problem.archived.is_(False), Problem.test_cases.any()).count()
    if count != len(data.problems):
        raise HTTPException(422, "Choose distinct problems with tests.")
    row = Contest(title=data.title.strip(), start_time=start, end_time=end,
                  problems=[ContestProblem(problem_id=p, points=100) for p in data.problems])
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/contests")
def contests(db: Session = Depends(get_db)):
    now = utcnow()
    rows = db.query(Contest).options(selectinload(Contest.problems).joinedload(ContestProblem.problem))
    return [{"id": c.id, "title": c.title, "start": c.start_time.isoformat()+"Z",
             "end": c.end_time.isoformat()+"Z",
             "state": "Upcoming" if now < c.start_time else "Live" if now < c.end_time else "Finished",
             "problems": [{"id": p.problem_id, "title": p.problem.title, "points": p.points}
                          for p in c.problems] if now >= c.start_time else []}
            for c in rows.order_by(Contest.start_time.desc())]


def standings(contest, entries):
    points = {p.problem_id: p.points for p in contest.problems}
    players = {}
    solved = set()
    wrong = {}
    for name, problem, verdict, submitted in entries:
        key = (name, problem)
        if problem not in points or key in solved:
            continue
        player = players.setdefault(name, {"username": name, "score": 0, "penalty": 0})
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
    entries = db.query(User.username, Submission.problem_id, Submission.verdict, Submission.created_at).join(
        Submission, Submission.user_id == User.id).filter(
        Submission.contest_id == contest_id, Submission.status == "COMPLETED",
        Submission.created_at >= contest.start_time, Submission.created_at < contest.end_time
    ).order_by(Submission.created_at, Submission.id)
    return standings(contest, entries)


@router.get("/practice")
def practice(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = utcnow().date()
    available = db.query(Problem).filter(Problem.archived.is_(False), Problem.test_cases.any()).order_by(Problem.id)
    count = available.count()
    daily = available.offset(today.toordinal() % count).first() if count else None
    accepted = db.query(Submission.created_at, Submission.problem_id).filter_by(user_id=user.id, verdict="Accepted")
    days = set()
    done = False
    for created, pid in accepted:
        days.add(created.date())
        if daily and pid == daily.id and created.date() == today:
            done = True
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
        name = player["username"]
        rating = ratings.get(name, 1200)
        delta = 0.0
        for opponent in board:
            if opponent is player:
                continue
            other = ratings.get(opponent["username"], 1200)
            expected = 1 / (1 + 10 ** ((other - rating) / 400))
            actual = 0.5 if player["rank"] == opponent["rank"] else float(player["rank"] < opponent["rank"])
            delta += actual - expected
        updates[name] = rating + round(32 * delta / (len(board) - 1))
    ratings.update(updates)


@router.get("/ratings")
def ratings_table(db: Session = Depends(get_db)):
    from collections import defaultdict
    now = utcnow()
    events = db.query(Contest).options(selectinload(Contest.problems)).filter(
        Contest.end_time <= now).order_by(Contest.end_time, Contest.id)
    entries = db.query(Submission.contest_id, User.username, Submission.problem_id,
                       Submission.verdict, Submission.created_at).select_from(Submission).join(
        User, User.id == Submission.user_id).join(Contest, Contest.id == Submission.contest_id).filter(
        Contest.end_time <= now, Submission.created_at >= Contest.start_time,
        Submission.created_at < Contest.end_time, Submission.status == "COMPLETED"
    ).order_by(Submission.created_at, Submission.id)
    groups = defaultdict(list)
    for event_id, *entry in entries:
        groups[event_id].append(entry)
    ratings = {}
    for event in events:
        rate_field(standings(event, groups[event.id]), ratings)
    return [{"username": name, "rating": score} for name, score in
            sorted(ratings.items(), key=lambda item: (-item[1], item[0]))[:100]]
