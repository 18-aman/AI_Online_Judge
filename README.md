# AI Online Judge

A self-hosted platform for practising and competing in programming. Players solve problems in 13 languages, and their code is judged in isolated Docker containers. They can take part in practice or rated contests with live standings, practise mock interviews, and get hints from an AI coach. Admins write problems, import problem packages, rejudge past submissions and review contest results.

[![Platform checks](https://github.com/18-aman/AI_Online_Judge/actions/workflows/checks.yml/badge.svg)](https://github.com/18-aman/AI_Online_Judge/actions/workflows/checks.yml)

## Features

**Judging**
- 13 languages: Python, C, C++, Java, JavaScript, TypeScript, Go, Rust, Kotlin, C#, PHP, Ruby and Swift.
- Untrusted code runs in Docker with no network, a read-only filesystem, no capabilities, and time, memory, process and output limits.
- A submission's test cases share one runner container. The container is cleaned and checked between cases, which makes a 10-case submission about three times faster than starting a container per case.
- Function problems with typed signatures, or standalone programs that read standard input. Custom checkers are supported for problems with more than one correct answer.
- Every submission records the problem revision and runner image it was judged with, so verdicts can be replayed and rejudged without changing official results.

**Practice**
- Monaco editor with drafts saved per problem, run on samples or custom input, and submission history.
- An AI coach (Groq): graded hints at three levels, code review, complexity analysis, explanations and debugging.
- Mock interviews with a 15 to 60 minute timer, a follow-up question and feedback. A round survives a reload.
- Editorials and solve statistics, unlocked after solving.
- Recommendations: three unsolved problems at the right difficulty, each with a plain reason.
- Daily challenge, streaks, a skill radar and a discussion thread for each problem.

**Contests**
- Practice contests (unrated, with assistance) and rated contests (problems hidden until the end, Elo ratings).
- Standings update live through server-sent events.
- Results are finalised automatically. Corrections after a bad test replay every later rating in one audited transaction.
- Similarity review for admins, which produces leads for a person to check and never changes a verdict or rating.

**Operations**
- A queue backed by Celery and Redis, a dispatcher that recovers lost or interrupted submissions, and per-client rate limits.
- An admin performance dashboard, `/health` and `/ready` endpoints, and verified database backups.
- A problem package format and an importer that checks every reference solution against the real judge.

## Architecture

```
 Browser (React + Monaco)
        │  REST and server-sent events
        ▼
 FastAPI API ──── PostgreSQL (problems, revisions, submissions, contests, ratings)
        │
        └──── Redis ──── Celery worker ──── Docker runner containers (no network)
                 │
                 └──── Dispatcher: recovers submissions, finalises contests
```

| Layer | Technology |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Monaco Editor |
| API | Python 3.13, FastAPI, SQLAlchemy, Alembic, PyJWT |
| Judging | Celery, Redis, Docker |
| AI and ML | Groq API; XGBoost and scikit-learn for recommender evaluation |
| Tests | unittest, Playwright, axe-core, GitHub Actions |

## Quick start

Requirements: Docker Desktop (Linux containers), Python 3.13 and Node.js 22. The commands are for PowerShell on Windows; on macOS or Linux, use `backend/venv/bin/python` instead.

```powershell
python -m venv backend/venv
backend/venv/Scripts/python.exe -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
docker pull python:3.13-slim          # add the other runner images you need, see docs/judge.md
backend/venv/Scripts/python.exe deploy/local.py up --seed
```

Open http://127.0.0.1:18180 and register. The launcher starts PostgreSQL and Redis, applies migrations, builds the site and runs the API, worker and dispatcher. The first run creates private credentials in `deploy/.env.local`; keep that file with your database and out of Git. Press Ctrl+C to stop, then run `deploy/local.py stop` to stop the database services.

To add the 11 bundled problems, run `python import_problems.py ../problems --verify` from `backend/` while the services are running. To enable the AI features, set `GROQ_API_KEY` in `backend/.env` (see `backend/.env.example`) and restart.

This is a single-machine deployment that listens only on localhost. Keep it off the public internet.

## Development

```powershell
backend/venv/Scripts/python.exe deploy/local.py dev     # API with auto-reload on :8000, worker, dispatcher
npm.cmd run dev --prefix frontend                       # Vite dev server, in a second terminal
```

## Tests

| Suite | Command | Needs |
| --- | --- | --- |
| Backend unit tests | `python -m unittest -v` in `backend/` | nothing |
| Runner tests | `$env:JUDGE_DOCKER_TESTS="1"; python -m unittest test_judge.DockerTests` | Docker and runner images |
| Whole-stack check | `python check_stack.py` in `backend/` | Docker |
| Browser and accessibility tests | `npm run build:e2e; npm run e2e` in `frontend/` | Docker, Chromium |
| Hint quality | `python evaluate_hints.py --live` in `backend/` | `GROQ_API_KEY` |

The browser and stack tests use their own disposable containers and never touch your database. GitHub Actions runs the frontend build, unit tests, runner tests and browser tests on every push.

## Project layout

```
backend/
  app/api/          HTTP endpoints: auth, problems, practice, contests, interview, admin, live standings
  app/services/     judge, code generation, contests and ratings, recommender, AI coach, similarity
  app/models/       SQLAlchemy models
  app/worker.py     Celery worker; app/dispatch.py recovers submissions and finalises contests
  alembic/          database migrations
  *.py              tools: import_problems, evaluate_hints, evaluate_recommender, benchmark, check_stack
  test_*.py         unit and integration tests
frontend/
  src/pages/        catalog, editor, contests, leaderboard, profile, admin console
  e2e/              Playwright browser and accessibility tests
problems/           11 problem packages: statement, tests, reference solution, editorial
deploy/             local launcher, Docker Compose file, runner images, backup tool
docs/               detailed documentation
```

## Documentation

- [Judging and languages](docs/judge.md): sandboxing, limits, performance, language notes and benchmarks
- [Problems](docs/problems.md): packages, the importer, writing function problems, revisions and rejudging
- [Contests](docs/contests.md): modes, live standings, finalisation, ratings, corrections and similarity review
- [Learning features](docs/learning.md): AI coach, interviews, editorials, recommendations and their evaluation
- [Operations](docs/operations.md): configuration, monitoring, recovery, backups, rate limits and testing
