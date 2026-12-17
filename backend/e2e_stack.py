"""Disposable stack for the browser tests (frontend/e2e). Never touches the project database.

Starts labelled PostgreSQL and Redis containers on loopback ports, migrates, seeds the sample
problems plus two throwaway accounts, runs a worker and a fast dispatcher loop, and serves the
built frontend (vite build --mode e2e) with the API on http://127.0.0.1:18182 until stopped.
Containers from an earlier run that was killed are removed first; Playwright's global teardown
removes this run's containers too.
"""
import os
import secrets
import time
from contextlib import ExitStack
from threading import Event, Thread

import docker
import uvicorn

from check_stack import start

PORT = 18182
LABEL = {"online-judge-e2e": "1"}
ACCOUNTS = [("admin@e2e.test", "e2e-admin", "E2e-admin-pass1", "ADMIN"),
            ("player@e2e.test", "e2e-player", "E2e-player-pass1", "USER")]


def remove_leftovers(client):
    for container in client.containers.list(all=True, filters={"label": "online-judge-e2e=1"}):
        container.remove(force=True, v=True)


def main():
    with ExitStack() as stack:
        client = docker.from_env()
        stack.callback(client.close)
        remove_leftovers(client)
        password = secrets.token_hex(16)
        pg = start(client, stack, "postgres:15", "5432/tcp", labels=LABEL, environment={"POSTGRES_PASSWORD": password})
        redis = start(client, stack, "redis:7", "6379/tcp", labels=LABEL)
        os.environ.update(POSTGRES_USER="postgres", POSTGRES_DB="postgres", POSTGRES_SERVER="127.0.0.1",
                          POSTGRES_PASSWORD=password, POSTGRES_PORT=pg, SECRET_KEY=secrets.token_hex(32),
                          REDIS_URL=f"redis://127.0.0.1:{redis}/0", GROQ_API_KEY="", RATE_LIMITS="false")
        from alembic import command
        from alembic.config import Config
        from celery.contrib.testing.worker import start_worker
        from app.core.database import SessionLocal, engine
        from app.core.security import get_password_hash
        from app.dispatch import recover_due
        from app.models import User
        from app.models.user import UserRole
        from app.services.contests import finalize_due
        from app.site import site
        from app.worker import celery_app
        from sample_problems import seed
        for i in range(60):
            try:
                with engine.connect():
                    break
            except Exception:
                if i == 59:
                    raise
                time.sleep(1)
        command.upgrade(Config("alembic.ini"), "head")
        seed()
        with SessionLocal() as db:
            for email, username, secret, role in ACCOUNTS:
                db.add(User(email=email, username=username, password_hash=get_password_hash(secret), role=UserRole(role)))
            db.commit()
        stop = Event()

        def dispatcher():
            while not stop.wait(2):
                try:
                    recover_due()
                    finalize_due(SessionLocal)
                except Exception:
                    pass
        Thread(target=dispatcher, daemon=True).start()
        stack.callback(stop.set)
        with start_worker(celery_app, pool="threads", concurrency=2, perform_ping_check=False, shutdown_timeout=30):
            server = uvicorn.Server(uvicorn.Config(site, host="127.0.0.1", port=PORT, log_level="warning"))
            print(f"E2E stack on http://127.0.0.1:{PORT}", flush=True)
            server.run()


if __name__ == "__main__":
    main()
