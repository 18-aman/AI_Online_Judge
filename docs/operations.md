# Operations

## Configuration

`deploy/local.py` runs everything on one computer:

| Action | What it does |
| --- | --- |
| `up` | Builds the site and serves it with the API, worker and dispatcher on http://127.0.0.1:18180 |
| `dev` | Runs the API with auto-reload on port 8000, for the Vite dev server |
| `stop` | Stops PostgreSQL and Redis. Data volumes are kept. |
| `status` | Prints queue and worker health |
| `check` | Validates the configuration |

Add `--seed` to `up` or `dev` to put three example problems into an empty database.

The first run generates `SECRET_KEY` and the database and Redis passwords into `deploy/.env.local`. Keep that file with your database: a new password file can't sign in to an existing database. PostgreSQL listens on 55435, Redis on 16380 and the site on 18180, all on localhost only. If Windows reserves the Redis port, set `JUDGE_REDIS_PORT` in `deploy/.env.local`.

`backend/.env.example` lists the remaining settings. The main one is `GROQ_API_KEY`, which enables the AI features.

## Rate limits

Requests are limited per client IP per minute, and request bodies are limited to 2 MB.

| Requests | Shared limit per minute |
| --- | --- |
| Sign-in and registration | 15 |
| Run and Submit | 20 |
| AI actions | 10 |
| Comments | 8 |
| Test generation | 4 |

## Monitoring

**Admin › Performance** refreshes every five seconds while it's open. It covers the latest 500 completed gradings within the last 15 minutes:

- queue wait and grading time
- cache use
- reserved memory
- per-minute throughput

A worker heartbeat missing for 15 seconds, or a dispatcher heartbeat missing for 35 seconds, marks that service offline. The monitor stores only timing and operational fields; it never stores code or test data.

`GET /health` reports that the API process is answering. `GET /ready` returns 503 until PostgreSQL, Redis, a worker and the dispatcher are all available, with one flag for each. For a read-only summary from the command line, run `deploy/local.py status`.

## Recovery

The dispatcher (`python -m app.dispatch`, started by the launcher) checks every ten seconds for submissions that were never delivered and for expired worker leases:

- Queued submissions can be republished after two minutes.
- A worker renews its five-minute lease between cases on long runs.
- A stale worker can't overwrite a newer verdict.
- Infrastructure errors allow up to three attempts.

To recover after a crash:

1. Start PostgreSQL and Redis.
2. Run `python -m alembic upgrade head`.
3. Start the API, worker and dispatcher.

The dispatcher then republishes queued submissions, reclaims expired leases and finalises any contest whose judging is complete. Before upgrading, stop older workers and let the queue drain.

## Backups

Back up the database from its running container, and prove that the backup restores before relying on it:

```powershell
python deploy/backup.py backup --container online-judge-local-db-1 --out judge.dump
python deploy/backup.py verify judge.dump --compare online-judge-local-db-1
```

`backup` only reads from the database, using pg_dump. `verify` restores the dump into a disposable `postgres:15` container with no network. It prints row counts for problem revisions, submissions, rejudges, contest results, the rating ledger and the audit log, and with `--compare` checks them against the live database. Pass `--user` and `--db` if your database isn't `judge`/`judge`.

Keep backups outside the repository and out of synced folders, alongside `deploy/.env.local`.

## Testing

| Command (from `backend/` unless noted) | What it checks |
| --- | --- |
| `python -m unittest -v` | API, judge logic, contests, ratings, importer, live standings and hint grading, without Docker |
| `JUDGE_DOCKER_TESTS=1 python -m unittest test_contract test_judge.DockerTests` | Every language and the sandbox, in real containers |
| `python check_stack.py [--languages cpp ...]` | Migrations, authentication, previews and submissions on disposable containers |
| `python preview_test.py` | A temporary copy of the site under load: 120 reads across six clients, concurrent runs and quotas |
| `npm run build:e2e` then `npm run e2e` (in `frontend/`) | Playwright browser flows and accessibility checks |

The browser tests start `backend/e2e_stack.py`, which uses its own PostgreSQL and Redis containers (label `online-judge-e2e`) and serves the site on port 18182. They need `postgres:15`, `redis:7` and `python:3.13-slim`, and `E2E_PYTHON` set to the backend's Python interpreter.

The suite covers:

- signing in
- running and submitting
- drafts and interviews surviving a reload
- practice and rated contests, including live standings
- an expired session returning to sign-in
- admin-only access

`e2e/a11y.spec.ts` scans every page, problem panel and admin tab with axe-core, and fails on serious or critical WCAG 2.1 A/AA problems. It also checks keyboard-only use, and that pages fit a 375-pixel-wide screen.

GitHub Actions (`.github/workflows/checks.yml`) runs the frontend build, unit tests, migration check, runner tests and browser tests on every push. Failures appear as annotations on the run.

## Known dependency advisory

`npm audit` reports dompurify advisories GHSA-qm7q-q8h9-jg8q and GHSA-hrxw-jjj6-2g2j through monaco-editor 0.58.0, the latest release. Both concern dompurify's `SAFE_FOR_TEMPLATES` option, and they don't apply here:

- Monaco bundles its own copy of dompurify, which the site serves from `/monaco/vs`.
- Monaco never enables that option.

An npm `overrides` entry would only hide the report, because the served files would stay the same. Upgrade Monaco when a release ships dompurify 3.5 or later; `npm audit fix --force` would instead downgrade Monaco to 0.53.

## Public deployment

This is a single-machine deployment for local use. Before exposing it to the internet, it needs:

- dedicated, isolated machines for running code
- TLS
- independent monitoring
- capacity testing
