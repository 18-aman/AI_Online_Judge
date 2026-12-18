# Judging and languages

## Runner images

Each language runs in a pinned image. Pull the ones you need before the first submission, so it doesn't wait on a download. Go, TypeScript and Kotlin use small custom images built from `deploy/`.

```powershell
docker pull python:3.13-slim
docker pull gcc:16.2.0
docker pull eclipse-temurin:17-jdk-jammy
docker pull node:22-bookworm-slim
docker pull rust:1.92-slim-bookworm
docker pull mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim
docker pull php:8.4-cli-bookworm
docker pull ruby:3.4-slim-bookworm
docker pull swift:6.1-jammy
Get-Content -Raw deploy/go.Dockerfile | docker build -t online-judge-go:1.25 -
Get-Content -Raw deploy/typescript.Dockerfile | docker build -t online-judge-typescript:5.9.3 -
Get-Content -Raw deploy/kotlin.Dockerfile | docker build -t online-judge-kotlin:2.2.21 -
```

Each grading records the image ID it used. Replaying a submission in *original* mode reports "Runner version changed" or "Runner image unavailable" rather than grading on a different runtime. To rejudge on today's runtime, use *current* mode instead.

## Isolation and limits

Compilation runs in its own container, with a 20-second and 512 MiB budget (Go allows up to 90 seconds). The test cases of one submission then share one runner container, and each case runs as a fresh process with its own time, output and file-size limits. Each output stream is limited to 64 KiB.

Before every case, the runner:

- kills anything the previous case left running;
- empties `/tmp` and `/dev/shm`, and checks that both are empty.

If the check fails, or the container has stopped, the case runs in a new container instead.

The runner container has these restrictions:

- no network
- a read-only root filesystem
- no Linux capabilities
- the problem's memory limit
- a process limit
- System V IPC and POSIX message queues turned off, because they outlive processes

Its keep-alive process runs as a different user from the submission, so the submission cannot stop it. `test_judge.DockerTests` checks that leftover files and processes never reach the next case, and that a memory-limit breach or a fork bomb doesn't affect later cases.

A problem with a custom checker runs the checker in a second container. That container is reused for every case of the submission. A checker module defines `check(input_data, user_output)` and returns a boolean.

Times include process start-up and exclude container creation. Memory is the runner container's peak so far in the submission, when the host exposes it.

## Worker settings

The launcher reads these optional settings from `deploy/.env.local` or the environment. Restart the launcher to apply changes.

| Setting | Default | Meaning |
| --- | --- | --- |
| `JUDGE_THREADS` | 2 | Concurrent preview and submission tasks, from 1 to 8 |
| `JUDGE_MEMORY_MB` | 2048 | Combined container memory reservations per worker, from 2048 to 16384 MiB |
| `JUDGE_CACHE_MB` | 64 | Build cache budget per worker, from 0 (disabled) to 512 MiB |

A submission holds its memory reservation until all of its cases finish. A problem with a custom checker reserves 128 MiB more. A 2048 MiB case runs alone under the default budget. Leave extra memory for Docker, PostgreSQL, Redis and the worker itself.

Run and Submit reuse successful builds for the same account, generated source, runtime configuration and image. The in-memory cache keeps builds for 15 minutes, holds at most 128 builds, and stores builds of up to 16 MiB each. Restarting the worker clears it. Test inputs, answers and verdicts are never cached.

## Performance

`python benchmark.py` (from `backend/`) measures judging and contest costs on disposable containers labelled `online-judge-bench=1`. It never touches the project database. Options: `--players`, `--contests`, `--attempts`, `--skip-docker`, `--json FILE`.

These figures come from a Windows laptop running Docker Desktop, with 300 players, 20 rated contests and about 29,000 submissions:

| Measurement | Median |
| --- | --- |
| Start one runner container | 680 ms |
| Each extra test case (Python) | 620 ms with a new container per case, 165 ms with a shared container |
| Python submission, 10 test cases | 6.3 s with a new container per case, 2.3 s shared |
| Custom-checker submission, 10 test cases | about 12 s with a new container per case, 4.8 s shared |
| C++ compile | 1.2 to 2.4 s |
| Provisional standings | 42 ms |
| Finalise one rated contest | 270 ms |
| Correction replaying 20 rated contests | 4.8 s |

Container start-up accounted for nearly all of each test case's cost, which is why the runner shares one container per submission. Docker Desktop timings vary by about 30% between runs.

## Languages

The editor, request validation and worker all read the language list from `backend/app/languages.json`. After changing it, rebuild the site and restart the API and worker. Every language uses the problem's time and memory limits. No language downloads dependencies during judging.

| Language | Notes |
| --- | --- |
| Python 3.13 | Implement the method on `Solution`. |
| C17 | Implement the function shown. The wrapper supplies `int`, `bool` and the structs `OjString` (UTF-8 bytes), `OjInts` and `OjStrings`, each with `data` and `length`. Returned memory must remain valid after the function returns. |
| C++17, Java 17 | Implement the method on `Solution`. |
| JavaScript (Node.js 22) | A synchronous function with the shown name. Programs read input with `require('node:fs').readFileSync(0, 'utf8')`. |
| TypeScript 5.9 | Strict type checking, compiled to CommonJS on Node.js 22, for example `function pairSum(a: number, b: number): number`. |
| Go 1.25 | Use the generated signature; function mode supplies `package main`. A nil result slice counts as an empty array. |
| Rust 1.92 | 2024 edition. Function problems use `i32`, `bool`, `String`, `Vec<i32>` and `Vec<String>`. |
| Kotlin 2.2 | JVM 17. A top-level function such as `fun pairSum(a: Int, b: Int): Int = a + b`. Arrays use `IntArray` and `Array<String>`. |
| C# (.NET 8) | A public instance method on `Solution`. Programs may use top-level statements. |
| PHP 8.4 | Start with `<?php`, implement a public method on `Solution`, and omit the closing tag. Return indexed arrays for lists. |
| Ruby 3.4 | A top-level method. |
| Swift 6.1 | A top-level function without argument labels, for example `func pairSum(_ a: Int, _ b: Int) -> Int`. |

Standalone programs, in any language, read standard input and provide their own entry point.
