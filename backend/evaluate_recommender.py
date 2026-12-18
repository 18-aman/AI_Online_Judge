"""Offline evaluation of the practice recommender. Reads the database; changes nothing.

Target: a player who starts an unseen problem solves it within three attempts and seven
days. Every first attempt in the history is one example, with features computed only from
submissions made before it. Examples are split chronologically (the latest 30% are held
out), and on the held-out part this compares:

  base rate   the training share of solves, for every example (the bar to clear)
  baseline    topic-baseline-v1, the default ranker's estimate (no training)
  xgboost     the model's four legacy features, retrained on the training part

using the Brier score (lower is better) and AUC, for everyone and for new players (fewer
than five problems tried before). It also reports, per algorithm, how many logged
recommendations were opened, attempted and solved within seven days.

The verdict favours XGBoost only with enough held-out examples and a clearly lower Brier
score for everyone and for new players; otherwise keep the baseline (RECOMMENDER=baseline).

Usage (from backend/, with the database settings in the environment):
  python evaluate_recommender.py [--json FILE]
"""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta

from app.services import recommender
from app.core.clock import utcnow

WINDOW = timedelta(days=7)
ATTEMPTS = 3
HOLDOUT = 0.3
MIN_TEST = 200
MARGIN = 0.005
NEW_PLAYER = 5


def examples(submissions, level, topics_of):
    """submissions: (user_id, problem_id, verdict, created_at) completed rows, any order."""
    rows = sorted(submissions, key=lambda r: (r[3], str(r[0]), str(r[1])))
    by_pair = defaultdict(list)
    for user, pid, verdict, at in rows:
        by_pair[user, pid].append((verdict, at))
    histories = defaultdict(recommender.History)
    players, solvers = defaultdict(set), defaultdict(set)
    submitted, accepted = defaultdict(int), defaultdict(int)
    out = []
    for user, pid, verdict, at in rows:
        if pid not in level:
            continue
        history = histories[user]
        if pid not in history.attempted:
            first = by_pair[user, pid]
            label = any(v == "Accepted" for v, when in first[:ATTEMPTS] if when - at <= WINDOW)
            difficulty = level[pid]
            out.append({
                "at": at, "new": len(history.attempted) < NEW_PLAYER, "label": int(label),
                "baseline": recommender.estimate(difficulty, topics_of.get(pid, set()), history, topics_of,
                                                 len(players[pid]), len(solvers[pid])),
                "features": recommender.legacy_features(difficulty, history, submitted[pid], accepted[pid])})
        history.add(pid, verdict, level[pid])
        players[pid].add(user)
        submitted[pid] += 1
        if verdict == "Accepted":
            solvers[pid].add(user)
            accepted[pid] += 1
    return out


def scores(labels, predictions):
    from sklearn.metrics import brier_score_loss, roc_auc_score
    result = {"n": len(labels), "solved": round(sum(labels) / len(labels), 3) if labels else None,
              "brier": round(float(brier_score_loss(labels, predictions)), 4) if labels else None, "auc": None}
    if len(set(labels)) == 2:
        result["auc"] = round(float(roc_auc_score(labels, predictions)), 3)
    return result


def compare(data):
    cut = int(len(data) * (1 - HOLDOUT))
    train, test = data[:cut], data[cut:]
    report = {"examples": len(data), "train": len(train), "test": len(test)}
    if len(test) < MIN_TEST or len({row["label"] for row in train}) < 2:
        report["verdict"] = (f"Not enough history to compare ({len(test)} held-out examples, {MIN_TEST} needed). "
                             "Keep the baseline.")
        report["recommend"] = "baseline"
        return report
    import pandas as pd
    import xgboost as xgb
    model = xgb.XGBClassifier(n_estimators=200, max_depth=3, learning_rate=0.05, eval_metric="logloss")
    model.fit(pd.DataFrame([r["features"] for r in train]), [r["label"] for r in train])
    learned = model.predict_proba(pd.DataFrame([r["features"] for r in test]))[:, 1]
    base = sum(r["label"] for r in train) / len(train)
    groups = {"all": range(len(test)), "new players": [i for i, r in enumerate(test) if r["new"]]}
    for name, index in groups.items():
        labels = [test[i]["label"] for i in index]
        report[name] = {"base rate": scores(labels, [base] * len(labels)),
                        "baseline": scores(labels, [test[i]["baseline"] for i in index]),
                        "xgboost": scores(labels, [float(learned[i]) for i in index])}
    wins = all(report[g]["xgboost"]["brier"] is not None and
               report[g]["xgboost"]["brier"] + MARGIN < report[g]["baseline"]["brier"]
               for g in groups if report[g]["baseline"]["n"])
    report["recommend"] = "xgboost" if wins else "baseline"
    report["verdict"] = ("XGBoost has a clearly lower Brier score for everyone and for new players. "
                         "Retrain recommendation_model.json on all history, then set RECOMMENDER=xgboost."
                         if wins else "XGBoost does not clearly beat the baseline. Keep RECOMMENDER=baseline.")
    return report


def funnel(events, submissions):
    """events: (user_id, problem_id, algorithm, shown_at, opened_at); submissions as in examples."""
    by_pair = defaultdict(list)
    for user, pid, verdict, at in submissions:
        by_pair[user, pid].append((at, verdict))
    result = {}
    for user, pid, algorithm, shown, opened in events:
        row = result.setdefault(algorithm, {"shown": 0, "opened": 0, "attempted": 0, "solved": 0})
        later = [(at, v) for at, v in by_pair[user, pid] if shown <= at <= shown + WINDOW]
        row["shown"] += 1
        row["opened"] += opened is not None
        row["attempted"] += bool(later)
        row["solved"] += any(v == "Accepted" for _, v in later)
    for row in result.values():
        row["solved per impression"] = round(row["solved"] / row["shown"], 3)
    return result


def evaluate(db):
    from app.models import Problem, Submission
    from app.models.recommendation import RecommendationEvent
    from sqlalchemy.orm import selectinload
    problems = db.query(Problem).options(selectinload(Problem.topics)).all()
    level = {p.id: p.difficulty.value for p in problems}
    topics_of = {p.id: {t.name for t in p.topics} for p in problems}
    rows = db.query(Submission.user_id, Submission.problem_id, Submission.verdict, Submission.created_at).filter(
        Submission.status == "COMPLETED", Submission.user_id.isnot(None)).all()
    events = db.query(RecommendationEvent.user_id, RecommendationEvent.problem_id, RecommendationEvent.algorithm,
                      RecommendationEvent.shown_at, RecommendationEvent.opened_at).all()
    report = compare(examples(rows, level, topics_of))
    report["impressions"] = funnel(events, rows)
    report["generated_at"] = utcnow().isoformat(timespec="seconds") + "Z"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", help="also write the report to this file")
    args = parser.parse_args()
    from app.core.database import SessionLocal
    with SessionLocal() as db:
        report = evaluate(db)
    text = json.dumps(report, indent=2, default=str)
    print(text)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            handle.write(text)


if __name__ == "__main__":
    main()
