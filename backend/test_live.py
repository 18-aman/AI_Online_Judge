"""Live standings stream: authentication, first event, and an update after a verdict."""
import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.live as live
from app.core.clock import utcnow
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models import Problem, Submission, TestCase, User
from app.models.contest import Contest, ContestProblem
from app.models.problem import Difficulty


class Events:
    """Reads server-sent events from one response, a few at a time."""

    def __init__(self, response):
        self.chunks, self.buffer = response.iter_text(), ""

    def next(self):
        while "\n\n" not in self.buffer:
            self.buffer += next(self.chunks)
        block, self.buffer = self.buffer.split("\n\n", 1)
        return json.loads(block[6:]) if block.startswith("data: ") else self.next()


class LiveStandingsTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine, expire_on_commit=False)
        self.db = factory()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.user = User(email="live@example.com", username="live", password_hash="unused")
        problem = Problem(title="Echo", description="Echo", difficulty=Difficulty.EASY,
                          test_cases=[TestCase(input_data="1", expected_output="1", is_hidden=False)])
        now = utcnow()
        self.contest = Contest(title="Live", start_time=now - timedelta(minutes=5), end_time=now + timedelta(hours=1),
                               problems=[ContestProblem(problem=problem)])
        self.db.add_all([self.user, problem, self.contest])
        self.db.commit()
        self.problem = problem
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        for name, value in (("SessionLocal", factory), ("RECHECK", 0.05), ("LIFETIME", 2)):
            patcher = patch.object(live, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer " + create_access_token({"sub": str(self.user.id)})}
        self.path = f"/contests/{self.contest.id}/standings/stream"

    def test_requires_a_session_and_a_contest(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)
        missing = self.client.get(f"/contests/{uuid4()}/standings/stream", headers=self.headers)
        self.assertEqual(missing.status_code, 404)

    def test_sends_standings_then_updates(self):
        # TestClient returns a streamed body only when the stream ends, so the verdict
        # lands from inside the stream: just before its second recompute.
        compute, calls = live._standings, []

        def standings(contest_id):
            calls.append(contest_id)
            if len(calls) == 2:
                self.db.add(Submission(user_id=self.user.id, problem_id=self.problem.id,
                                       contest_id=self.contest.id, language="python", code="x",
                                       status="COMPLETED", verdict="Accepted", created_at=utcnow()))
                self.db.commit()
            return compute(contest_id)

        with patch.object(live, "_standings", standings), \
                self.client.stream("GET", self.path, headers=self.headers) as response:
            self.assertEqual(response.headers["content-type"].split(";")[0], "text/event-stream")
            reader = Events(response)
            first, update = reader.next(), reader.next()
        self.assertEqual((first["state"], first["rows"]), ("Live", []))
        self.assertEqual([(r["username"], r["score"]) for r in update["rows"]], [("live", 100)])
        self.assertNotIn("user_id", update["rows"][0])


if __name__ == "__main__":
    unittest.main()
