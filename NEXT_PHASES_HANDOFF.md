# Next phases: coding agent handoff

**Project:** local Online Judge  
**Handoff prepared:** 17 December 2026  
**Purpose:** implement the next improvements in small, reviewable phases. This is a work plan, not a claim that these changes have already been made.

## Read this first

Before editing, inspect the repository instructions (`AGENTS.md` and any nested copies), the current working tree, and the latest database migrations. Read `ENGINEERING_REVIEW.md` and the contest, submission, revision, worker, and admin code listed below. The review describes earlier findings; the working tree is authoritative. Do not repeat work that has since landed. Preserve existing local data and credentials. Never print, commit, or copy values from `backend/.env`.

The current stack is React/Vite, FastAPI, PostgreSQL, Redis/Celery, and Docker. The language registry currently advertises thirteen runtimes through `backend/app/languages.json`. Problem revisions and asynchronous, non-scoring rejudges are already present. The local deployment is intended to remain local; do not publish it.

## Recommended order

Implement and review one phase at a time. Keep migrations additive and reversible where practical. Add focused tests with each implementation and run the checks that the changed area supports. Do not change the official verdict of an existing submission as a side effect of a contest, review, or rejudge feature.

### Phase 1 — Make contest rules explicit and freeze the event problem set

**Why this is next:** contests are currently described as learning/practice events, but every finished event is included in the rating calculation. A contest also links to live `Problem` rows; it does not pin a problem revision when scheduled. Individual submissions pin revisions, but two contestants could therefore receive different tests if a problem is edited during an event.

**Start with:** `backend/app/models/contest.py`, `backend/app/api/practice.py`, `backend/app/api/problems.py`, `backend/app/services/revisions.py`, `backend/alembic/versions/`, `frontend/src/pages/Contests.tsx`, and the admin contest form (locate its current component before editing).

**Implement:**

- Add an explicit contest mode/policy, with new events defaulting to **practice / unrated**. Keep any rated mode opt-in and validate its required settings. Backfill existing events as practice; do not silently grant or remove historic ratings without an explicit, documented migration policy.
- Pin each scheduled contest problem to an immutable problem revision. Validate the whole schedule before saving; do not create a half-configured event. Contest submissions must use that pinned revision, not whichever problem revision happens to be current when the user submits.
- Enforce server-side contest membership and the UTC start/end window for contest submissions. Treat the server as the time authority. Keep ordinary practice submissions outside contest scoring.
- Prevent changes to the problem set and scoring rules once the event starts. Define whether an upcoming event can be edited and enforce that policy in the API, not only in the UI.
- Show mode and basic rules in the contest UI. Make the distinction between practice and rated events visible before entry.

**Acceptance checks:** migration works against an existing local database; pre-existing contest records remain readable; new schedules pin stable revisions; changing a problem after scheduling cannot change contest grading; out-of-window and non-member submissions cannot affect contest results; unrated events never enter rating calculations. Include API, migration, and UI coverage.

### Phase 2 — Finalize standings and record ratings once

**Why:** `GET /ratings` currently rebuilds rating history from all completed submissions and contests on every request. Late judgments can change standings, and there is no persisted event-finalization record or durable per-event rating ledger. This costs more as history grows and makes the published rating dependent on a live recomputation.

**Start with:** `standings`, `rate_field`, and `/ratings` in `backend/app/api/practice.py`; contest/submission models; `backend/app/worker.py`; and the existing dispatcher/recovery services.

**Implement:**

- Define a clear lifecycle: scheduled, live, awaiting judgments, finalized. Finalize only after the event has ended and every eligible contest submission has reached a terminal state. Pending or infrastructure-failed work must not be silently treated as a wrong answer.
- Persist a contest result snapshot and per-user rating changes, keyed by contest and rating algorithm version. Finalization must be transactional and idempotent: retries cannot award a result twice.
- Serve public standings/ratings from persisted results where finalized, with an explicit live/provisional state while a contest is not finalized. Keep the current tie policy consistent between contest standings and the global leaderboard.
- Define an audited admin correction path for a finalized result. If a corrected event changes a rating, recompute affected later rated events in chronological order and atomically replace the affected ledger entries. Do not casually recalculate all history during normal reads.
- Add indexes for the actual event/result lookup patterns after inspecting query plans or existing indexes. Keep rating computation outside request-time leaderboard reads.

**Acceptance checks:** finalizing twice creates one result and one set of rating deltas; a late judgment prevents premature finalization and is reflected after finalization; practice events never affect ratings; equal scores get equal ranks; concurrent finalization attempts cannot double-apply ratings; correction history is auditable.

### Phase 3 — Add a cautious, admin-only similarity review tool

**Purpose:** help contest administrators find code submissions that may deserve human review. Similarity is a lead, not proof of copying. Never automatically accuse, penalize, disqualify, or change a verdict based on a score.

**Start with:** `backend/app/models/submission.py`, contest/submission access checks in `backend/app/api/`, admin authorization patterns in `backend/app/api/admin.py`, the worker/dispatcher for background processing, and existing frontend admin pages. Inspect how submissions are retained before adding new stored code copies.

**Implement a limited first version:**

- Scope comparisons to submissions from the **same contest, problem revision, and programming language**. Exclude comparisons across unrelated practice work. Document this scope in the admin UI.
- Use a deterministic token-based normalization and fingerprinting method with a minimum meaningful code length. Ignore formatting and comments only when the language tokenizer can do so safely. Do not claim cross-language detection. Keep the algorithm/version and configuration with each report so results can be reproduced.
- Run analysis asynchronously after the contest or on demand; bound candidate counts and work per contest so it cannot slow judging or exhaust the worker. Reuse submission source instead of copying full source into another table unless a documented retention need requires it.
- Expose reports only to authorized administrators. Show the method/version, comparison scope, score and a cautious explanation. Do not expose another contestant's code, identity, or similarity reports through normal submission/contest APIs.
- Record who viewed or dismissed a report and allow an admin to mark it for follow-up. A report is not a moderation decision; any enforcement remains a separate manual, audited action.
- Start with a small fixture set that includes formatting-only differences, shared boilerplate, short programs, unrelated similar syntax, and deliberately similar token sequences. Tune thresholds against those examples and label the score as a heuristic.

**Acceptance checks:** regular users cannot access reports or peer source; reports never affect scoring or verdicts; submissions from different contests/problems/revisions/languages are not compared; jobs are bounded/retryable; false-positive limitations are visible to reviewers; fixtures cover expected matches and non-matches.

### Phase 4 — Close release and operations gaps

**Why:** the local product now has a substantial runtime matrix and stateful grading history. Release checks and restore procedures need to catch mismatches between a developer machine and a fresh checkout before deployment is considered.

**Start with:** `.github/workflows/checks.yml`, `backend/check_stack.py`, `backend/test_*.py`, `deploy/compose.yaml`, `deploy/local.py`, and the local setup/testing sections in `README.md`. Inspect current CI first and extend it rather than creating duplicate workflows.

**Implement:**

- Ensure CI runs backend unit/API checks and frontend build/type checks. Add an explicit Docker integration job for the supported runtimes or a clear, intentional matrix; do not mark skipped container checks as passing coverage.
- Add regression coverage around contest scheduling/finalization, revision pinning, private test visibility, rejudge isolation, and admin-only similarity reports as those features land.
- Pin runner images to tested versions and record image digests/fingerprints used by grading. Verify that replay fails clearly when the required historical image is unavailable.
- Add readiness checks for PostgreSQL, Redis, API, dispatcher, and worker. Keep liveness separate from readiness. Document the local recovery steps for queued work and migrations.
- Document PostgreSQL backup and restore, then verify a restore into an isolated local database includes problem revisions, contest results, rating ledger, and rejudge history. Keep secrets outside the repository and preserve the loopback-only local deployment defaults.
- Measure queue wait, execution time, container startup cost, and contest/rating query time before changing worker concurrency or sandbox lifecycle. Use measurements to choose the next optimization.

**Acceptance checks:** a clean checkout can build the UI and run supported checks; missing Docker coverage is reported as skipped rather than silently passing; readiness identifies a stopped dependency; a verified local restore preserves historical grading and event records; deployment remains local unless the owner separately requests a target.

## Existing behavior and constraints to preserve

- The language registry is shared by the editor and backend. Add a runtime only as a complete change across registry, image, wrapper/template, validation, and integration coverage.
- Problem revisions pin grading data for submissions; rejudges are separate records and non-scoring. Keep this separation intact.
- Private test cases and source code must not leak through ordinary APIs. Preserve the existing per-user submission access checks and admin authorization.
- Keep untrusted code inside the existing Docker isolation boundaries. Do not add network access or mount host secrets into runner containers.
- Do not change ratings for practice events, and do not make similarity analysis a grading rule.

## Useful existing commands

Check the current `README.md` before relying on these commands; environment setup can change. Typical project checks are:

```powershell
Set-Location backend
python -m unittest -v
python check_stack.py --languages cpp
Set-Location ../frontend
npm run build
```

The stack check requires the relevant Docker runner images and temporary PostgreSQL/Redis services. Run only after confirming the current test instructions and available disk/resources. Add focused tests for the selected phase, then report precisely which commands ran, which were skipped, and why.

## Completion note for the implementing agent

At the end of each phase, summarize changed files, schema migrations, user-visible behavior, security/privacy considerations, checks run, and any remaining work. Stop after one phase and present the result for review before beginning the next phase unless the task owner explicitly asks for multiple phases in one pass.
