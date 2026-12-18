# 🚀 AI-Powered Online Judge (LeetCode Clone)

## Run the local deployment

The local launcher uses dedicated PostgreSQL and Redis volumes and only listens on loopback. It does not migrate an existing development database. From the repository root in PowerShell, with Docker Desktop running Linux containers, Python 3.13 and Node 22 installed, use the following commands. Skip environment creation and installation when dependencies are already installed.

```powershell
python -m venv backend/venv
backend/venv/Scripts/python.exe -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
docker pull python:3.13-slim
docker pull gcc:16.2.0
docker pull php:8.4-cli-bookworm
docker pull ruby:3.4-slim-bookworm
docker pull mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim
docker pull swift:6.1-jammy
docker pull eclipse-temurin:17-jdk-jammy
docker pull node:22-bookworm-slim
docker pull rust:1.92-slim-bookworm
Get-Content -Raw deploy/go.Dockerfile | docker build -t online-judge-go:1.25 -
Get-Content -Raw deploy/typescript.Dockerfile | docker build -t online-judge-typescript:5.9.3 -
Get-Content -Raw deploy/kotlin.Dockerfile | docker build -t online-judge-kotlin:2.2.21 -
backend/venv/Scripts/python.exe deploy/local.py up --seed
```

Open [the local judge](http://127.0.0.1:18180) and register. The optional `--seed` flag adds three examples only to an empty problem catalog. The launcher builds the site with `VITE_API_URL=/api`, applies migrations and starts the API, a recovery process and a Celery worker with two execution threads. Use Ctrl+C in the launch terminal and then `backend/venv/Scripts/python.exe deploy/local.py stop` to stop the database services. Volumes persist. Do not run a separate Vite build into the same dist directory while serving the site.

The launcher creates private credentials in `deploy/.env.local`. Keep this file out of Git and shared folders and retain it with your database. A new password file cannot sign in to a previously initialized database. PostgreSQL uses 55435, Redis uses 16380 and HTTP uses 18180. If Windows reserves the Redis port, set `JUDGE_REDIS_PORT` in `deploy/.env.local` to a free port before launching.

### Interview practice

Open a practice problem, select Interview and choose 15, 30, 45 or 60 minutes. Write your plan, submit a solution and return to the panel for a follow-up question and feedback. A round is saved on the server as you type: reloading the page or coming back later restores the plan, timer, question, answer and feedback. Starting a new round closes the earlier one for that problem. The timer allows overtime. The panel separates what the judge measured (verdict and tests passed) from feedback on your reasoning. Offline, the follow-up and feedback are fixed practice prompts chosen from the verdict: your written answer is not graded. With AI enabled, reasoning feedback is labelled as an estimate, never as test evidence. To enable AI, set `GROQ_API_KEY` in `backend/.env` and restart the launcher. A nonempty key in `deploy/.env.local` takes priority, followed by the process environment. Checking the interview AI option sends the problem title, verdict, code excerpt and responses to Groq. The separate Coach tools also use Groq and send the problem statement, limits, your code and, for hints, reviews and debugging, your latest practice verdict. Hidden tests are excluded. When the coach is not configured, the provider fails, or it returns an empty answer, the editor shows "Coach unavailable" instead of a hint; answers cut short by the length limit say so.

### Deployment checks

Run `backend/venv/Scripts/python.exe deploy/local.py check` to validate the configuration. For the isolated test below, build the site with the same API prefix and have Docker images postgres:15 and redis:7 available.

```powershell
$env:VITE_API_URL = "/api"
npm.cmd run build --prefix frontend
Set-Location backend
venv/Scripts/python.exe preview_test.py
```

The preview uses temporary containers and a disposable account on port 18181. It runs 120 reads across six clients, four concurrent custom runs on one worker and a quota check. It shuts down after 20 minutes, or create the file `backend/venv/preview.stop` from the repository root to end it early. Do not enter personal data. The preview has no durable storage.

The local deployment uses a two-megabyte body limit and Redis quotas per client IP per minute. Login and registration share 15 requests, Run and Submit share 20, AI actions share 10, comments allow 8 and test generation allows 4. This is a single-machine deployment. Keep it off the public internet. Use dedicated isolated execution infrastructure, TLS, independent monitoring and capacity testing before considering public access.


An advanced, distributed code execution platform and competitive programming judge featuring real-time AI mentoring and Machine Learning-driven problem recommendations.

## ✨ Key Features

* **Distributed Execution Engine**: Securely runs untrusted user code (C17, C++17, Java 17, Python, JavaScript, Go, Rust, TypeScript, Kotlin, C#, PHP, Ruby, Swift) in isolated, ephemeral Docker containers to enforce strict Time Limit (TLE) and Memory Limit constraints.
* **Asynchronous Task Queue**: Utilizes **Celery** and **Redis** as a message broker to handle high-volume concurrent code submissions without blocking the main API.
* **AI Code Mentor (Groq LLM)**: Analyzes user submissions to provide real-time architectural feedback, Big-O complexity analysis, and automated code reviews.
* **Practice recommendations**: Three unsolved problems the player will probably, but not certainly, solve, each with a plain reason such as "Practice arrays after an unfinished problem." See *Recommendations and their evaluation*.
* **Dynamic Admin Pipeline**: Complete administrative dashboard for creating problems, writing strict metadata schemas, and dynamically generating massive test-case outputs against optimal reference solutions.

## Technology stack

* **Frontend**: React, TypeScript, Vite, Tailwind CSS, Monaco Editor
* **Backend**: Python, FastAPI, SQLAlchemy, PostgreSQL
* **Execution & Async**: Docker, Celery, Redis
* **AI / ML**: Groq API (LLM), scikit-learn and XGBoost for recommender evaluation

## Development setup

You need **Docker Desktop**, **Node.js** and **Python 3.13**.

```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\activate | Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
cd ../deploy
python local.py dev --seed      # --seed adds three example problems to an empty database
```

`local.py dev` starts PostgreSQL and Redis from `deploy/compose.yaml`, applies migrations, and runs the API with auto-reload on http://127.0.0.1:8000, together with the worker and dispatcher. It uses the same database and generated secrets as `local.py up`, so `backend/.env` needs no database settings. In a second terminal, start the frontend:

```bash
cd frontend
npm install
npm run dev
```

The frontend calls http://localhost:8000 by default. Set `VITE_API_URL` in `frontend/.env.local` to change it. Press Ctrl+C to stop the services, and run `python local.py stop` to stop PostgreSQL and Redis. Earlier versions used a root `docker-compose.yml` on port 5433. It has been removed, and `backend/.env.example` describes the settings that remain.

## 🔒 Environment Variables
Set a private `SECRET_KEY` shared by API processes. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Without one, development sessions expire on process restart. Configure `GROQ_API_KEY` to enable AI features. The worker uses `REDIS_URL`.

## Judge checks

Run `python check_stack.py` from the backend directory to exercise Run and Submit for every registered language against temporary PostgreSQL and Redis containers. To target a subset, use `python check_stack.py --languages php ruby csharp swift`. Both commands require the corresponding local judge images.


From the backend directory with the virtual environment active, run `python -m unittest -v` for unit tests. For container tests, start Docker Desktop with Linux containers. Pull the images below to avoid first-run delays. In PowerShell run

```powershell
docker pull python:3.13-slim
docker pull gcc:16.2.0
docker pull php:8.4-cli-bookworm
docker pull ruby:3.4-slim-bookworm
docker pull mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim
docker pull swift:6.1-jammy
docker pull eclipse-temurin:17-jdk-jammy
docker pull node:22-bookworm-slim
docker pull rust:1.92-slim-bookworm
Get-Content -Raw ../deploy/go.Dockerfile | docker build -t online-judge-go:1.25 -
Get-Content -Raw ../deploy/typescript.Dockerfile | docker build -t online-judge-typescript:5.9.3 -
Get-Content -Raw ../deploy/kotlin.Dockerfile | docker build -t online-judge-kotlin:2.2.21 -
$env:JUDGE_DOCKER_TESTS = "1"
python -m unittest -v
```

The runner requires a local Docker daemon with access to the temporary directory. Each test runs separately. Compilation uses a 20-second, 512 MiB budget. Each output stream is limited to 64 KiB. Checker modules must define `check(input_data, user_output)` returning a boolean. Keep execution hosts isolated from sensitive workloads. This local configuration still needs deployment-level quotas and monitoring before public use.

### Known dependency advisory

`npm audit` reports dompurify advisories GHSA-qm7q-q8h9-jg8q and GHSA-hrxw-jjj6-2g2j through monaco-editor 0.58.0, the latest release. Both concern dompurify's `SAFE_FOR_TEMPLATES` option. Monaco bundles its own copy of dompurify inside its build, which the site serves from `/monaco/vs`, and never enables that option, so the advisories do not apply here. An npm `overrides` entry would only silence the report, because the served files would not change. Upgrade Monaco when a release ships dompurify 3.5 or later; `npm audit fix --force` would instead downgrade Monaco to 0.53.

### Browser tests

Playwright drives Chromium through the main flows: sign-in, running examples, submitting right and wrong answers, drafts surviving a reload, a practice contest from entry to final standings, a rated contest hiding its problem and turning off assistance, an expired session returning to sign-in, admin-only access, live contest standings and an interview round surviving a reload. `e2e/a11y.spec.ts` scans every page, problem panel and admin tab with axe-core and fails on serious or critical WCAG 2.1 A/AA violations; it leaves out Monaco, which has its own accessibility mode. It also signs in and opens a problem using only the keyboard, and checks that the catalog and problem page fit a 375-pixel-wide screen. The tests start `backend/e2e_stack.py`, which uses its own disposable PostgreSQL and Redis containers (label `online-judge-e2e`), a worker and the built site on port 18182, so they never touch your database. Docker images `postgres:15`, `redis:7` and `python:3.13-slim` must be available.

```powershell
Set-Location frontend
npx playwright install chromium      # once
npm run build:e2e
$env:E2E_PYTHON = "venv\Scripts\python.exe"   # relative to backend/
npm run e2e
```

CI runs the same suite in the `browser` job and uploads the Playwright report when a test fails.

## Practice workspace and contests

Apply migrations with `python -m alembic upgrade head` in the backend directory before restarting the API and worker. Both Run and Submit need Redis and a Celery worker. Run evaluates public samples or one custom standard input and keeps the result in Redis for ten minutes. Custom input has no official answer and reports Executed on success. Submit evaluates the complete suite and records history.

### Contest modes, results and ratings

- **Practice** events (the default) never change ratings. The AI coach and discussion stay available.
- **Rated** contests must be scheduled before they start. Their problems are hidden from players (catalog, recommendations, daily challenge, every problem endpoint, AI coach and comments) until the contest ends; contestants reach them only through the contest while it is live. A problem already submitted to by a player, or reserved by another unfinished rated contest, is rejected. Create rated-contest problems as **drafts** (Admin › Create › "Keep as draft") so players never see them early, and publish them afterwards.
- Scheduling pins every contest problem to its current revision. Contest runs, submissions and the contest statement use that revision, so editing a problem later never changes contest grading.

Results move through Upcoming → Live → Awaiting results → Final. The dispatcher finalizes a contest once it has ended and every contest submission has a verdict, writing a results snapshot and, for rated contests, one rating change per player (algorithm `elo-pairwise-v1`). Finalization happens once; rated contests finalize in chronological order. `/ratings` reads that ledger. Submissions that failed for infrastructure reasons block finalization: retry them (`POST /admin/submissions/{id}/retry`) or finalize with force from the contest page, which is recorded in the audit log.

To correct a finalized contest after fixing a bad test: on the contest page open *Results administration*, choose **Rejudge all** (non-scoring), wait for the rejudges to finish, then **Apply rejudged verdicts** with a reason. The correction recomputes that contest and replays the ratings of every later rated contest in one transaction. Official submission verdicts never change, and each correction keeps its before/after results in the audit log.

### Problem packages

`problems/` holds 11 problems, from easy to hard, each with public samples, hidden edge cases, large tests that reject slow algorithms, and a reference solution. A package is one folder: `problem.json` (title, difficulty, topics, limits, optional function signature), `statement.md`, `tests/*.in` with matching `.out` files (names starting with `sample` are public), an optional `checker.py` with `check(input_text, output_text) -> bool`, and an optional `solution.py`.

From `backend/`, run `python import_problems.py ../problems --verify`. It validates every package first: limits, the signature, each input against the signature, and each answer against the return type. `--verify` also requires each reference solution to be Accepted by the real judge, so Docker must be running. If any package fails, nothing is imported. Titles that already exist are skipped, so a repeated import is safe. An optional `editorial.md` becomes the problem's editorial, and `--editorials` adds editorials to existing problems that have none. Use `--draft` to import problems hidden from players, for example for a rated contest, and `--dry-run` to validate only. The command needs the database settings: run it while `python deploy/local.py dev` is running, with `backend/.env` set as described in `backend/.env.example`.

### Editorials and solve statistics

The editor's **Insights** tab shows how many players tried and solved a problem, the share of judged submissions accepted, and accepted solutions by language. After you solve the problem, it also shows the editorial and how your fastest solution compares: its slowest test case, against each other player's fastest accepted solution in the same language. Insights are hidden on contest pages and, like every problem endpoint, for drafts and problems reserved for an unfinished rated contest. Admins write editorials in Admin › Editorials, with a Markdown preview. Editorials are not grading data, so editing one creates no problem revision.

### Recommendations and their evaluation

The default ranker (`topic-baseline-v1`, in `backend/app/services/recommender.py`) estimates the chance a player solves each unsolved problem. It combines the share of players who solve that problem with the player's own record on its topics, counted per problem so that retries do not dominate. It then picks the three problems closest to a 65% chance. A topic counts as weak only if the player has an unfinished problem in it and solves fewer than half the problems they try in it. Estimates are used for ranking only. They are not shown as percentages because they are not calibrated.

Each recommendation shown is logged once per player, problem and day in `recommendation_events`, and opening it records the open. To evaluate, run `python evaluate_recommender.py [--json FILE]` from `backend/` with the database settings in the environment. It only reads. Each player's first attempt at a problem becomes one example, labelled by whether it was solved within three attempts and seven days. Features use only submissions made before that attempt. The newest 30% are held out. The script compares a base rate, the baseline and a freshly trained XGBoost by Brier score and AUC, for everyone and for new players (fewer than five problems tried). It also reports opens, attempts and solves per algorithm. XGBoost (`RECOMMENDER=xgboost`, using `recommendation_model.json`) is recommended only with at least 200 held-out examples and a lower Brier score for both groups. Until then, keep the baseline.

### Grading coach hints

`backend/hint_cases.json` holds curated hint requests: a problem package, a hint level, the player's code and verdict, and what a good hint must or must not do. `backend/evaluate_hints.py` grades each answer with mechanical checks:

- **leak:** the hint quotes the reference solution or contains a code block.
- **length:** the hint runs longer than 80 words.
- **too early:** a level 1 hint names the technique the case forbids.
- **missing:** a level 2 hint mentions none of the expected techniques.
- **unnoticed:** the code is correct and the hint neither says so nor suggests submitting.

Run `python evaluate_hints.py --live --out hints.jsonl` from `backend/` to ask the configured coach. This needs `GROQ_API_KEY` and sends each case's statement and code to Groq. Later, `python evaluate_hints.py --answers hints.jsonl` re-grades the saved answers without calling the provider. Run it before and after changing a prompt or model, and compare the pass counts per level. The checks set a minimum standard, not a measure of helpfulness, so read the saved answers too. The unit tests cover the grader offline and never call the provider.

### Similarity review (admins)

After a contest ends, *Results administration › Find similar submissions* compares each player's latest submission with others for the same problem revision and language. It never compares across contests, problems or languages. The method (`winnow-jaccard-v1`) ignores comments, formatting and variable names, discards the language starter template and skips programs under 40 tokens; pairs scoring 60 % or more become reports. A report is a lead for human review, not proof: standard algorithms and short tasks can match legitimately. Reports never change verdicts, scores or ratings, are visible only to admins, reference submissions rather than copying source, and log every view, dismissal and follow-up. Any enforcement is a separate manual decision. Fixtures for expected matches and non-matches live in `backend/test_similarity.py`.

### Live monitoring

Sign in as an administrator and open **Admin → Performance**. The page polls `GET /admin/performance` every five seconds while visible. The local deployment reports one worker process and its execution threads. A missing worker heartbeat for 15 seconds or dispatcher heartbeat for 35 seconds marks that service offline. Redis outages leave database submission counts visible.

For a read-only snapshot from the project root, run `backend/venv/Scripts/python.exe deploy/local.py status` with the local services running. This uses the launcher's local configuration without changing account roles or starting any services.

The dashboard samples the latest 500 completed grading attempts within 15 minutes. Each retry counts separately. The bar chart uses one-minute intervals. Grading time includes container startup and compilation, and submission wait measures creation to first claim. Cache percentages exclude bypasses. Reserved memory shows requested container limits, not measured RAM usage. Redis holds only timing and operational fields for this monitor. Neither code nor test data is included.

### Worker performance

The local launcher reads these optional settings from `deploy/.env.local` or the process environment. Restart the launcher to apply changes.

| Setting | Default | Meaning |
| --- | --- | --- |
| `JUDGE_THREADS` | 2 | Concurrent preview and submission tasks, from 1 to 8 |
| `JUDGE_MEMORY_MB` | 2048 | Combined container memory reservations per worker, from 2048 to 16384 MiB |
| `JUDGE_CACHE_MB` | 64 | Build artifact budget per worker, from 0 (disabled) to 512 MiB |

Allow additional memory for Docker, the database, Redis, the worker and admin reference generation. The budget applies to one process. A 2048 MiB case runs alone under the default budget. A submission holds its reservation, plus 128 MiB when the problem has a custom checker, until all of its cases finish.

Compilation runs in its own container. The test cases of one submission then share a single runner container, and each case runs as a fresh process with its own time, output and file-size limits. Before every case, the runner kills anything the previous case left running, empties `/tmp` and `/dev/shm`, and checks that both are empty. If that check fails or the container has stopped, the case runs in a new container. System V IPC and POSIX message queues are turned off because they outlive processes. The container keeps no network, a read-only root filesystem, no capabilities and the problem's memory limit. Its keep-alive process runs as a different user from the submission, so the submission cannot stop it. `test_judge.DockerTests` checks that leftover files and processes never reach the next case, and that a memory-limit breach or a fork bomb does not affect later cases.

Run and Submit reuse successful builds for the same account, generated source, runtime configuration and Docker image ID. The in-memory cache uses a 15-minute validity window, a 128-entry limit and a 16 MiB limit per build. Restarting the worker clears it. Python skips compilation. Ruby, PHP and JavaScript reuse successful syntax checks. Test inputs, answers and verdicts are never cached. The preview result includes `metrics.cache`, `metrics.build_ms` and `metrics.total_ms`. These wall times include container setup and exclude queue wait.

To exercise simultaneous submissions with temporary services, run `python check_stack.py --languages cpp` from the backend directory with the virtual environment active. It checks that two distinct submissions enter the worker together, share one build and receive independent verdicts.

### Measuring before optimizing

`python benchmark.py` (from `backend/`, virtual environment active) measures judging and contest costs on disposable containers labelled `online-judge-bench=1`. It never touches the project database. It reports container start-up, the cost of each extra test case, one C++ compile, and the time to compute provisional standings, finalize, read final standings and ratings, and apply a correction that replays every later rated contest. Options: `--players`, `--contests`, `--attempts`, `--skip-docker`, `--json FILE`.

Sample results from a Windows laptop running Docker Desktop: 300 players, 20 rated contests, about 29,000 submissions.

| Measurement | Median |
| --- | --- |
| Start one runner container | 680 ms |
| Each extra test case (Python) | 620 ms before sharing a container, 165 ms after |
| Python submission, 10 test cases | 6.3 s before, 2.3 s after |
| C++ compile | 1.2 to 2.4 s |
| Provisional standings | 42 ms |
| Finalize one rated contest | 270 ms (210 ms first, 405 ms twentieth) |
| Final standings / ratings table | 8 ms / 13 ms |
| Correction replaying 20 rated contests | 4.8 s |

These measurements showed that container start-up accounted for nearly all of each test case's cost, which led to sharing one runner container per submission. Contest and rating queries are small by comparison. Docker Desktop timings vary by about 30% between runs.

### Problem versions and rejudging

Submit saves the problem revision in the same transaction as the submission. Revisions contain the statement, difficulty, signature, limits, checker, comparison policy and ordered cases including visibility. Identical consecutive snapshots share a revision. Existing problems get their first version on the next edit or submission. History labels older submissions as Legacy. Run previews use the live problem.

Open **Admin → Rejudge** and select a completed submission. **Replay original** uses the recorded problem version and local Docker image IDs. It checks fingerprints of the grading engine, generated source and runtime configuration. If those no longer match or the image is unavailable, the comparison fails explicitly. Images are recorded at execution time. Retain old images to allow replays. Nondeterministic programs and timing-sensitive verdicts can still differ.

**Judge current version** snapshots the latest tests and settings at request time. This is the only comparison available for legacy submissions. Rejudges are audited, asynchronous and non-scoring. They never replace an official verdict. The dispatcher also recovers interrupted comparisons. Deleting a problem archives it and keeps history. Active or upcoming contests prevent archival. Admins can restore it with `POST /admin/problems/{problem_id}/restore`.

Stop older workers and drain queued jobs before upgrading. A legacy job without a recorded revision cannot safely resume. The local launcher applies the additive migration on startup.

### Submission recovery

When running services manually, start `python -m app.dispatch` in a separate backend terminal with the same database and Redis settings. The local launcher starts it automatically. The dispatcher checks every ten seconds for missed deliveries and expired worker leases. Queued submissions are eligible for republication after two minutes. A worker renews its five-minute lease between cases on long runs. A stale worker cannot overwrite a newer verdict. Infrastructure errors allow up to three execution attempts. Run previews remain temporary.

### Readiness, backups and restore

`GET /health` is liveness (the API process answers). `GET /ready` returns 503 until PostgreSQL, Redis, a worker and the dispatcher are all available, with one flag per dependency. The worker and dispatcher count as ready while their heartbeats are fresh, so a stopped process shows up within a minute.

Back up the database from its running container and prove the backup restores before relying on it:

```powershell
python deploy/backup.py backup --container <postgres-container> --out judge.dump
python deploy/backup.py verify judge.dump --compare <postgres-container>
```

`backup` only reads from the source (pg_dump). `verify` restores into a disposable `postgres:15` container with no network, prints row counts for problem revisions, submissions, rejudges, contest results, the rating ledger and the audit log, and with `--compare` checks them against the live database. Pass `--user`/`--db` if your database is not `judge`/`judge` (the older Compose setup uses `admin`/`online_judge`). Keep backups outside the repository and OneDrive-synced folders, alongside `deploy/.env.local`.

To recover after a crash: start PostgreSQL and Redis, run `python -m alembic upgrade head`, then start the API, worker and dispatcher. The dispatcher republishes queued submissions and reclaims expired leases, then finalizes any contest whose judgments are complete.

Runner images are pinned (for example `gcc:16.2.0`, `python:3.13-slim`) and each grading records the image ID. Replaying a submission in *original* mode reports "Runner version changed" or "Runner image unavailable" instead of grading on a different runtime; use *current* mode to rejudge on today's runtime.

### Language support

The solver, reference editor, request validation and worker share `backend/app/languages.json`. Keep that file available when building the frontend. Rebuild the site and restart both the worker and API after changing the registry. All thirteen runtimes use the problem's configured time and memory limits.

C# uses .NET 8 and the built-in framework libraries. For function problems, write a public instance method on `Solution`. Standalone programs may use top-level statements.

PHP 8.4 submissions start with `<?php`. For function problems, implement a public method on `Solution` and omit the closing tag. Return indexed arrays for lists. Ruby 3.4 uses a top-level method. Swift 6.1 uses a top-level function without external argument labels, for example `func pairSum(_ a: Int, _ b: Int) -> Int { a + b }`. Standalone programs in these languages read standard input directly.

TypeScript 5.9 uses strict type checking and runs compiled CommonJS on Node.js 22. Node type definitions are included. Function problems use a typed top-level function such as `function pairSum(a: number, b: number): number { return a + b; }`.

Kotlin 2.2 targets JVM 17. Use a top-level function such as `fun pairSum(a: Int, b: Int): Int = a + b`. Arrays use `IntArray` and `Array<String>`. Standalone programs use `fun main()` without a package declaration.

For Go 1.25, use the generated function signature with standard-library imports above it. Function mode supplies `package main`. Standalone programs include their own package and main function. The local compiler image includes common standard-library packages. Each compilation copies those packages into a private temporary cache. Compilation can take up to 90 seconds, separate from execution time. A nil result slice is treated as an empty array.

For Rust 1.92, use the 2024 edition and standard library. Function problems use `i32`, `bool`, `String`, `Vec<i32>` and `Vec<String>`. Standalone programs supply `fn main()`. Neither language downloads dependencies during judging.

For JavaScript (Node.js 22), write a synchronous function with the displayed name and return the answer. Standalone programs use CommonJS and can read standard input with `require('node:fs').readFileSync(0, 'utf8')`. Syntax errors are detected before running cases.

For C17, implement the function shown in the editor. The wrapper supplies `int`, `bool`, and three structs with a pointer named `data` and a `size_t` named `length`. An `OjString` contains UTF-8 bytes with a trailing zero excluded from the length. An `OjInts` contains integers and an `OjStrings` contains `OjString` values. Return an input buffer, static storage, or allocated memory that remains valid after the function returns. Standalone C programs provide their own `main`.

For example, the sample problem Pair sum accepts these functions.

```c
int pairSum(int a, int b) { return a + b; }
```

```go
func pairSum(a int, b int) int { return a + b }
```

```rust
fn pairSum(a: i32, b: i32) -> i32 { a + b }
```

```javascript
function pairSum(a, b) { return a + b; }
```

### Authoring function problems

New admin problems use version 2. Enter one JSON argument array per test case on its own line. For an integer array and an integer target, use `[[2,7,11,15],9]`. For a single string use `["hello world"]`. For no arguments use `[]`. Use the same format for custom input. Integers are signed 32-bit values. Legacy function problems still read one argument per line. Standalone programs read standard input directly.

Choose how many leading cases to make public. The default of zero keeps the entire batch hidden. Repeating identical inputs and outputs with the same visibility adds no duplicates. Conflicting output or visibility for an existing input rejects the batch.

Drafts persist in browser local storage per account, language and problem. Clearing site data removes them. History shows your last 30 submissions for the current problem. Press Ctrl or Cmd + Enter to run, add Shift to submit, and use Escape to exit focus mode. Times include process startup and exclude container creation. Memory is the runner container's peak so far in the submission when the host exposes it, so a case shows at least the figure of the case before it; the largest value is the submission's peak. The daily challenge and streak roll over at midnight UTC.

Admins schedule public practice contests in the Contests tab. Only submissions made through the contest link during the event count. Each solved task earns 100 points once. Earlier failed attempts on solved tasks add 20 penalty minutes each. Ties share rank. Ratings begin at 1200 and use averaged pairwise Elo changes with K=32 after a contest ends. Standings and ratings reflect late judging results. Standings update live: the page holds a server-sent event stream (`/contests/{id}/standings/stream`) that sends new standings as soon as a contest verdict, finalization or correction is committed, and rechecks every 15 seconds in case a notice is missed. Streams authenticate with the session token, hold no database connection while idle, and reconnect after 10 minutes or a dropped connection. Practice problems, coaching and discussions remain available, so these contests are intended for learning.

For an isolated integration check, pull `postgres:15`, `redis:7` and `python:3.13-slim`, then run `python check_stack.py` in backend. It creates disposable containers on loopback ports and runs migrations, authentication, previews and submissions. Admin telemetry at `/admin/analytics` includes state counts and the oldest unfinished submission. Configure monitoring and rate limits before public deployment.
