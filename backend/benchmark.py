"""Measure judging and contest costs on disposable containers. Never touches the project database.

Phase 4 asks for numbers before any change to worker concurrency or the sandbox lifecycle.
This reports:

  containers  start-up of one network-less runner container, the cost of each extra test
              case in a judged submission, and one C++ compile
  contests    provisional standings, finalization, final standings, the ratings table and a
              worst-case correction, on synthetic rated contests in a throwaway PostgreSQL

Usage (from backend/):  python benchmark.py [--players 300] [--contests 20] [--skip-docker]
Containers carry the label online-judge-bench=1 and are removed on exit.
"""
import argparse
import json
import os
import random
import secrets
import statistics
import time
import uuid
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import docker

from check_stack import start

LABEL = {"online-judge-bench": "1"}
HERE = Path(__file__).resolve().parent


def timed(fn, *args, **kwargs):
    began = time.perf_counter()
    value = fn(*args, **kwargs)
    return (time.perf_counter() - began) * 1000, value


def summary(samples):
    ordered = sorted(samples)
    return {"median_ms": round(statistics.median(ordered), 1), "max_ms": round(ordered[-1], 1), "n": len(ordered)}


def remove_leftovers(client):
    for container in client.containers.list(all=True, filters={"label": "online-judge-bench=1"}):
        container.remove(force=True, v=True)


def measure_containers(client, repeats):
    from app.languages import LANGUAGES
    from app.services.judge import run_code_in_docker

    python_image = LANGUAGES["python"]["image"]
    startup = []
    for _ in range(repeats):
        ms, _ = timed(client.containers.run, python_image, ["true"], network_disabled=True,
                      remove=True, labels=LABEL)
        startup.append(ms)

    def cases(n):
        return [SimpleNamespace(id=i, input_data=f"{i}\n", expected_output=str(i)) for i in range(n)]

    echo = "print(input())"
    one, ten = [], []
    for _ in range(repeats):
        ms, result = timed(run_code_in_docker, "python", echo, cases(1), 5)
        assert result["status"] == "Accepted", result
        one.append(ms)
        ms, result = timed(run_code_in_docker, "python", echo, cases(10), 5)
        assert result["status"] == "Accepted", result
        ten.append(ms)
    per_case = [(b - a) / 9 for a, b in zip(one, ten)]

    cpp = "#include <iostream>\nint main(){long long x;std::cin>>x;std::cout<<x;}\n"
    builds = []
    for _ in range(max(1, repeats // 2)):
        _, result = timed(run_code_in_docker, "cpp", cpp, cases(1), 5)
        assert result["status"] == "Accepted", result
        builds.append(result["metrics"]["build_ms"])
    return {"container_start": summary(startup), "python_1_case": summary(one),
            "python_10_cases": summary(ten), "python_per_extra_case": summary(per_case),
            "cpp_compile": summary(builds)}


def seed_contests(db, players, contests, attempts, rng):
    from app.models import Problem, Submission, User
    from app.models.contest import Contest, ContestProblem
    from app.services.revisions import capture

    problems = [p.id for p in db.query(Problem).order_by(Problem.id).limit(3)]
    assert len(problems) == 3, "sample problems were not seeded"
    users = [dict(id=uuid.uuid4(), username=f"bench{i}", email=f"bench{i}@bench.test",
                  password_hash="not-a-login", role="USER") for i in range(players)]
    db.bulk_insert_mappings(User, users)
    revisions = {pid: capture(db, pid) for pid in problems}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    events = []
    for n in range(contests):
        begin = now - timedelta(days=contests - n, hours=3)
        event = Contest(title=f"Bench {n}", start_time=begin, end_time=begin + timedelta(hours=2), mode="rated")
        event.problems = [ContestProblem(problem_id=pid, revision_id=revisions[pid]) for pid in problems]
        db.add(event)
        db.flush()
        rows = []
        for user in rng.sample(users, k=max(2, int(players * rng.uniform(0.6, 1.0)))):
            skill = rng.random()
            for _ in range(attempts):
                pid = rng.choice(problems)
                rows.append(dict(id=uuid.uuid4(), problem_id=pid, user_id=user["id"], contest_id=event.id,
                                 revision_id=revisions[pid], language="python", code="print(1)",
                                 status="COMPLETED", attempts=1,
                                 verdict="Accepted" if rng.random() < skill else "Wrong Answer",
                                 created_at=begin + timedelta(seconds=rng.randrange(7200))))
        db.bulk_insert_mappings(Submission, rows)
        events.append(event.id)
    db.commit()
    return events


def measure_contests(players, contests, attempts, seed):
    from app.api.practice import leaderboard, ratings_table
    from app.core.database import SessionLocal
    from app.models import Submission, User
    from app.services.contests import correct, entries, finalize, standings

    with SessionLocal() as db:
        events = seed_contests(db, players, contests, attempts, random.Random(seed))
        submissions = db.query(Submission).count()
    with SessionLocal() as db:
        from app.models.contest import Contest
        last = db.get(Contest, events[-1])
        provisional = [timed(lambda: standings(last, entries(db, last)))[0] for _ in range(5)]
    finals = []
    for cid in events:
        with SessionLocal() as db:
            ms, _ = timed(finalize, db, cid)
            db.commit()
            finals.append(ms)
    with SessionLocal() as db:
        board = [timed(leaderboard, events[-1], db)[0] for _ in range(5)]
        table = [timed(ratings_table, db)[0] for _ in range(5)]
        admin = db.query(User).first()
        ms, _ = timed(correct, db, events[0], admin, "Benchmark: replay every later rated contest.")
        db.rollback()
    return {"submissions": submissions, "provisional_standings": summary(provisional),
            "finalize_first": round(finals[0], 1), "finalize_last": round(finals[-1], 1),
            "finalize": summary(finals), "final_standings": summary(board), "ratings_table": summary(table),
            "correction_replaying_all": round(ms, 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--players", type=int, default=300)
    parser.add_argument("--contests", type=int, default=20)
    parser.add_argument("--attempts", type=int, default=6, help="submissions per participating player")
    parser.add_argument("--repeats", type=int, default=6, help="samples per container measurement")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--skip-docker", action="store_true", help="skip runner container measurements")
    parser.add_argument("--json", help="also write the results to this file")
    args = parser.parse_args()

    with ExitStack() as stack:
        client = docker.from_env()
        stack.callback(client.close)
        remove_leftovers(client)
        stack.callback(remove_leftovers, client)
        password = secrets.token_hex(16)
        pg = start(client, stack, "postgres:15", "5432/tcp", labels=LABEL, environment={"POSTGRES_PASSWORD": password})
        os.environ.update(POSTGRES_USER="postgres", POSTGRES_DB="postgres", POSTGRES_SERVER="127.0.0.1",
                          POSTGRES_PASSWORD=password, POSTGRES_PORT=pg, SECRET_KEY=secrets.token_hex(32),
                          REDIS_URL="redis://127.0.0.1:9/0", GROQ_API_KEY="", RATE_LIMITS="false")
        from alembic import command
        from alembic.config import Config
        from app.core.database import engine
        from sample_problems import seed
        for i in range(60):
            try:
                with engine.connect():
                    break
            except Exception:
                if i == 59:
                    raise
                time.sleep(1)
        command.upgrade(Config(str(HERE / "alembic.ini")), "head")
        seed()

        results = {"settings": vars(args)}
        if not args.skip_docker:
            print("Measuring runner containers...", flush=True)
            results["containers"] = measure_containers(client, args.repeats)
        print(f"Measuring {args.contests} rated contests with up to {args.players} players...", flush=True)
        results["contests"] = measure_contests(args.players, args.contests, args.attempts, args.seed)

    print(json.dumps(results, indent=2))
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
