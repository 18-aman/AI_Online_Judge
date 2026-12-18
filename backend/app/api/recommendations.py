"""Practice recommendations. Ranking lives in app.services.recommender.

Every response logs what was shown (at most once per player, problem and algorithm per
day) so evaluate_recommender.py can measure opens, attempts and solves per impression.
"""
import logging
import os
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import case, func
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.problem import Problem
from app.models.recommendation import RecommendationEvent
from app.models.submission import Submission
from app.models.user import User
from app.services import recommender
from app.services.catalog import listed
from app.core.clock import utcnow

router = APIRouter()
MODEL_PATH = os.path.join(os.path.dirname(__file__), "../../recommendation_model.json")
SHOWN = 3


def _model():
    if settings.RECOMMENDER != "xgboost" or not os.path.exists(MODEL_PATH):
        return None
    import xgboost as xgb
    model = xgb.XGBClassifier()
    model.load_model(MODEL_PATH)
    return model


def problem_stats(db):
    """Per problem: (players who tried, players who solved, submissions, accepted)."""
    accepted = case((Submission.verdict == "Accepted", Submission.user_id))
    return {pid: rest for pid, *rest in db.query(
        Submission.problem_id, func.count(func.distinct(Submission.user_id)), func.count(func.distinct(accepted)),
        func.count(), func.sum(case((Submission.verdict == "Accepted", 1), else_=0))).filter(
        Submission.status == "COMPLETED").group_by(Submission.problem_id)}


@router.get("/")
def get_recommendations(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    problems = db.query(Problem).options(selectinload(Problem.topics)).filter(*listed()).order_by(Problem.id).all()
    level = {p.id: p.difficulty.value for p in problems}
    topics_of = {p.id: {t.name for t in p.topics} for p in problems}
    history = recommender.History()
    for pid, verdict in db.query(Submission.problem_id, Submission.verdict).filter(
            Submission.user_id == current_user.id, Submission.status == "COMPLETED").order_by(Submission.created_at):
        if pid in level:
            history.add(pid, verdict, level[pid])
    open_problems = [p for p in problems if p.id not in history.solved]
    if not open_problems:
        return []
    stats = problem_stats(db)
    candidates = [(p.id, level[p.id], topics_of[p.id], *stats.get(p.id, (0, 0, 0, 0))[:2]) for p in open_problems]
    model = _model()
    name = "xgboost" if model is not None else "baseline"
    probabilities = None
    if model is not None:
        import pandas as pd
        rows = [recommender.legacy_features(level[p.id], history, *stats.get(p.id, (0, 0, 0, 0))[2:])
                for p in open_problems]
        probabilities = [float(x) for x in model.predict_proba(pd.DataFrame(rows))[:, 1]]
    picks = recommender.rank(candidates, history, topics_of, probabilities)[:SHOWN]
    algorithm = recommender.ALGORITHMS[name]
    log_impressions(db, current_user.id, [pid for pid, *_ in picks], algorithm)
    titles = {p.id: p.title for p in open_problems}
    return [{"id": pid, "title": titles[pid], "difficulty": difficulty, "reason": why, "algorithm": algorithm}
            for pid, difficulty, why in picks]


def log_impressions(db, user_id, problem_ids, algorithm):
    since = utcnow() - timedelta(days=1)
    recent = {pid for pid, in db.query(RecommendationEvent.problem_id).filter(
        RecommendationEvent.user_id == user_id, RecommendationEvent.algorithm == algorithm,
        RecommendationEvent.shown_at >= since)}
    for position, pid in enumerate(problem_ids, 1):
        if pid not in recent:
            db.add(RecommendationEvent(user_id=user_id, problem_id=pid, algorithm=algorithm, rank=position))
    try:
        db.commit()
    except Exception:
        # Logging must never cost the player their recommendations.
        db.rollback()
        logging.getLogger(__name__).warning("Could not record recommendation impressions", exc_info=True)


@router.post("/{problem_id}/opened")
def opened(problem_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Mark the latest unopened impression of this problem from the past week as opened."""
    event = db.query(RecommendationEvent).filter(
        RecommendationEvent.user_id == current_user.id, RecommendationEvent.problem_id == problem_id,
        RecommendationEvent.opened_at.is_(None),
        RecommendationEvent.shown_at >= utcnow() - timedelta(days=7)).order_by(
        RecommendationEvent.shown_at.desc()).first()
    if event:
        event.opened_at = utcnow()
        db.commit()
    return {}
