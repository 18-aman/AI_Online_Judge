"""Run the judge on this computer only.

  up      build the frontend and serve it with the API, worker and dispatcher on port 18180
  dev     the same services for development: API with auto-reload on port 8000, for
          `npm run dev` in frontend/ (no build, CORS open to the Vite dev server)
  stop    stop PostgreSQL and Redis; status prints queue and worker health; check validates
Both up and dev use deploy/compose.yaml and the secrets generated in deploy/.env.local,
so backend/.env needs no database settings.
"""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time

from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
ENV = HERE / ".env.local"
COMPOSE = ["docker", "compose", "--env-file", str(ENV), "-f", str(HERE/"compose.yaml")]


def prepare():
    if not ENV.exists():
        with ENV.open("x", encoding="utf8") as stream:
            for name in ("SECRET_KEY", "POSTGRES_PASSWORD", "CACHE_PASSWORD"):
                stream.write(f"{name}={secrets.token_hex(32)}\n")
            stream.write("GROQ_API_KEY=\n")
        ENV.chmod(0o600)
    settings = dotenv_values(ENV)
    for key, default, low, high in (("JUDGE_THREADS", 2, 1, 8), ("JUDGE_CACHE_MB", 64, 0, 512),
                                    ("JUDGE_MEMORY_MB", 2048, 2048, 16384)):
        value = int(os.getenv(key) or settings.get(key) or default)
        if not low <= value <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
        os.environ[key] = str(value)
    redis_port = int(os.getenv("JUDGE_REDIS_PORT") or settings.get("JUDGE_REDIS_PORT") or "16380")
    if not 1 <= redis_port <= 65535:
        raise ValueError("JUDGE_REDIS_PORT must be between 1 and 65535")
    os.environ["JUDGE_REDIS_PORT"] = str(redis_port)
    if any(len(settings.get(k) or "") < 32 for k in ("SECRET_KEY","POSTGRES_PASSWORD","CACHE_PASSWORD")):
        raise RuntimeError("Local secrets missing or too short")
    os.environ.update(POSTGRES_USER="judge", POSTGRES_DB="judge", POSTGRES_PORT="55435",
                      POSTGRES_SERVER="127.0.0.1", POSTGRES_PASSWORD=settings["POSTGRES_PASSWORD"],
                      CACHE_PASSWORD=settings["CACHE_PASSWORD"], SECRET_KEY=settings["SECRET_KEY"],
                      REDIS_URL=f"redis://:{settings['CACHE_PASSWORD']}@127.0.0.1:{redis_port}/0",
                      HARDENED="true")
    # An empty deployment setting must not mask backend/.env in the API process.
    if settings.get("GROQ_API_KEY"):
        os.environ["GROQ_API_KEY"] = settings["GROQ_API_KEY"]
    elif not os.environ.get("GROQ_API_KEY"):
        os.environ.pop("GROQ_API_KEY", None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["up","dev","stop","check","status"])
    parser.add_argument("--seed", action="store_true", help="Add three example problems to an empty database")
    parser.add_argument("--skip-build", action="store_true", help="Reuse an existing build made with VITE_API_URL=/api")
    args = parser.parse_args()
    if args.action in ("stop", "status") and not ENV.exists():
        raise SystemExit("No local deployment settings")
    prepare()
    if args.action == "status":
        import json
        sys.path.insert(0, str(BACKEND))
        from app.core.database import SessionLocal
        from app.services.monitor import snapshot
        with SessionLocal() as db:
            print(json.dumps(snapshot(db), default=str, indent=2))
        return
    if args.action == "stop":
        subprocess.run(COMPOSE+["stop"], check=True)
        return
    subprocess.run(COMPOSE+["config","--quiet"], check=True)
    if args.action == "check":
        return
    if args.action == "dev":
        # Development: allow the Vite origin and API docs; keep rate limits off.
        os.environ["HARDENED"] = "false"
        services(args.seed)
        run([["uvicorn","app.main:app","--host","127.0.0.1","--port","8000","--reload"]])
        return
    if not args.skip_build:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise RuntimeError("Install Node and npm before building")
        # Keep server secrets out of the frontend build environment.
        env = {k:v for k,v in os.environ.items() if k not in ("GROQ_API_KEY","CACHE_PASSWORD","SECRET_KEY","REDIS_URL","POSTGRES_PASSWORD")}
        subprocess.run([npm,"run","build"],cwd=FRONTEND,env=dict(env,VITE_API_URL="/api"),check=True)
    if not (FRONTEND/"dist"/"monaco"/"vs"/"loader.js").is_file():
        raise RuntimeError("Missing frontend build or local editor")
    services(args.seed)
    run([["uvicorn","app.site:site","--host","127.0.0.1","--port","18180","--no-proxy-headers"]])


def services(seed):
    """Start PostgreSQL and Redis, then apply migrations (and optionally seed)."""
    subprocess.run(COMPOSE+["up","-d","--wait"],check=True)
    subprocess.run([sys.executable,"-m","alembic","upgrade","head"],cwd=BACKEND,check=True)
    if seed:
        subprocess.run([sys.executable,"-c","from sample_problems import seed; seed()"],cwd=BACKEND,check=True)


def run(servers):
    """Run the dispatcher, worker and the given servers until one exits or Ctrl+C."""
    children=[]
    try:
        for cmd in (["app.dispatch"],
                    ["celery","-A","app.worker.celery_app","worker","--pool=threads",
                     "--concurrency", os.environ["JUDGE_THREADS"], "--loglevel=warning"], *servers):
            children.append(subprocess.Popen([sys.executable,"-m",*cmd],cwd=BACKEND))
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise SystemExit("A service exited. Check its log above.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__=="__main__":
    main()
