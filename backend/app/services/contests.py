"""Contest standings, finalization and the rating ledger.

Lifecycle: upcoming -> live -> awaiting results -> final. A contest is finalized once it
has ended and every contest submission has a verdict. Finalization records a results
snapshot and, for rated contests, one rating change per player. It runs at most once per
contest: the contest row is locked and the snapshot tables are keyed by contest.
Ratings are applied in chronological order, so a rated contest waits for every earlier
rated contest to be finalized first. Corrections are explicit, audited admin actions.
"""
from datetime import datetime, timezone

from app.models import (Contest, ContestAudit, ContestResult, RatingChange, Rejudge,
                        Submission, User)

ALGORITHM = "elo-pairwise-v1"
INITIAL_RATING = 1200


class NotReady(Exception):
    """Finalization must wait; the message says why."""


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def standings(contest, entries):
    """Rank (user_id, username, problem_id, verdict, submitted_at) rows, oldest first.

    Each problem scores once. Ties use solve minutes plus 20 per earlier failed attempt.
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


def rate_field(board, ratings):
    """Pairwise Elo, normalized so a single event can change a rating by at most 32."""
    if len(board) < 2:
        return
    updates = {}
    for player in board:
        key = player["user_id"]
        rating = ratings.get(key, INITIAL_RATING)
        delta = 0.0
        for opponent in board:
            if opponent is player:
                continue
            other = ratings.get(opponent["user_id"], INITIAL_RATING)
            expected = 1 / (1 + 10 ** ((other - rating) / 400))
            actual = 0.5 if player["rank"] == opponent["rank"] else float(player["rank"] < opponent["rank"])
            delta += actual - expected
        updates[key] = rating + round(32 * delta / (len(board) - 1))
    ratings.update(updates)


def entries(db, contest, use_rejudges=False):
    """Judged contest submissions in submission order.

    With use_rejudges, each submission's verdict is replaced by its latest completed
    rejudge, which is how an audited correction applies fixed tests.
    """
    rows = db.query(Submission.id, User.id, User.username, Submission.problem_id, Submission.verdict,
                    Submission.created_at).join(User, User.id == Submission.user_id).filter(
        Submission.contest_id == contest.id, Submission.status == "COMPLETED",
        Submission.created_at >= contest.start_time, Submission.created_at < contest.end_time
    ).order_by(Submission.created_at, Submission.id).all()
    latest = {}
    if use_rejudges and rows:
        for sid, verdict in db.query(Rejudge.submission_id, Rejudge.verdict).filter(
                Rejudge.submission_id.in_([r[0] for r in rows]), Rejudge.status == "COMPLETED"
        ).order_by(Rejudge.created_at, Rejudge.id):
            latest[sid] = verdict
    return [(uid, name, pid, latest.get(sid, verdict), at) for sid, uid, name, pid, verdict, at in rows]


def outstanding(db, contest):
    """Counts of contest submissions without an official verdict, by status."""
    counts = {"PENDING": 0, "RUNNING": 0, "FAILED": 0}
    for status, in db.query(Submission.status).filter(
            Submission.contest_id == contest.id, Submission.status.in_(list(counts))):
        counts[status] += 1
    return counts


def state(contest, now=None):
    now = now or utcnow()
    if now < contest.start_time:
        return "Upcoming"
    if now < contest.end_time:
        return "Live"
    return "Final" if contest.finalized_at else "Awaiting results"


def _ordered(query):
    return query.order_by(Contest.end_time, Contest.id)


def ratings_before(db, contest):
    """Each player's rating going into a rated contest, from the ledger of earlier contests."""
    ratings = {}
    rows = _ordered(db.query(RatingChange.user_id, RatingChange.after, Contest.end_time, Contest.id).join(
        Contest, Contest.id == RatingChange.contest_id).filter(RatingChange.algorithm == ALGORITHM))
    for uid, after, end, cid in rows:
        if (end, str(cid)) < (contest.end_time, str(contest.id)):
            ratings[uid] = after
    return ratings


def _record_ratings(db, contest, board):
    db.query(RatingChange).filter_by(contest_id=contest.id, algorithm=ALGORITHM).delete()
    before = ratings_before(db, contest)
    after = dict(before)
    rate_field(board, after)
    changes = []
    for row in board:
        uid = row["user_id"]
        old, new = before.get(uid, INITIAL_RATING), after.get(uid, INITIAL_RATING)
        if len(board) >= 2:
            db.add(RatingChange(contest_id=contest.id, user_id=uid, algorithm=ALGORITHM, before=old, after=new))
            changes.append({"user_id": str(uid), "before": old, "after": new})
    db.flush()
    return changes


def _snapshot(db, contest):
    return [{"user_id": str(r.user_id), "rank": r.rank, "score": r.score, "penalty": r.penalty}
            for r in db.query(ContestResult).filter_by(contest_id=contest.id).order_by(ContestResult.rank)]


def _write_results(db, contest, board):
    db.query(ContestResult).filter_by(contest_id=contest.id).delete()
    for row in board:
        db.add(ContestResult(contest_id=contest.id, user_id=row["user_id"], rank=row["rank"],
                             score=row["score"], penalty=row["penalty"]))
    db.flush()


def finalize(db, contest_id, admin=None, force=False):
    """Record final results once. Returns the contest; raises NotReady when it must wait.

    force (admin only) finalizes despite infrastructure failures, excluding those
    submissions, and records that decision in the audit log. Pending work never forces.
    The caller commits.
    """
    contest = db.query(Contest).filter_by(id=contest_id).with_for_update().first()
    if not contest:
        raise NotReady("Contest unavailable.")
    if contest.finalized_at:
        return contest
    if utcnow() < contest.end_time:
        raise NotReady("The contest has not ended.")
    waiting = outstanding(db, contest)
    if waiting["PENDING"] or waiting["RUNNING"]:
        raise NotReady(f"{waiting['PENDING'] + waiting['RUNNING']} submissions are still being judged.")
    if waiting["FAILED"] and not force:
        raise NotReady(f"{waiting['FAILED']} submissions failed to grade. Retry them or finalize with force.")
    if contest.mode == "rated" and db.query(Contest.id).filter(
            Contest.mode == "rated", Contest.finalized_at.is_(None), Contest.id != contest.id,
            (Contest.end_time < contest.end_time) |
            ((Contest.end_time == contest.end_time) & (Contest.id < contest.id))).first():
        raise NotReady("An earlier rated contest must be finalized first.")
    board = standings(contest, entries(db, contest))
    _write_results(db, contest, board)
    ratings = _record_ratings(db, contest, board) if contest.mode == "rated" else []
    contest.finalized_at = utcnow()
    if force and waiting["FAILED"]:
        db.add(ContestAudit(contest_id=contest.id, admin_id=admin.id if admin else None, action="force-finalize",
                            reason=f"Finalized with {waiting['FAILED']} failed submissions excluded.",
                            changes={"results": _snapshot(db, contest), "ratings": ratings}))
    return contest


def correct(db, contest_id, admin, reason):
    """Recompute a finalized contest from its latest completed rejudges.

    For a rated contest, this contest's rating changes and those of every later finalized
    rated contest are replayed in order and replaced in the same transaction. The before
    and after results are kept in the audit log. The caller commits.
    """
    contest = db.query(Contest).filter_by(id=contest_id).with_for_update().first()
    if not contest or not contest.finalized_at:
        raise NotReady("Only finalized contests can be corrected.")
    before = _snapshot(db, contest)
    board = standings(contest, entries(db, contest, use_rejudges=True))
    _write_results(db, contest, board)
    replayed = []
    if contest.mode == "rated":
        later = _ordered(db.query(Contest).filter(Contest.mode == "rated", Contest.finalized_at.isnot(None))).all()
        later = [c for c in later if (c.end_time, str(c.id)) >= (contest.end_time, str(contest.id))]
        for event in later:
            stored = [{"user_id": r.user_id, "rank": r.rank} for r in
                      db.query(ContestResult).filter_by(contest_id=event.id).order_by(ContestResult.rank)]
            replayed.append({"contest_id": str(event.id), "ratings": _record_ratings(db, event, stored)})
    db.add(ContestAudit(contest_id=contest.id, admin_id=admin.id, action="correction", reason=reason,
                        changes={"before": before, "after": _snapshot(db, contest), "ratings": replayed}))
    return contest


def finalize_due(session_factory):
    """Dispatcher hook: finalize every ended contest that is ready, oldest first."""
    with session_factory() as db:
        due = [cid for cid, in _ordered(db.query(Contest.id).filter(
            Contest.finalized_at.is_(None), Contest.end_time <= utcnow()))]
    finalized = []
    for cid in due:
        with session_factory() as db:
            try:
                finalize(db, cid)
                db.commit()
                finalized.append(cid)
            except NotReady:
                db.rollback()
    return finalized
