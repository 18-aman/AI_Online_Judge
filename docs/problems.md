# Problems

## Problem packages

`problems/` holds 11 problems from easy to hard. Each package has public samples, hidden edge cases, large tests that reject slow algorithms, a reference solution and an editorial. A package is one folder:

| File | Contents |
| --- | --- |
| `problem.json` | Title, difficulty (`EASY`, `MEDIUM` or `HARD`), topics, time limit in seconds, memory limit in MiB, and an optional function signature |
| `statement.md` | The statement shown to players, in Markdown |
| `tests/NAME.in`, `tests/NAME.out` | Test cases. Names starting with `sample` are public; tests run in name order, samples first. |
| `checker.py` | Optional custom checker: `check(input_text, output_text) -> bool` |
| `solution.py` | Optional reference solution in Python |
| `editorial.md` | Optional editorial, shown to a player after they solve the problem |

Run the importer from `backend/` while the services are running (`deploy/local.py dev` or `up`):

```powershell
python import_problems.py ../problems --verify
```

The importer validates every package before writing anything. It checks the limits, the signature, each input against the signature, and each answer against the return type. With `--verify`, each reference solution must also be Accepted by the real judge, so Docker must be running. If any package fails, nothing is imported.

A problem whose title already exists is skipped, so importing twice is safe. The other flags:

| Flag | Effect |
| --- | --- |
| `--editorials` | Add editorials to existing problems that have none |
| `--draft` | Import problems hidden from players, for example for a rated contest |
| `--dry-run` | Validate only |

## Writing function problems in the admin console

New problems use input version 2. Enter one JSON argument array per test case, on its own line:

| Arguments | Line |
| --- | --- |
| An integer array and an integer target | `[[2,7,11,15],9]` |
| A single string | `["hello world"]` |
| No arguments | `[]` |

Custom input uses the same format. Integers are signed 32-bit values. Older function problems read one argument per line.

**Admin › Test Case & Checker Engine** runs your reference solution on the inputs and stores the outputs. Choose how many leading cases to make public; the default of zero keeps the whole batch hidden. Repeating an identical case adds no duplicate. A case that conflicts with an existing input's output or visibility rejects the batch.

Create problems for a rated contest as drafts, so that players never see them early. Publish them afterwards.

## Revisions and rejudging

A submission saves the problem revision in the same transaction. A revision records the statement, difficulty, signature, limits, checker, comparison policy and the ordered test cases with their visibility. Identical consecutive snapshots share a revision. Run previews use the live problem.

Open **Admin › Rejudge** and select a completed submission. There are two modes:

- **Replay original** uses the recorded revision and runner image. It fails explicitly if the grading engine, generated source or runtime configuration has changed, or if the image is no longer available. Keep old images so that replays stay possible.
- **Judge current version** uses the latest tests and settings. It is the only option for submissions made before revisions existed.

Rejudges are audited, asynchronous and non-scoring: they never replace an official verdict. Programs that behave differently from run to run, or verdicts that depend on timing, can still come out differently.

Deleting a problem archives it and keeps its history. A problem in an active or upcoming contest can't be archived. Restore an archived problem with `POST /admin/problems/{problem_id}/restore`.
