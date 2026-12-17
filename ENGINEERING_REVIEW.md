# Online Judge engineering review

Review of the local working tree on 16 December 2026. This includes files that have not been committed. This document proposes changes. The application and the persistent database were left unchanged during the review.

## Decision

Keep React, FastAPI, PostgreSQL, Redis, Celery and Docker for the next iteration. Start with consistent grading across languages, then make each verdict reproducible. Treat reliable job delivery and efficient database reads as separate improvements. Measure the full submission path before changing execution infrastructure.

## What I measured

### Equivalent code, different results

I supplied an identity function that returns its argument unchanged through the actual Docker runner and generated wrappers. Each run used one input, a five-second execution budget and a compact JSON expected value. The JSON convention is a candidate contract. The existing application has no consistent output convention.

| Input and return type | Python | C++ | Java |
| --- | --- | --- | --- |
| String containing `hello world` | `"helloworld"` | `hello world` | `hello world` |
| String list `["a,b","hello world"]` | `["a,b","helloworld"]` | `[,b",hello world]` | Compilation Error, undefined `arg_0` |

The quotes in the Python output are actual output characters. Raw string output can be a legitimate convention. The correctness issue is that different languages produce different representations and some lose information. An administrator generating the expected output with one language can unintentionally penalize other languages.

### Database and scoring measurements

| Probe | Observation | Interpretation |
| --- | --- | --- |
| Actual catalog function, fresh SQLite sessions, one shared topic, no submission history | 1, 20 and 200 problems used 3, 22 and 202 SQL statements respectively | Topic loading grows with page size. Counts exclude authentication. |
| Equivalent problem and submission reads plus Pydantic validation with `selectinload(Problem.topics)` | 3 statements at each of the same page sizes | An isolated comparison, not a change to the API. PostgreSQL latency still needs measurement. |
| Admin generation invoked twice with the same three inputs, mocked successful reference outputs | First call stored 3 cases including 2 public. Second left 6 including 4 public. | Retrying appends cases and makes the first two inputs of each batch public. |
| One synthetic contest, rating calculation alone, 100 / 500 / 1,000 participants | 4.9 / 117.2 / 503.9 ms | Single local observations, excluding database and HTTP time. The nested loops perform n × (n − 1) comparisons per contest. |
| Standard unittest discovery | 11 passed, 4 Docker tests skipped | The six manual Docker checks above are separate. Current container tests exercise raw programs, leaving wrapper behavior largely unchecked. |

## Implementation sequence

### 1. Specify a language-independent judge contract

[Wrapper generator](backend/app/services/generator.py) · [Editor templates](frontend/src/utils/boilerplateGenerator.ts) · [Judge](backend/app/services/judge.py) · [Problem schema](backend/app/schemas/problem.py)

- Separate full-program problems from function problems. The former use standard input and a documented comparison policy. The latter require a validated signature, typed input and typed output. The current empty-schema fallback shows a Solution class while the runner expects a standalone program.
- Keep existing inputs readable under a legacy version. For new function problems use one JSON array of arguments per case. Use real JSON codecs with the dependencies baked into versioned runner images. Check arity, type, integer range and return type. Document the representation of strings, booleans, lists and empty values.
- Python currently removes every ASCII space after serialization. Compact JSON separators preserve spaces inside strings. C++ splits quoted lists on commas. Java lacks the string-list argument branch and a corresponding serializer. Generate starter signatures from one source and check all three runners against shared fixtures.
- Compare parsed, validated values for typed functions. Keep exact text, whitespace-token comparison, numerical tolerance and special checkers as explicit policies. Choose the policy in problem metadata. Never normalize significant whitespace implicitly.
- Compare outputs from the new and old implementations on a copy of existing problems. Review changed answers before publishing a new revision. Automatically regenerating all historical answers would hide bad reference solutions.

**Done when** identity, boundary and wrong-solution fixtures behave consistently for all five advertised types in all three languages. Include empty input strings, spaces, commas, quotation marks, Unicode, negative values, empty arrays and invalid types. Also test that a normal string and a string with a missing space cannot both pass the same case.

### 2. Make publishing and rejudging deliberate

[Admin API](backend/app/api/admin.py) · [Admin form](frontend/src/pages/Admin.tsx) · [Data models](backend/app/models/problem.py) · [Submissions](backend/app/models/submission.py)

- The admin form separates inputs on blank lines, discards blank cases and strips data. Replace it with structured case rows, explicit sample or hidden selection, a preview and validation. A valid empty input must be distinguishable from a missing field.
- Reference generation currently compares against an empty expected value and accepts Wrong Answer as a successful reference run. Introduce a dedicated execution-only result, store output only on successful execution and show diagnostics before committing. The existing custom-input pathway already distinguishes Executed from Accepted.
- Give each generation request an idempotency key. Retry the same request without duplicating work. Distinguish append and replace, preview changes before replacement and persist the chosen operation atomically. Default new cases to hidden unless explicitly marked as examples.
- Create immutable published problem revisions with ordered cases, checker, signature, limits and comparison policy. Pin the revision to the submission at enqueue time. Save the runner image digest, wrapper version and verdict policy with the attempt. Archive published problems instead of cascading deletion through score history.
- Separate drafts from published problems. Require at least one graded test and a passing reference solution. For ranked events require private test coverage and validate at least one intentionally wrong solution.

**Done when** an identical retry leaves the same case count and visibility, an edit during queue wait cannot change an existing attempt, and a historical result can be reproduced after the problem changes.

### 3. Guarantee recovery without double scoring

[Submission routes](backend/app/api/problems.py) · [Celery worker](backend/app/worker.py) · [Local launcher](deploy/local.py)

- Saving a PENDING submission and calling Celery are two operations. A crash between them can strand work. Save an outbox entry and submission in one transaction. A publisher retries unsent entries. At small scale a reconciliation job for stale pending work is a useful intermediate step.
- Late acknowledgments support redelivery, but the worker accepts already RUNNING submissions. Claim work with one conditional update and a lease. Only the matching attempt ID may finalize the result. Recover expired leases and bound retries for infrastructure failures. Never retry a legitimate wrong answer as a transient failure.
- Read the required revision and test data, release the database session, execute, then write in a short transaction. The current submission worker keeps the database transaction open while running containers. The preview worker already demonstrates separating reads from execution.
- Queue admin generation alongside other background work. Give previews and full judging separate consumer capacity where hardware permits. The current solo worker serializes jobs. Merely defining two queues will not reserve capacity.
- Track queue wait, compile time, execution time, checker time, number of containers, total latency and terminal state by language. Use the existing polling client with a deadline, backoff and recovery by submission ID. Consider server-sent events only if measurement justifies it.

**Done when** a stopped broker, a worker restart and duplicate task delivery each end with one authoritative result or a clear recoverable failure. Include a test where an old worker finishes after its lease was reassigned.

### 4. Improve execution cost while preserving isolation

[Runner](backend/app/services/judge.py) · [Load check](backend/preview_test.py)

- Keep compilation once per submission. A fresh runtime container per test is a defensible isolation choice, but expensive. For a successful 100-case C++ submission with a custom checker the current path creates 201 containers, including compilation. Measure launch overhead separately from program time.
- First try deterministic case order, optional early termination for pass/fail problems and bounded concurrency across submissions. If a run stops early show skipped cases separately. Partial scoring, diagnostics and admin generation need their own policies.
- If launch time still dominates, benchmark one isolated sandbox per submission with a fresh process and reset writable state for each case. Supply only that case's data. Preserve isolation between users, cases and checkers. Compare performance and correctness against the current design before switching.
- Distinguish compilation failures, compiler budget exhaustion, runtime termination and infrastructure errors. Exit codes alone are ambiguous. Collect termination reasons from an independent supervisor. Use a monotonic clock for elapsed time. Define whether interpreter and JVM startup count and calibrate limits with reference solutions across languages.
- Store a compact verdict and aggregate metrics for the common path. Avoid retaining full stdout and expected output for every passing case. Bound diagnostic retention and expose only approved sample details.

**Done when** representative 1, 10 and 100-case workloads across languages report queue and execution percentiles, identical expected verdicts, and no state transfer between test cases. The earlier read benchmark does not establish submission capacity.

### 5. Make catalog and profile reads proportional to the requested page

[Problems API](backend/app/api/problems.py) · [Problem list](frontend/src/pages/ProblemList.tsx) · [Profile endpoint](backend/app/api/users.py) · [Profile view](frontend/src/pages/Profile.tsx)

- Load topics in a batched relationship query. Restrict submission status aggregation to IDs on the requested page. Compute solved and attempted flags in SQL. Decide whether infrastructure failures and pending work count as attempts.
- Return a compact list schema. Fetch full descriptions, signatures and example text only on the details screen. Fetch public cases directly and use an existence query when only checking that tests exist. Polling should not load full source or all test bodies.
- Move search, topic, status and difficulty filters to the server. The frontend currently fetches every page in a loop. Keep totals and topic options independent of the current page. Preserve random selection across all matching problems.
- The profile displays `execution_time_ms`, which its API never supplies. Choose and label a metric such as maximum per-case runtime. Return null when unavailable, preserve zero, show the submission state until a verdict exists and return UTC timestamps with explicit offsets.

**Done when** a 200-row page uses a small constant query count, initial page load fetches only one page, and profile figures agree with the same submission's detailed results.

### 6. Separate practice events from rated contests

[Contest and daily practice logic](backend/app/api/practice.py) · [Contest UI](frontend/src/pages/Contests.tsx) · [Global leaderboard](backend/app/api/leaderboard.py)

- The current contest is a practice event with ordinary catalog problems, hints and discussions. Yet all completed multi-player contests affect a rating. Default events to unrated. For rated events require explicit rules, a locked problem set and time window, server-side enforcement of assistance policy, and a finalization step after outstanding judgments settle.
- Do not replay every historical rating calculation on each leaderboard read. Persist results and rating deltas by user ID, contest revision and algorithm version. Finalization must be idempotent. If an earlier result changes, replay affected events in chronological order starting from a checkpoint. Revisit the Elo formula only after evaluating actual outcomes.
- Use the same tie policy on all leaderboards. The contest code shares equal ranks while the global board enumerates equal scores separately. Give tied scores equal rank and use a stable secondary key for display order.
- Assign one daily challenge to a UTC date and persist it. The current date modulo catalog size can change the challenge during the day. Compute streaks from distinct accepted dates and avoid loading every accepted attempt repeatedly.
- Keep server time authoritative. Align the countdown to the server timestamp. Clicking the already-selected contest currently clears standings until the next refresh. Keep the last valid board visible during background updates.

**Done when** adding a problem at noon cannot change the day's assignment, practice never changes competitive ratings, late judgments are accounted for, and rerunning finalization cannot award points twice.

### 7. Evaluate learning outcomes and AI feedback

[Recommendations](backend/app/api/recommendations.py) · [Mentor](backend/app/services/ai_mentor.py) · [Interview API](backend/app/api/interview.py) · [Interview panel](frontend/src/Interview.tsx)

- The model artifact uses four features. Skill tier is computed from overall success, and topic focus is added after prediction. A failed attempt currently marks every associated topic for a bonus. Retry patterns and multi-topic problems make that a noisy skill signal.
- The match score combines distance from 65% with manual bonuses, then caps at 100. It is a ranking heuristic. Replace the percentage with a reason such as “Practice arrays after an unfinished problem.” Suppress success probabilities until calibrated on held-out data.
- Pick a target, for example solving a previously unseen problem within three attempts in seven days. Log recommendations shown, selected, attempted and solved. Use features available at recommendation time only. Compare a smoothed per-topic baseline with XGBoost using a chronological split, calibration or Brier score, and completed recommendations per impression. Report new users separately.
- A working Groq request verifies connectivity. Evaluate actual hints on a small curated set for correctness, usefulness and unwanted solution disclosure. Send the problem statement, constraints, language, verdict and allowed diagnostics when relevant. Handle empty or truncated responses. Make provider outages distinct from model feedback.
- The interview timer and dialogue live in React state. This is adequate for casual practice. For resumable interviews persist the plan, question, answers, start time, selected submission and rubric. The offline fallback currently selects feedback by verdict and does not assess the written answer. Label it as a practice prompt. Grade reasoning only when the system can cite evidence from the response.

**Done when** the recommender beats a defined baseline on a held-out set or defaults to the simpler option, coach failures have visible fallback states, and interview feedback clearly separates measured correctness from estimated reasoning quality.

### 8. Make releases repeatable

[Workflow](.github/workflows/checks.yml) · [Runner tests](backend/test_judge.py) · [Practice tests](backend/test_practice.py) · [Local deployment](deploy/local.py)

- Check new files into version control with their callers. Several imported modules, migrations, tests, deployment files and the workflow were untracked during review. Review the staging list and keep credentials and generated bundles out of Git.
- Keep the isolated PostgreSQL/Redis integration check. Add a CI matrix for all three languages with Docker tests explicitly enabled. Cover function wrappers, custom checkers, compilation errors, resource verdicts, hidden-result policies and custom input. Require a failing build when an expected test group is skipped.
- Add browser regression coverage for login, language switching, saving and restoring drafts, custom runs, submission polling, expired sessions, contest entry and small screens. Test keyboard-only navigation and accessible labels.
- Pin tested runtime image versions and record digests. Add readiness checks for the database, broker and worker in addition to API liveness. Document restore verification, credential handling and how to stop the launcher and services. Keep deployment local until isolated worker operations and capacity are validated.

**Done when** a fresh checkout builds and passes the same checks without a developer's local environment, and a test restore reproduces problem revisions and historical results.
