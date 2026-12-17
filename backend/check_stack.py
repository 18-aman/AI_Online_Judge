"""Opt-in isolated stack check. Uses disposable Docker containers, never the project's database."""
import os
import secrets
import time
from contextlib import ExitStack

import docker


def start(client, stack, image, port, **kwargs):
    container = client.containers.run(image, detach=True, ports={port: ("127.0.0.1", None)}, **kwargs)
    stack.callback(container.remove, force=True, v=True)
    container.reload()
    return container.attrs["NetworkSettings"]["Ports"][port][0]["HostPort"]


def check(languages=None):
    with ExitStack() as stack:
        client = docker.from_env()
        stack.callback(client.close)
        password = secrets.token_hex(16)
        pg = start(client, stack, "postgres:15", "5432/tcp", environment={"POSTGRES_PASSWORD": password})
        redis = start(client, stack, "redis:7", "6379/tcp")
        os.environ.update(POSTGRES_USER="postgres", POSTGRES_DB="postgres", POSTGRES_SERVER="127.0.0.1",
                          POSTGRES_PASSWORD=password, POSTGRES_PORT=pg, SECRET_KEY=secrets.token_hex(32),
                          REDIS_URL=f"redis://127.0.0.1:{redis}/0", GROQ_API_KEY="")
        from alembic import command
        from alembic.config import Config
        from app.core.database import engine, SessionLocal
        from app.main import app
        from app.models import Problem, TestCase
        from app.worker import celery_app
        from celery.contrib.testing.worker import start_worker
        from fastapi.testclient import TestClient
        for i in range(60):
            try:
                with engine.connect():
                    break
            except Exception:
                if i == 59:
                    raise
                time.sleep(1)
        command.upgrade(Config("alembic.ini"), "head")
        with SessionLocal() as db:
            p = Problem(title="Echo", description="Return input", difficulty="EASY", time_limit=5,
                        test_cases=[TestCase(input_data="1", expected_output="1", is_hidden=False),
                                    TestCase(input_data="secret", expected_output="secret", is_hidden=True)])
            db.add(p)
            db.commit()
            path = f"/problems/{p.id}"
        with start_worker(celery_app, pool="threads", concurrency=2, without_heartbeat=False, perform_ping_check=False, shutdown_timeout=30), TestClient(app) as api:
            user = {"email":"stack@example.com", "username":"demo", "password":"example-only"}
            api.post("/auth/register", json=user).raise_for_status()
            login = api.post("/auth/login", data={"username":user["email"], "password":user["password"]})
            api.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            assert "secret" not in api.get(path).raise_for_status().text
            programs = {
                "python": "print(input())",
                "cpp": "#include <iostream>\nint main(){std::cout << std::cin.rdbuf();}",
                "java": "public class Main {public static void main(String[] args) throws Exception {System.in.transferTo(System.out);}}",
                "php": "<?php echo stream_get_contents(STDIN);",
                "ruby": "print STDIN.read",
                "csharp": "using System; Console.Write(Console.In.ReadToEnd());",
                "swift": "while let line = readLine() { print(line) }",
                "typescript": "import {readFileSync} from 'node:fs'; process.stdout.write(readFileSync(0));",
                "kotlin": "fun main() { println(readln()) }",
                "go": 'package main\nimport ("io"; "os")\nfunc main(){io.Copy(os.Stdout,os.Stdin)}',
                "rust": 'fn main(){std::io::copy(&mut std::io::stdin(), &mut std::io::stdout()).unwrap();}',
                "c": "#include <stdio.h>\nint main(void){int c;while((c=getchar())!=EOF) putchar(c);}",
                "javascript": "process.stdout.write(require('node:fs').readFileSync(0));",
            }
            from app.languages import LANGUAGES
            assert programs.keys() == LANGUAGES.keys(), "Missing language in integration tests"
            selected = list(dict.fromkeys(languages or programs))
            for language, action in ((lang, mode) for lang in selected for mode in ("run", "submit")):
                print(f"Checking {language} {action}", flush=True)
                body = {"code":programs[language], "language":language, "custom_input":"demo"}
                job = api.post(path+"/"+action, json=body).raise_for_status().json()
                url = "/problems/runs/"+job["run_id"] if action=="run" else "/problems/submissions/"+job["submission_id"]
                for _ in range(120):
                    time.sleep(1)
                    result = api.get(url).raise_for_status().json()
                    if result["status"] not in ("PENDING","RUNNING"):
                        break
                if action == "run":
                    assert result["status"] == "Executed" and result["results"][0]["output"] == "demo", result
                else:
                    assert result["verdict"] == "Accepted" and "secret" not in str(result), result
            page = api.post("/problems/catalog", json={"status":"SOLVED"}).raise_for_status().json()
            assert page["total"] == 1 and page["items"][0]["title"] == "Echo"
            assert api.get("/problems/catalog/overview").json()["counts"]["EASY"]["solved"] == 1
            assert len(api.get(path+"/history").json()) == len(selected)
            if "cpp" in selected:
                from threading import Barrier
                from unittest.mock import patch
                from app.services.judge import run_code_in_docker
                # Both real tasks must claim different rows before either can finish.
                gate = Barrier(2, timeout=20)
                states = []

                def concurrent(*args, **kwargs):
                    gate.wait()
                    graded = run_code_in_docker(*args, **kwargs)
                    states.append(graded["metrics"]["cache"])
                    return graded

                body = {"language": "cpp", "code": programs["cpp"] + "\n// simultaneous"}
                with patch("app.worker.run_code_in_docker", concurrent):
                    ids = [api.post(path+"/submit", json=body).raise_for_status().json()["submission_id"]
                           for _ in range(2)]
                    assert ids[0] != ids[1]
                    for _ in range(120):
                        time.sleep(1)
                        jobs = [api.get("/problems/submissions/"+sid).raise_for_status().json() for sid in ids]
                        if all(job["status"] in ("COMPLETED", "FAILED") for job in jobs):
                            break
                    assert all(job["verdict"] == "Accepted" for job in jobs), jobs
                    assert sorted(states) == ["hit", "miss"], states
                    print("Concurrent submissions passed with one compilation")
            assert api.get("/admin/performance").status_code == 403
            from app.models.user import User, UserRole
            with SessionLocal.begin() as db:
                db.query(User).filter_by(email=user["email"]).one().role = UserRole.ADMIN
            stats = api.get("/admin/performance").raise_for_status().json()
            assert stats["redis"] and stats["worker"] and stats["queue"] == 0, stats
            assert stats["recent"]["count"] >= 2 and stats["recent"]["wait_p95"] is not None, stats
            assert "secret" not in str(stats) and user["email"] not in str(stats)
            print("Monitor verified", stats["worker"], stats["recent"]["count"])
            if "python" in selected:
                rows = api.get("/admin/submissions").raise_for_status().json()
                original = next(r for r in rows if r["language"] == "python")
                assert original["version"] == 1 and original["runner"]["image"].startswith("sha256:")
                with SessionLocal.begin() as db:
                    db.query(TestCase).filter_by(is_hidden=True).one().expected_output = "changed"
                route = "/admin/submissions/" + original["id"]
                for mode, expected, version in [("original", "Accepted", 1), ("current", "Wrong Answer", 2)]:
                    rid = api.post(route+"/rejudge", json={"mode":mode}).raise_for_status().json()["id"]
                    for _ in range(60):
                        time.sleep(1)
                        runs = api.get(route+"/rejudges").raise_for_status().json()
                        comparison = next(r for r in runs if r["id"] == rid)
                        if comparison["status"] not in ("PENDING","RUNNING"):
                            break
                    assert comparison["verdict"] == expected and comparison["version"] == version, comparison
                    assert "secret" not in str(runs)
                history = api.get(path+"/history").raise_for_status().json()
                assert len(history) == len(rows)
                assert next(r for r in history if r["id"] == original["id"])["verdict"] == "Accepted"
                print("Historical and current grading verified without changing the official result")
            print("Stack check passed")


if __name__ == "__main__":
    import argparse
    from app.languages import LANGUAGES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--languages", nargs="+", choices=sorted(LANGUAGES))
    check(parser.parse_args().languages)
