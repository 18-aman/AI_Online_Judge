"""Recommender, evaluation and AI coach behaviour (engineering review item 7)."""
import random
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import evaluate_recommender as ev
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Problem, Submission, TestCase, Topic, User
from app.models.problem import Difficulty
from app.models.recommendation import RecommendationEvent
from app.services import recommender


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.topics = {"a": {"arrays"}, "b": {"graphs"}, "c": {"arrays", "graphs"}}

    def test_failed_attempt_flags_only_weak_topics(self):
        history = recommender.History()
        history.add("a", "Wrong Answer", "EASY")
        why = recommender.reason("EASY", {"arrays"}, history, self.topics, 0, 0)
        self.assertEqual(why, "Practice arrays after an unfinished problem.")
        # One miss among mostly solved arrays problems is not a weakness.
        history.add("x1", "Accepted", "EASY")
        history.add("x2", "Accepted", "EASY")
        topics = {**self.topics, "x1": {"arrays"}, "x2": {"arrays"}}
        self.assertNotIn("Practice arrays", recommender.reason("EASY", {"arrays"}, history, topics, 0, 0))

    def test_reasons_for_new_and_growing_players(self):
        fresh = recommender.History()
        self.assertIn("first problem", recommender.reason("EASY", set(), fresh, self.topics, 10, 9))
        grown = recommender.History()
        grown.add("a", "Accepted", "EASY")
        self.assertIn("topic you have not practised yet: graphs",
                      recommender.reason("MEDIUM", {"graphs"}, grown, self.topics, 0, 0))
        self.assertEqual(recommender.reason("MEDIUM", {"arrays"}, grown, self.topics, 0, 0),
                         "A step up from the easy problems you have solved.")

    def test_rank_targets_likely_but_not_certain(self):
        history = recommender.History()
        candidates = [("easy", "EASY", set(), 100, 99), ("hard", "HARD", set(), 100, 1),
                      ("fit", "MEDIUM", set(), 100, 80)]
        order = [pid for pid, *_ in recommender.rank(candidates, history, {})]
        self.assertEqual(order[0], "fit")
        self.assertEqual(order[-1], "hard")


class EvaluationTests(unittest.TestCase):
    def test_features_use_only_earlier_history_and_label_window(self):
        t = datetime(2026, 1, 1)
        level = {"p": "EASY", "q": "EASY"}
        rows = [("u", "p", "Wrong Answer", t), ("u", "p", "Wrong Answer", t + timedelta(hours=1)),
                ("u", "p", "Wrong Answer", t + timedelta(hours=2)), ("u", "p", "Accepted", t + timedelta(hours=3)),
                ("u", "q", "Accepted", t + timedelta(days=8)), ("v", "q", "Wrong Answer", t + timedelta(days=9)),
                ("v", "q", "Accepted", t + timedelta(days=17))]
        data = ev.examples(rows, level, {})
        self.assertEqual([d["label"] for d in data], [0, 1, 0])  # fourth try; solved; outside 7 days
        first = data[0]["features"]
        self.assertEqual(first["user_success_rate"], 0.5)  # nothing earlier: the neutral default
        self.assertEqual(data[1]["features"]["user_success_rate"], 0.25)  # 1 of 4 earlier submissions
        # v's example counts u's solve of q, which happened earlier, and nothing later.
        self.assertEqual(data[2]["features"]["problem_pass_rate"], (1 + 10 * 0.6) / (1 + 10))

    def test_small_history_keeps_baseline(self):
        report = ev.compare([{"at": i, "new": True, "label": i % 2, "baseline": 0.5,
                              "features": recommender.legacy_features("EASY", recommender.History(), 0, 0)}
                             for i in range(50)])
        self.assertEqual(report["recommend"], "baseline")
        self.assertIn("Not enough history", report["verdict"])

    def test_compare_reports_both_models(self):
        rng = random.Random(3)
        t = datetime(2026, 1, 1)
        level = {f"p{i}": rng.choice(["EASY", "MEDIUM", "HARD"]) for i in range(40)}
        skill = {f"u{i}": rng.random() for i in range(80)}
        rows = []
        for n in range(2400):
            user, pid = rng.choice(list(skill)), rng.choice(list(level))
            chance = skill[user] * recommender.PRIOR[level[pid]] * 1.6
            rows.append((user, pid, "Accepted" if rng.random() < chance else "Wrong Answer", t + timedelta(hours=n)))
        report = ev.compare(ev.examples(rows, level, {}))
        self.assertGreaterEqual(report["test"], ev.MIN_TEST)
        for name in ("base rate", "baseline", "xgboost"):
            self.assertIsNotNone(report["all"][name]["brier"])
        self.assertIn(report["recommend"], ("baseline", "xgboost"))

    def test_funnel(self):
        t = datetime(2026, 1, 1)
        events = [("u", "p", "topic-baseline-v1", t, t), ("u", "q", "topic-baseline-v1", t, None),
                  ("v", "p", "topic-baseline-v1", t, None)]
        rows = [("u", "p", "Accepted", t + timedelta(days=1)), ("u", "q", "Wrong Answer", t + timedelta(days=2)),
                ("v", "p", "Accepted", t + timedelta(days=9))]
        self.assertEqual(ev.funnel(events, rows)["topic-baseline-v1"],
                         {"shown": 3, "opened": 1, "attempted": 2, "solved": 1, "solved per impression": 0.333})


class ApiTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.db = sessionmaker(engine, expire_on_commit=False)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.addCleanup(app.dependency_overrides.clear)
        self.user = User(email="learner@example.com", username="learner", password_hash="unused")
        arrays = Topic(name="arrays")
        self.problems = [Problem(title=f"P{i}", description="Read a number", difficulty=Difficulty(d), topics=[arrays],
                                 test_cases=[TestCase(input_data="1", expected_output="1", is_hidden=False)])
                         for i, d in enumerate(["EASY", "MEDIUM", "HARD", "EASY"])]
        self.db.add_all([self.user, *self.problems])
        self.db.commit()
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_recommendations_log_once_a_day_and_record_opens(self):
        self.db.add(Submission(user_id=self.user.id, problem_id=self.problems[0].id, language="python",
                               code="x", status="COMPLETED", verdict="Wrong Answer"))
        self.db.commit()
        picks = self.client.get("/recommendations/").json()
        self.assertEqual(len(picks), 3)
        self.assertTrue(all(p["reason"] and p["algorithm"] == "topic-baseline-v1" for p in picks))
        self.assertTrue(all("probability" not in key and "score" not in key for p in picks for key in p))
        self.client.get("/recommendations/")
        self.assertEqual(self.db.query(RecommendationEvent).count(), 3)
        self.assertEqual(self.client.post(f"/recommendations/{picks[0]['id']}/opened").status_code, 200)
        opened = self.db.query(RecommendationEvent).filter(RecommendationEvent.opened_at.isnot(None)).all()
        self.assertEqual([str(e.problem_id) for e in opened], [str(picks[0]["id"])])

    def test_insights_unlock_the_editorial_after_solving(self):
        problem = self.problems[0]
        problem.editorial = "Use a stack."
        rival = User(email="rival@example.com", username="rival", password_hash="unused")
        self.db.add(rival)
        self.db.commit()

        def judged(user, verdict, ms, language="python"):
            self.db.add(Submission(user_id=user.id, problem_id=problem.id, language=language, code="x",
                                   status="COMPLETED", verdict=verdict,
                                   results=[{"status": verdict, "runtime_ms": ms}, {"status": verdict, "runtime_ms": 1}]))
            self.db.commit()

        judged(rival, "Accepted", 50)
        judged(rival, "Accepted", 30)
        judged(rival, "Accepted", 5, "cpp")
        judged(self.user, "Wrong Answer", 10)
        path = f"/problems/{problem.id}/insights"
        before = self.client.get(path).json()
        self.assertEqual((before["players"], before["solvers"], before["submissions"]), (2, 1, 4))
        self.assertEqual(before["acceptance"], 0.75)
        self.assertEqual(before["languages"], [{"language": "python", "solutions": 2}, {"language": "cpp", "solutions": 1}])
        self.assertEqual((before["solved"], before["editorial"], before["runtime"]), (False, None, None))
        judged(self.user, "Accepted", 20)
        after = self.client.get(path).json()
        self.assertEqual(after["editorial"], "Use a stack.")
        # Same language only, each player's fastest: rival 30 ms (not 50, not the C++ 5 ms).
        self.assertEqual(after["runtime"], {"language": "python", "yours_ms": 20, "players": 2,
                                            "median_ms": 30, "faster_than": 0.5})
        problem.published = False
        self.db.commit()
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_interview_rounds_resume_after_a_reload(self):
        problem = self.problems[0]
        sub = Submission(user_id=self.user.id, problem_id=problem.id, language="python", code="print(1)",
                         status="COMPLETED", verdict="Accepted", results=[{"status": "Accepted"}])
        self.db.add(sub)
        self.db.commit()
        current = f"/interview/sessions/current?problem_id={problem.id}"
        self.assertIsNone(self.client.get(current).json())
        started = self.client.post("/interview/sessions", json={"problem_id": str(problem.id), "minutes": 45}).json()
        self.assertEqual((started["minutes"], started["status"]), (45, "open"))
        self.assertTrue(started["started_at"].endswith("Z"))
        sid = started["id"]
        self.client.patch(f"/interview/sessions/{sid}", json={"plan": "Read once, print the sum."})
        self.assertEqual(self.client.get(current).json()["plan"], "Read once, print the sum.")
        step = {"submission_id": str(sub.id), "approach": "Read once, print the sum.", "session_id": sid}
        question = self.client.post("/interview", json=step).json()
        resumed = self.client.get(current).json()
        self.assertEqual(resumed["question"]["text"], question["text"])
        self.assertEqual((resumed["question"]["verdict"], resumed["question"]["passed"]), ("Accepted", 1))
        self.client.patch(f"/interview/sessions/{sid}", json={"answer": "Constant memory, one pass."})
        self.assertEqual(self.client.get(current).json()["answer"], "Constant memory, one pass.")
        self.client.post("/interview", json={**step, "question": question["text"], "answer": "Constant memory, one pass."})
        done = self.client.get(current).json()
        self.assertEqual((done["status"], done["feedback"]["kind"]), ("complete", "prompt"))
        # A finished round accepts no more edits; a new round replaces it; reset clears it.
        self.assertEqual(self.client.patch(f"/interview/sessions/{sid}", json={"answer": "late"}).status_code, 404)
        again = self.client.post("/interview/sessions", json={"problem_id": str(problem.id)}).json()
        self.assertNotEqual(again["id"], sid)
        self.assertEqual(self.client.get(current).json()["id"], again["id"])
        self.client.post(f"/interview/sessions/{again['id']}/reset")
        self.assertIsNone(self.client.get(current).json())
        other = User(email="other@example.com", username="other", password_hash="unused")
        self.db.add(other)
        self.db.commit()
        third = self.client.post("/interview/sessions", json={"problem_id": str(problem.id)}).json()
        app.dependency_overrides[get_current_user] = lambda: other
        self.assertEqual(self.client.patch(f"/interview/sessions/{third['id']}", json={"plan": "x"}).status_code, 404)
        self.assertEqual(self.client.post("/interview", json={**step, "session_id": third["id"]}).status_code, 404)

    def test_admin_edits_editorials(self):
        from app.api.deps import get_current_admin_user
        app.dependency_overrides[get_current_admin_user] = lambda: self.user
        path = f"/admin/problems/{self.problems[1].id}/editorial"
        self.assertEqual(self.client.put(path, json={"editorial": "  Sort first.  "}).json()["editorial"], "Sort first.")
        self.assertEqual(self.client.get(path).json()["editorial"], "Sort first.")
        self.client.put(path, json={"editorial": ""})
        self.db.expire_all()
        self.assertIsNone(self.db.get(Problem, self.problems[1].id).editorial)

    def test_coach_failures_are_errors_not_feedback(self):
        path = f"/problems/{self.problems[0].id}/mentor"
        body = {"code": "print(1)", "language": "python"}
        with patch.object(settings, "GROQ_API_KEY", ""):
            response = self.client.post(path, json=body)
            self.assertEqual((response.status_code, response.json()["detail"]),
                             (503, "The AI coach is not configured on this server."))
        with patch.object(settings, "GROQ_API_KEY", "mock"), patch("app.services.ai_mentor.Groq") as provider:
            create = provider.return_value.chat.completions.create
            create.side_effect = RuntimeError("secret upstream detail")
            response = self.client.post(path, json=body)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("secret", response.text)
            create.side_effect = None
            choice = SimpleNamespace(message=SimpleNamespace(content="  "), finish_reason="stop")
            create.return_value.choices = [choice]
            self.assertEqual(self.client.post(path, json=body).status_code, 503)
            choice.message.content, choice.finish_reason = "Think about the input size", "length"
            hint = self.client.post(path, json=body).json()["hint"]
            self.assertTrue(hint.startswith("Think about the input size") and "cut short" in hint)
            sent = create.call_args.kwargs["messages"]
            self.assertIn("Read a number", sent[1]["content"])
            self.assertIn("as data", sent[0]["content"])


if __name__ == "__main__":
    unittest.main()
