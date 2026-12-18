"""Problem recommendations, and the features shared by live ranking and offline evaluation.

The default ranker is a smoothed per-topic baseline: an estimate of the chance a player
solves a problem, built from how many players solve it and how this player does on its
topics, counted per problem rather than per submission so retries do not dominate. The
XGBoost model is opt-in (RECOMMENDER=xgboost) until evaluate_recommender.py shows it beats
the baseline on held-out history. Estimates rank problems; they are not shown as
percentages, because neither model is calibrated yet. Each pick carries a plain reason.
"""
from dataclasses import dataclass, field

ALGORITHMS = {"baseline": "topic-baseline-v1", "xgboost": "xgboost-v1"}
TARGET = 0.65  # aim for problems a player will probably, but not certainly, solve
PRIOR = {"EASY": 0.6, "MEDIUM": 0.4, "HARD": 0.2}
LEVEL = {"EASY": 1, "MEDIUM": 2, "HARD": 3}
NAMES = {1: "easy", 2: "medium", 3: "hard"}


@dataclass
class History:
    """A player's record before some moment, counted per problem."""
    attempted: set = field(default_factory=set)
    solved: set = field(default_factory=set)
    levels: set = field(default_factory=set)  # difficulty levels of solved problems
    submissions: int = 0
    accepted: int = 0

    def add(self, problem_id, verdict, difficulty):
        self.submissions += 1
        self.attempted.add(problem_id)
        if verdict == "Accepted":
            self.accepted += 1
            self.solved.add(problem_id)
            self.levels.add(LEVEL[difficulty])

    def rate(self):
        return (len(self.solved) + 1) / (len(self.attempted) + 2)

    def topic(self, topics_of, topic):
        tries = [p for p in self.attempted if topic in topics_of.get(p, ())]
        return len(tries), sum(p in self.solved for p in tries)


def problem_rate(difficulty, players, solvers):
    """Share of players who solve a problem, smoothed toward a difficulty prior."""
    return (solvers + 5 * PRIOR[difficulty]) / (players + 5)


def estimate(difficulty, topics, history, topics_of, players, solvers):
    """Baseline chance that this player solves this problem."""
    overall = history.rate()
    tries = solved = 0
    for topic in topics:
        t, s = history.topic(topics_of, topic)
        tries, solved = tries + t, solved + s
    skill = (solved + 3 * overall) / (tries + 3)
    return 0.5 * problem_rate(difficulty, players, solvers) + 0.5 * skill


def legacy_features(difficulty, history, submissions, accepted):
    """The four inputs recommendation_model.json was trained on (per-submission rates)."""
    rate = history.accepted / history.submissions if history.submissions else 0.5
    level = LEVEL[difficulty]
    prior = {1: 0.6, 2: 0.4, 3: 0.2}[level]
    return {"user_success_rate": rate, "user_skill_tier": 1 if rate < 0.3 else 2 if rate < 0.7 else 3,
            "problem_difficulty": level, "problem_pass_rate": (accepted + 10 * prior) / (submissions + 10)}


def reason(difficulty, topics, history, topics_of, players, solvers):
    for topic in sorted(topics):
        tries, solved = history.topic(topics_of, topic)
        if tries > solved and solved / tries < 0.5:
            return f"Practice {topic} after an unfinished problem."
    if not history.attempted:
        return ("A good first problem: most players who try it solve it."
                if problem_rate(difficulty, players, solvers) >= 0.5 else "A first problem close to your level.")
    fresh = [t for t in sorted(topics) if not history.topic(topics_of, t)[0]]
    if fresh:
        return f"Try a topic you have not practised yet: {fresh[0]}."
    top = max(history.levels, default=0)
    if top and LEVEL[difficulty] == top + 1:
        return f"A step up from the {NAMES[top]} problems you have solved."
    return "Close to your current level."


def rank(candidates, history, topics_of, probabilities=None):
    """Order candidates (id, difficulty, topics, players, solvers) by closeness to TARGET.

    probabilities, when given, replaces the baseline estimate (the XGBoost path).
    Ties go to the easier problem, then the stable ID order.
    """
    scored = []
    for i, (pid, difficulty, topics, players, solvers) in enumerate(candidates):
        p = probabilities[i] if probabilities is not None else estimate(
            difficulty, topics, history, topics_of, players, solvers)
        scored.append((abs(p - TARGET), LEVEL[difficulty], str(pid), pid, difficulty, topics, players, solvers))
    scored.sort(key=lambda row: row[:3])
    return [(pid, difficulty, reason(difficulty, topics, history, topics_of, players, solvers))
            for *_, pid, difficulty, topics, players, solvers in scored]
