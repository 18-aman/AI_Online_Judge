import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.api.practice import utcnow
from app.core.database import Base, get_db
from app.main import app
from app.models import Problem, TestCase, Submission, User
from app.models.user import UserRole
from app.worker import execute_preview


class PracticeTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.factory = sessionmaker(engine, expire_on_commit=False)
        self.db = self.factory()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.user = User(email="demo@example.com", username="tester", password_hash="unused")
        problem = Problem(title="Echo", description="Echo input", difficulty="EASY", test_cases=[
            TestCase(input_data="1", expected_output="1", is_hidden=False),
            TestCase(input_data="2", expected_output="2", is_hidden=True)])
        self.db.add_all([self.user, problem])
        self.db.commit()
        self.pid = str(problem.id)
        self.path = "/problems/" + self.pid
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user

    def test_monitor_access_and_redis_outage(self):
        from redis import ConnectionError as RedisConnectionError
        from app.services.monitor import record, pulse
        url = "/admin/performance"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.user.role = UserRole.ADMIN
        self.db.add(Submission(problem_id=self.db.query(Problem).one().id, user_id=self.user.id,
                               code="private-code", language="cpp", status="PENDING"))
        self.db.commit()
        with patch("app.services.monitor.connection", side_effect=RedisConnectionError()):
            record("submit", "cpp", {"status":"Accepted"}, 1)
            pulse("worker")
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["pending"], 1)
        self.assertFalse(response.json()["redis"])
        self.assertIsNone(response.json()["recent"])
        self.assertNotIn("private-code", response.text)

    def test_monitor_window(self):
        from app.services.monitor import summarize
        empty = summarize([], 1000)
        self.assertIsNone(empty["p95"])
        self.assertEqual(empty["buckets"], [0] * 15)
        base = dict(kind="submit", language="cpp", error=False, wait=None, build=0, cache="bypass")
        rows = [dict(base, at=100, ms=9000), dict(base, at=101, ms=100, wait=20, cache="hit"),
                dict(base, at=1000, ms=400, cache="miss", build=80, error=True),
                dict(base, at=998, ms=200, kind="run")]
        stats = summarize(rows, 1000)
        self.assertEqual([stats[k] for k in ("count","submissions","hits","misses","errors")], [3,2,1,1,1])
        self.assertEqual([stats[k] for k in ("p50","p95","wait_p95","build_p50")], [200,400,20,80])
        self.assertEqual(stats["buckets"], [1] + [0] * 13 + [2])

    @patch("app.worker.execute_submission.delay")
    @patch("app.worker.run_code_in_docker")
    def test_pinned_revision(self, runner, delay):
        from app.models import ProblemRevision, Rejudge
        from app.worker import execute_submission
        body = {"language":"python", "code":"print(input())"}
        sid = self.client.post(self.path+"/submit", json=body).json()["submission_id"]
        self.client.post(self.path+"/submit", json=body).raise_for_status()
        self.assertEqual(self.db.query(ProblemRevision).count(), 1)
        problem = self.db.query(Problem).one()
        hidden = self.db.query(TestCase).filter_by(is_hidden=True).one()
        old_limit = problem.time_limit
        hidden_id = str(hidden.id)
        hidden.expected_output = "modified"
        hidden.is_hidden = False
        problem.time_limit = 8
        problem.has_custom_checker, problem.checker_code = True, "changed"
        self.db.commit()

        def grade(*args, **kwargs):
            kwargs["provenance"].update(image="sha256:sample")
            return {"status":"Accepted", "results":[{"status":"Accepted","id":hidden_id,"output":"private"}]}
        runner.side_effect = grade
        with patch("app.worker.SessionLocal", self.factory):
            execute_submission.run(sid)
        self.db.expire_all()
        args = runner.call_args.args
        self.assertEqual([c.expected_output for c in args[2]], ["1","2"])
        self.assertEqual((args[3],args[4]), (old_limit,None))
        response = self.client.get("/problems/submissions/"+sid)
        self.assertNotIn("private", response.text)
        self.assertTrue(response.json()["results"][0]["hidden"])
        route = "/admin/submissions/"+sid+"/rejudge"
        self.assertEqual(self.client.post(route,json={"mode":"current"}).status_code,403)
        self.user.role = UserRole.ADMIN
        self.db.commit()
        rid = self.client.post(route,json={"mode":"current"}).json()["id"]
        self.assertEqual(self.client.post(route,json={"mode":"original"}).status_code,409)
        self.assertEqual(self.db.query(ProblemRevision).count(),2)
        problem.time_limit = 9
        self.db.commit()
        with patch("app.worker.SessionLocal", self.factory):
            execute_submission.run(rid, True)
            execute_submission.run(rid, True)
        self.assertEqual(runner.call_count,2)
        self.assertEqual(runner.call_args.args[3:5],(8,"changed"))
        self.assertEqual(self.db.query(Rejudge).one().status,"COMPLETED")
        self.assertEqual(self.db.query(Submission).count(),2)
        self.client.delete("/admin"+self.path).raise_for_status()
        self.assertEqual(self.client.get("/problems/").json(),[])
        self.assertEqual(self.client.post(self.path+"/submit",json=body).status_code,404)
        self.assertEqual(len(self.client.get(self.path+"/history").json()),2)
        self.client.post("/admin"+self.path+"/restore").raise_for_status()
        self.assertEqual(len(self.client.get("/problems/").json()),1)

    def test_legacy_replay_unavailable(self):
        self.user.role = UserRole.ADMIN
        old = Submission(problem_id=self.db.query(Problem).one().id,user_id=self.user.id,
                         code="pass",language="python",status="COMPLETED",verdict="Accepted")
        self.db.add(old)
        self.db.commit()
        route = f"/admin/submissions/{old.id}/rejudge"
        self.assertEqual(self.client.post(route,json={"mode":"original"}).status_code,409)
        self.assertIsNone(self.client.get(self.path+"/history").json()[0]["version"])

    def test_catalog(self):
        from sqlalchemy import event
        from app.models import Topic
        topic = Topic(name="Math")
        for n in range(205):
            self.db.add(Problem(title=f"Task {n}", description="Details", topics=[topic],
                                difficulty="MEDIUM", test_cases=[TestCase(input_data="0",expected_output="0")]))
        self.db.commit()
        queries = []
        event.listen(self.db.get_bind(), "before_cursor_execute", lambda *args: queries.append(args[2]))
        url = "/problems/catalog"
        page = self.client.post(url, json={"topic":"Math", "skip":200}).json()
        self.assertEqual(len(queries), 3)
        self.assertEqual(page["total"], 205)
        self.assertEqual(len(page["items"]), 5)
        self.assertNotIn("description", page["items"][0])
        self.assertEqual(self.client.get(url+"/overview").json()["counts"]["MEDIUM"]["total"],205)
        self.assertEqual(self.client.post(url,json={"search":"%"}).json()["total"],0)
        self.assertEqual(self.client.post(url,json={"saved":[self.pid],"random":True}).json()["id"],self.pid)

    @patch("app.api.admin.run_code_in_docker")
    def test_generation(self, run):
        self.user.role = UserRole.ADMIN
        self.db.commit()
        url = "/admin"+self.path+"/generate-testcases"
        data = {"inputs":["3","4"],"reference_code":"print(input())","language":"python","sample_count":1}
        run.return_value = {"status":"Executed","results":[{"status":"Executed","output":x} for x in data["inputs"]]}
        for count in (2,0):
            response = self.client.post(url,json=data)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(len(response.json()["cases"]),count)
        self.assertTrue(self.db.query(TestCase).filter_by(input_data="4").one().is_hidden)
        self.assertEqual(self.client.post(url,json=dict(data,sample_count=2)).status_code,409)

    @patch("app.worker.execute_submission.delay", side_effect=ConnectionError)
    @patch("app.worker.run_code_in_docker")
    def test_recovery(self, runner, delay):
        from app.dispatch import recover_due
        from app.worker import execute_submission
        job = self.client.post(self.path+"/submit",json={"code":"pass","language":"python"}).json()
        sid = job["submission_id"]
        with patch("app.worker.SessionLocal",self.factory), patch("app.dispatch.SessionLocal",self.factory), patch.object(execute_submission,"apply_async") as publish:
            recover_due()
            recover_due()
            publish.assert_called_once_with(args=[sid],retry=False)
            def stale(*args, **kwargs):
                with self.factory.begin() as db:
                    db.query(Submission).update({"next_dispatch_at":utcnow()-timedelta(seconds=5)})
                recover_due()
                return {"status":"Wrong Answer","results":[]}
            runner.side_effect = stale
            execute_submission.run(sid)
            self.assertEqual(self.db.query(Submission).one().status,"PENDING")
            runner.side_effect = None
            runner.return_value = {"status":"Accepted","results":[]}
            execute_submission.run(sid)
            execute_submission.run(sid)
            self.db.expire_all()
            row = self.db.query(Submission).one()
            self.assertEqual((row.verdict,row.attempts,runner.call_count),("Accepted",2,2))

    @patch("app.worker.execute_submission.delay")
    @patch("app.worker.run_code_in_docker")
    def test_bounded_retries(self, runner, delay):
        from app.worker import execute_submission
        runner.return_value = {"status":"Internal Judge Error","results":[]}
        sid = self.client.post(self.path+"/submit",json={"code":"pass","language":"python"}).json()["submission_id"]
        with patch("app.worker.SessionLocal",self.factory):
            for _ in range(4):
                execute_submission.run(sid)
        self.assertEqual(runner.call_count,3)
        self.assertEqual(self.db.query(Submission).one().status,"FAILED")

    def test_daily_discussion_and_recommendations(self):
        self.assertEqual(self.client.get("/practice").json()["daily"]["id"], self.pid)
        self.assertEqual(self.client.post(self.path+"/comments", json={"body":"  "}).status_code, 400)
        self.assertEqual(self.client.post(self.path+"/comments", json={"body":"Hint?"}).status_code, 201)
        self.assertEqual(self.client.get(self.path+"/comments").json()[0]["username"], "tester")
        self.assertEqual(self.client.get("/recommendations/").json()[0]["id"], self.pid)

    @patch("app.worker.execute_submission.delay")
    def test_contest(self, delay):
        now = utcnow()
        event = {"title":"Test", "start":(now-timedelta(minutes=5)).isoformat()+"Z",
                 "end":(now+timedelta(minutes=20)).isoformat()+"Z", "problems":[self.pid]}
        self.assertEqual(self.client.post("/contests", json=event).status_code, 403)
        self.user.role = UserRole.ADMIN
        cid = self.client.post("/contests", json=event).json()["id"]
        self.user.role = UserRole.USER
        self.assertEqual(self.client.get("/contests").json()[0]["state"], "Live")
        body = {"code":"print(input())", "language":"python", "contest_id":str(uuid4())}
        self.assertEqual(self.client.post(self.path+"/submit",json=body).status_code, 409)
        for contest, verdict in [(None,"Accepted"),(cid,"Wrong Answer"),(cid,"Accepted"),(cid,"Accepted")]:
            body["contest_id"] = contest
            data = self.client.post(self.path+"/submit", json=body).json()
            row = self.db.query(Submission).order_by(Submission.created_at.desc()).first()
            row.status, row.verdict = "COMPLETED", verdict
            self.db.commit()
        board = self.client.get("/contests/"+cid+"/standings").json()
        self.assertEqual((board["state"], board["final"]), ("Live", False))
        board = board["rows"]
        self.assertEqual(board[0]["score"],100)
        self.assertEqual(board[0]["penalty"],25)
        self.user.role = UserRole.ADMIN
        self.db.commit()
        self.assertEqual(self.client.delete("/admin"+self.path).status_code,409)
        from app.worker import execute_submission
        rid = self.client.post("/admin/submissions/"+data["submission_id"]+"/rejudge",
                               json={"mode":"current"}).json()["id"]
        with patch("app.worker.SessionLocal",self.factory), patch("app.worker.run_code_in_docker",
                return_value={"status":"Wrong Answer", "results":[]}):
            execute_submission.run(rid, True)
        self.assertEqual(self.client.get("/contests/"+cid+"/standings").json()["rows"],board)
        self.user.role = UserRole.USER
        self.assertEqual(self.client.get("/practice").json()["streak"],1)
        self.assertEqual(len(self.client.get(self.path+"/history").json()),4)
        url = "/problems/submissions/"+data["submission_id"]+"/source"
        self.assertEqual(self.client.get(url).json()["code"], body["code"])
        self.user = User(id=uuid4(),role=UserRole.USER)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(self.path+"/history").json(),[])

    @patch("app.worker.run_code_in_docker")
    def test_preview(self, runner):
        with patch("app.worker.SessionLocal", self.factory):
            execute_preview.run(self.pid,"python","pass",None)
            self.assertEqual([case.input_data for case in runner.call_args.args[2]], ["1"])
            execute_preview.run(self.pid,"python","pass","")
            case, = runner.call_args.args[2]
            self.assertEqual(case.input_data,"")
            self.assertIsNone(case.expected_output)
        self.assertEqual(self.db.query(Submission).count(),0)

    @patch("app.worker.execute_preview.apply_async")
    def test_invalid_custom_input_never_queued(self, publish):
        row = self.db.query(Problem).one()
        row.signature_schema = {"function_name":"echo", "return_type":"integer", "io_version":2,
                                "parameters":[{"type":"integer", "name":"value"}]}
        self.db.commit()
        body = {"language":"cpp", "code":"source", "custom_input":"[true]"}
        self.assertEqual(self.client.post(self.path+"/run", json=body).status_code, 422)
        publish.assert_not_called()
        body["custom_input"] = "[1]"
        self.assertEqual(self.client.post(self.path+"/run", json=body).status_code, 202)
        self.assertEqual(publish.call_args.kwargs["args"][-1], str(self.user.id))

    def test_ratings(self):
        from app.api.practice import rate_field
        ratings = {}
        rate_field([{"user_id":"sam", "rank":1}, {"user_id":"lee","rank":2}], ratings)
        self.assertEqual(ratings, {"sam":1216,"lee":1184})
        self.assertEqual(self.client.get("/ratings").json(), [])

    def finalize_all(self):
        from app.services.contests import finalize_due
        done = finalize_due(self.factory)
        self.db.expire_all()  # requests get fresh sessions; the shared test session must reload
        return done

    def finished_event(self, mode, players, hours_ago=1):
        """A finished contest where each (user, verdict) submitted once to the shared problem."""
        from app.models import Contest, ContestProblem
        now = utcnow()
        event = Contest(title=mode, mode=mode, start_time=now-timedelta(hours=hours_ago+1),
                        end_time=now-timedelta(hours=hours_ago),
                        problems=[ContestProblem(problem_id=UUID(self.pid), points=100)])
        self.db.add(event)
        self.db.flush()
        for minute, (user, verdict, *status) in enumerate(players):
            self.db.add(Submission(problem_id=UUID(self.pid), user_id=user.id, contest_id=event.id, code="x",
                                   language="python", status=(status or ["COMPLETED"])[0], verdict=verdict,
                                   created_at=event.start_time+timedelta(minutes=minute+1)))
        self.db.commit()
        return event

    def test_only_rated_contests_change_ratings(self):
        rival = User(email="rival@example.com", username="rival", password_hash="unused")
        self.db.add(rival)
        self.finished_event("practice", [(self.user, "Accepted"), (rival, "Wrong Answer")])
        self.finalize_all()
        self.assertEqual(self.client.get("/ratings").json(), [])
        event = self.finished_event("rated", [(rival, "Accepted"), (self.user, "Wrong Answer")])
        self.assertEqual(self.client.get("/ratings").json(), [])
        self.finalize_all()
        self.assertEqual(self.client.get("/ratings").json(),
                         [{"username":"rival","rating":1216}, {"username":"tester","rating":1184}])
        # Ratings follow the account: renaming a player keeps their history.
        rival.username = "renamed"
        self.db.commit()
        self.assertEqual(self.client.get("/ratings").json()[0], {"username":"renamed","rating":1216})
        board = self.client.get(f"/contests/{event.id}/standings").json()
        self.assertTrue(board["final"])
        self.assertEqual([r["username"] for r in board["rows"]], ["renamed", "tester"])
        self.assertNotIn("user_id", board["rows"][0])

    def players(self, *names):
        rows = [User(email=n+"@example.com", username=n, password_hash="unused", role=UserRole.USER) for n in names]
        self.db.add_all(rows)
        self.db.flush()
        return rows

    def test_finalization_waits_and_runs_once(self):
        from app.models import ContestResult, RatingChange
        a, b = self.players("ana", "bo")
        event = self.finished_event("rated", [(a, "Accepted"), (b, None, "PENDING")])
        self.assertEqual(self.finalize_all(), [])
        board = self.client.get(f"/contests/{event.id}/standings").json()
        self.assertEqual((board["state"], board["final"], board["pending"]), ("Awaiting results", False, 1))
        # The late judgment is counted once it lands.
        late = self.db.query(Submission).filter_by(status="PENDING").one()
        late.status, late.verdict = "COMPLETED", "Accepted"
        self.db.commit()
        self.assertEqual(self.finalize_all(), [event.id])
        self.assertEqual(self.finalize_all(), [])
        from app.services.contests import finalize
        with self.factory() as db:
            finalize(db, event.id)
            db.commit()
        self.assertEqual(self.db.query(ContestResult).count(), 2)
        self.assertEqual(self.db.query(RatingChange).count(), 2)
        self.assertEqual(self.client.get("/contests").json()[0]["state"], "Final")

    def test_failed_grading_blocks_until_retried_or_forced(self):
        from app.models import ContestAudit
        a, b = self.players("ana", "bo")
        event = self.finished_event("practice", [(a, "Accepted"), (b, "Internal Judge Error", "FAILED")])
        self.assertEqual(self.finalize_all(), [])
        url = f"/admin/contests/{event.id}/finalize"
        self.assertEqual(self.client.post(url, json={"force": True}).status_code, 403)
        self.user.role = UserRole.ADMIN
        self.db.commit()
        self.assertEqual(self.client.post(url, json={}).status_code, 409)
        failed = self.db.query(Submission).filter_by(status="FAILED").one()
        retry = f"/admin/submissions/{failed.id}/retry"
        self.assertEqual(self.client.post(retry).status_code, 202)
        self.assertEqual(self.client.post(retry).status_code, 409)
        self.db.refresh(failed)
        self.assertEqual((failed.status, failed.attempts, failed.verdict), ("PENDING", 0, None))
        self.assertEqual(self.client.post(url, json={"force": True}).status_code, 409)  # pending never forces
        failed.status, failed.verdict = "FAILED", "Internal Judge Error"
        self.db.commit()
        self.assertEqual(self.client.post(url, json={"force": True}).json()["state"], "Final")
        audit = self.client.get(f"/admin/contests/{event.id}/audit").json()
        self.assertEqual(audit[0]["action"], "force-finalize")
        self.assertEqual(self.db.query(ContestAudit).count(), 1)

    def test_rated_contests_finalize_in_order(self):
        a, b = self.players("ana", "bo")
        first = self.finished_event("rated", [(a, "Accepted"), (b, None, "RUNNING")], hours_ago=5)
        second = self.finished_event("rated", [(b, "Accepted"), (a, "Wrong Answer")], hours_ago=1)
        self.assertEqual(self.finalize_all(), [])
        self.db.query(Submission).filter_by(status="RUNNING").update({"status": "COMPLETED", "verdict": "Wrong Answer"})
        self.db.commit()
        self.assertEqual(self.finalize_all(), [first.id, second.id])
        # ana: 1216 after the first, then loses to bo (1184): expected score 0.546, so -17.
        self.assertEqual({r["username"]: r["rating"] for r in self.client.get("/ratings").json()},
                         {"ana": 1199, "bo": 1201})

    @patch("app.worker.execute_submission.delay")
    def test_correction_replays_later_ratings(self, delay):
        from app.models import Rejudge
        a, b = self.players("ana", "bo")
        first = self.finished_event("rated", [(a, "Accepted"), (b, "Wrong Answer")], hours_ago=5)
        self.finished_event("rated", [(b, "Accepted"), (a, "Wrong Answer")], hours_ago=1)
        self.finalize_all()
        before = self.client.get("/ratings").json()
        self.user.role = UserRole.ADMIN
        self.assertEqual(self.client.post(f"/admin/contests/{first.id}/rejudge", json={}).json()["queued"], 2)
        url = f"/admin/contests/{first.id}/corrections"
        self.assertEqual(self.client.post(url, json={"reason": "Test 2 was wrong"}).status_code, 409)
        # The bad test is fixed: bo's attempt is accepted and ana's is not.
        for row in self.db.query(Rejudge):
            sub = self.db.get(Submission, row.submission_id)
            row.status, row.verdict = "COMPLETED", "Accepted" if sub.user_id == b.id else "Wrong Answer"
        self.db.commit()
        self.assertEqual(self.client.post(url, json={"reason": "short"}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"reason": "Test 2 had the wrong answer"}).status_code, 200)
        board = self.client.get(f"/contests/{first.id}/standings").json()["rows"]
        self.assertEqual([r["username"] for r in board], ["bo", "ana"])
        after = {r["username"]: r["rating"] for r in self.client.get("/ratings").json()}
        self.assertNotEqual(after, {r["username"]: r["rating"] for r in before})
        self.assertEqual(after, {"ana": 1169, "bo": 1231})  # bo wins both: 1216, then +15
        audit = self.client.get(f"/admin/contests/{first.id}/audit").json()[0]
        self.assertEqual((audit["action"], len(audit["changes"]["ratings"])), ("correction", 2))
        self.assertEqual(self.db.query(Submission).filter_by(verdict="Accepted").count(), 2)  # official verdicts untouched

    def test_draft_problems_are_hidden_until_published(self):
        self.user.role = UserRole.ADMIN
        self.db.commit()
        body = {"title": "Secret", "description": "d", "difficulty": "EASY", "topics": "", "published": False}
        pid = self.client.post("/admin/problems/", json=body).json()["id"]
        self.db.add(TestCase(problem_id=UUID(pid), input_data="1", expected_output="1", is_hidden=False))
        self.db.commit()
        self.assertFalse(next(p for p in self.client.get("/admin/problems/").json() if p["id"] == pid)["published"])
        self.assertEqual(self.client.get("/problems/"+pid).status_code, 200)  # admins can still prepare it
        self.user.role = UserRole.USER
        self.db.commit()
        self.assertEqual(self.client.get("/problems/"+pid).status_code, 404)
        self.assertEqual(self.client.post("/problems/"+pid+"/mentor", json={"code": "x", "language": "python"}).status_code, 404)
        self.assertNotIn(pid, [p["id"] for p in self.client.post("/problems/catalog", json={}).json()["items"]])
        self.assertEqual(self.client.put(f"/admin/problems/{pid}/visibility", json={"published": True}).status_code, 403)
        # A draft can still be scheduled into a rated contest and used there.
        cid = self.schedule("rated", start=30, problems=[pid]).json()["id"]
        self.move_contest(cid, -5, 60)
        self.assertEqual(self.client.get(f"/contests/{cid}/problems/{pid}").json()["title"], "Secret")
        self.user.role = UserRole.ADMIN
        self.db.commit()
        self.client.put(f"/admin/problems/{pid}/visibility", json={"published": True}).raise_for_status()
        self.move_contest(cid, -90, -30)
        self.user.role = UserRole.USER
        self.db.commit()
        self.assertEqual(self.client.get("/problems/"+pid).status_code, 200)

    def test_readiness_reports_each_dependency(self):
        from redis import ConnectionError as RedisConnectionError
        with patch("app.services.monitor.connection", side_effect=RedisConnectionError()):
            response = self.client.get("/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"], {"database": True, "redis": False, "worker": False, "dispatcher": False})
        with patch("app.services.monitor.connection") as redis:
            redis.return_value.exists.return_value = 1
            response = self.client.get("/ready")
        self.assertEqual((response.status_code, response.json()["ready"]), (200, True))
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_similarity_reports_are_admin_only_leads(self):
        from test_similarity import TWO_SUM, TWO_SUM_DISGUISED, TWO_SUM_BRUTE
        from app.models import SimilarityReport, SimilarityReview
        a, b, c, d = self.players("ana", "bo", "cy", "di")
        event = self.finished_event("practice", [(a, "Accepted"), (b, "Accepted"), (c, "Accepted"), (d, "Accepted")])
        other = self.finished_event("practice", [(a, "Accepted")], hours_ago=3)
        rows = {s.user_id: s for s in self.db.query(Submission).filter_by(contest_id=event.id)}
        rows[a.id].code, rows[b.id].code, rows[c.id].code = TWO_SUM, TWO_SUM_DISGUISED, TWO_SUM_BRUTE
        rows[d.id].code, rows[d.id].language = TWO_SUM, "ruby"  # other languages are never compared
        self.db.query(Submission).filter_by(contest_id=other.id).update({"code": TWO_SUM})
        self.db.commit()
        url = f"/admin/contests/{event.id}/similarity"
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.user.role = UserRole.ADMIN
        self.db.commit()
        run = self.client.post(url).json()
        self.assertEqual((run["groups"], run["new_reports"]), (2, 1))
        self.assertEqual(self.client.post(url).json()["new_reports"], 0)  # rerun keeps one report per pair
        report, = self.client.get(url).json()
        self.assertEqual(sorted(report["players"]), ["ana", "bo"])
        self.assertIn("Heuristic lead only", report["explanation"])
        self.assertNotIn("code", report)
        detail = self.client.get(f"/admin/similarity/{report['id']}").json()
        self.assertEqual(sorted(detail["code"]), sorted([TWO_SUM, TWO_SUM_DISGUISED]))
        review = self.client.post(f"/admin/similarity/{report['id']}/review", json={"action": "dismissed", "note": "Standard idiom"})
        self.assertEqual(review.json()["status"], "dismissed")
        self.assertEqual([r.action for r in self.db.query(SimilarityReview).order_by(SimilarityReview.created_at)],
                         ["viewed", "dismissed"])
        # Leads never touch grading, and players cannot see them.
        self.assertEqual(self.db.query(Submission).filter_by(verdict="Accepted").count(), 5)
        self.user.role = UserRole.USER
        self.db.commit()
        self.assertEqual(self.client.get(f"/admin/similarity/{report['id']}").status_code, 403)
        self.assertEqual(self.db.query(SimilarityReport).count(), 1)

    def test_contest_mode_rules(self):
        now = utcnow()
        self.user.role = UserRole.ADMIN
        event = {"title":"Rated", "mode":"rated", "problems":[self.pid],
                 "start":(now-timedelta(minutes=5)).isoformat()+"Z", "end":(now+timedelta(hours=1)).isoformat()+"Z"}
        self.assertEqual(self.client.post("/contests", json=event).status_code, 422)
        self.assertEqual(self.client.post("/contests", json=dict(event, mode="ranked")).status_code, 422)
        event["start"] = (now+timedelta(minutes=5)).isoformat()+"Z"
        self.assertEqual(self.client.post("/contests", json=event).status_code, 201)
        del event["mode"]
        self.assertEqual(self.client.post("/contests", json=event).status_code, 201)
        self.assertEqual(sorted(c["mode"] for c in self.client.get("/contests").json()), ["practice", "rated"])

    def schedule(self, mode="practice", start=-5, end=60, problems=None):
        """Schedule as admin, then act as a regular user again. Times are minutes from now."""
        now = utcnow()
        role, self.user.role = self.user.role, UserRole.ADMIN
        response = self.client.post("/contests", json={"title": mode, "mode": mode, "problems": problems or [self.pid],
            "start": (now+timedelta(minutes=start)).isoformat()+"Z", "end": (now+timedelta(minutes=end)).isoformat()+"Z"})
        self.user.role = role
        return response

    def move_contest(self, cid, start, end):
        from app.models import Contest
        row = self.db.get(Contest, UUID(cid))
        row.start_time, row.end_time = utcnow()+timedelta(minutes=start), utcnow()+timedelta(minutes=end)
        self.db.commit()

    @patch("app.worker.execute_submission.delay")
    @patch("app.worker.run_code_in_docker")
    def test_contest_grades_pinned_revision(self, runner, delay):
        from app.worker import execute_submission
        cid = self.schedule().json()["id"]
        problem = self.db.query(Problem).one()
        problem.description, problem.time_limit = "Edited statement", 9
        self.db.query(TestCase).filter_by(is_hidden=True).one().expected_output = "changed"
        self.db.commit()
        shown = self.client.get(f"/contests/{cid}/problems/{self.pid}").json()
        self.assertEqual((shown["description"], shown["assistance"]), ("Echo input", True))
        self.assertEqual([c["input_data"] for c in shown["test_cases"]], ["1"])
        runner.return_value = {"status": "Accepted", "results": []}
        body = {"code": "print(input())", "language": "python"}
        for contest_id, expected in ((cid, ["1", "2"]), (None, ["1", "changed"])):
            sid = self.client.post(self.path+"/submit", json=dict(body, contest_id=contest_id)).json()["submission_id"]
            with patch("app.worker.SessionLocal", self.factory):
                execute_submission.run(sid)
            self.assertEqual([c.expected_output for c in runner.call_args.args[2]], expected)
        self.assertEqual(runner.call_args.args[3], 9)

    @patch("app.worker.execute_preview.apply_async")
    @patch("app.worker.execute_submission.delay")
    def test_rated_contest_hides_problem_and_assistance(self, delay, preview):
        from app.models.problem import Difficulty
        spare = Problem(title="Public", description="d", difficulty=Difficulty.EASY,
                        test_cases=[TestCase(input_data="0", expected_output="0", is_hidden=False)])
        self.db.add(spare)
        self.db.commit()
        cid = self.schedule("rated", start=30, end=90).json()["id"]
        code = {"code": "print(input())", "language": "python"}
        blocked = [("get", self.path, None), ("get", self.path+"/comments", None),
                   ("post", self.path+"/comments", {"body": "answer"}), ("post", self.path+"/run", code),
                   ("post", self.path+"/submit", code)] + [
                   ("post", self.path+"/"+action, code) for action in ("mentor", "review", "debug", "explain", "complexity")]
        def check_blocked():
            for method, url, body in blocked:
                response = getattr(self.client, method)(url, **({"json": body} if body else {}))
                self.assertEqual(response.status_code, 404, url)
            self.assertEqual([p["id"] for p in self.client.post("/problems/catalog", json={}).json()["items"]], [str(spare.id)])
            self.assertEqual(self.client.get("/practice").json()["daily"]["id"], str(spare.id))
            self.assertNotIn(self.pid, [r["id"] for r in self.client.get("/recommendations/").json()])
        check_blocked()
        self.assertEqual(self.client.get(f"/contests/{cid}/problems/{self.pid}").status_code, 404)
        self.assertEqual(self.client.get("/contests").json()[0]["problems"], [])
        # Live: reachable only through the contest, with assistance off.
        self.move_contest(cid, -5, 60)
        check_blocked()
        shown = self.client.get(f"/contests/{cid}/problems/{self.pid}").json()
        self.assertEqual((shown["mode"], shown["assistance"]), ("rated", False))
        self.assertEqual(self.client.post(self.path+"/submit", json=dict(code, contest_id=cid)).status_code, 200)
        self.assertEqual(self.client.post(self.path+"/run", json=dict(code, contest_id=cid)).status_code, 202)
        self.assertIn("revision", preview.call_args.kwargs["kwargs"])
        self.user.role = UserRole.ADMIN
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.user.role = UserRole.USER
        # Finished: back in the public catalog.
        self.move_contest(cid, -90, -30)
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.assertEqual(self.client.post(self.path+"/submit", json=dict(code, contest_id=cid)).status_code, 409)

    def test_rated_contest_rules(self):
        other = Problem(title="Other", description="d", difficulty="EASY",
                        test_cases=[TestCase(input_data="0", expected_output="0")])
        player = User(email="player@example.com", username="player", password_hash="unused", role=UserRole.USER)
        self.db.add_all([other, player])
        self.db.flush()
        self.db.add(Submission(problem_id=UUID(self.pid), user_id=player.id, code="x", language="python",
                               status="COMPLETED", verdict="Accepted"))
        self.db.commit()
        self.assertEqual(self.schedule("rated", start=30).status_code, 422)
        self.assertEqual(self.schedule("practice").status_code, 201)
        self.assertEqual(self.schedule("rated", start=30, problems=[str(other.id)]).status_code, 201)
        self.assertEqual(self.schedule("rated", start=100, end=200, problems=[str(other.id)]).status_code, 422)
        from app.models import ContestProblem
        self.assertTrue(all(row.revision_id for row in self.db.query(ContestProblem)))

    def test_daily_challenge_is_stable(self):
        first = self.client.get("/practice").json()["daily"]["id"]
        for n in range(5):
            self.db.add(Problem(title=f"New {n}", description="d", difficulty="EASY",
                                test_cases=[TestCase(input_data="0", expected_output="0")]))
        self.db.commit()
        self.assertEqual(self.client.get("/practice").json()["daily"]["id"], first)
        self.db.get(Problem, UUID(first)).archived = True
        self.db.commit()
        replacement = self.client.get("/practice").json()["daily"]["id"]
        self.assertNotEqual(replacement, first)
        self.assertEqual(self.client.get("/practice").json()["daily"]["id"], replacement)

    def test_streak_counts_distinct_days(self):
        today = utcnow().replace(hour=12, minute=0)
        for days_ago in (0, 0, 1, 3):
            self.db.add(Submission(problem_id=UUID(self.pid), user_id=self.user.id, code="x", language="python",
                                   status="COMPLETED", verdict="Accepted", created_at=today-timedelta(days=days_ago)))
        self.db.commit()
        data = self.client.get("/practice").json()
        self.assertEqual(data["streak"], 2)
        self.assertTrue(data["daily"]["done"])

    def test_global_leaderboard_ties_share_rank(self):
        for name, solved in (("bea", 1), ("ana", 1), ("cy", 0)):
            user = User(email=name+"@example.com", username=name, password_hash="unused")
            self.db.add(user)
            self.db.flush()
            if solved:
                self.db.add(Submission(problem_id=UUID(self.pid), user_id=user.id, code="x", language="python",
                                       status="COMPLETED", verdict="Accepted"))
        self.db.commit()
        board = self.client.get("/leaderboard/").json()
        self.assertEqual([(r["username"], r["rank"]) for r in board], [("ana", 1), ("bea", 1)])

    @patch("app.api.interview.Groq")
    def test_interview(self, provider):
        from app.core.config import settings
        from uuid import UUID
        sub = Submission(user_id=self.user.id, problem_id=UUID(self.pid), language="python",
                         code="print(input())", status="COMPLETED", verdict="Accepted",
                         results=[{"status":"Accepted","expected":"private-test-data"}])
        self.db.add(sub)
        self.db.commit()
        request = {"submission_id":str(sub.id),"approach":"I read the input once."}
        with patch.object(settings, "GROQ_API_KEY", "mock"):
            response = self.client.post("/interview",json=request).json()
            self.assertEqual(response["passed"],1)
            self.assertEqual(response["kind"],"prompt")
            self.assertIn("not graded",response["mode"])
            provider.assert_not_called()
            request.update(question=response["text"],answer="Only one value is needed.",use_ai=True)
            from types import SimpleNamespace
            create = provider.return_value.chat.completions.create
            create.return_value.choices = [SimpleNamespace(message=SimpleNamespace(content="Good explanation"), finish_reason="stop")]
            feedback = self.client.post("/interview",json=request).json()
            self.assertEqual(feedback["text"],"Good explanation")
            self.assertEqual(feedback["kind"],"estimate")
            self.assertIn("not test evidence",feedback["mode"])
            self.assertNotIn("private-test-data",str(create.call_args))
            create.side_effect = RuntimeError("private failure")
            fallback = self.client.post("/interview",json=request).json()
            self.assertNotIn("private failure",str(fallback))
            self.assertEqual(fallback["kind"],"prompt")
            self.assertIn("did not respond",fallback["mode"])
        self.user = User(id=uuid4(),role=UserRole.USER)
        self.assertEqual(self.client.post("/interview",json=request).status_code,404)

    def test_registration_limits(self):
        for password in ["tiny", "x"*73]:
            data = {"username":"candidate","email":"test@example.com","password":password}
            self.assertEqual(self.client.post("/auth/register",json=data).status_code,422)
