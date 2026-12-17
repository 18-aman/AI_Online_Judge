import logging
import hashlib
import json
from functools import lru_cache
from contextlib import nullcontext
from time import perf_counter
from app.services.resources import builds, budget
from pathlib import Path
from tempfile import TemporaryDirectory

import docker
from app.languages import LANGUAGES

from app.services.contract import normalize_output, wire_input
from app.services.generator import generate_executable_wrapper

log = logging.getLogger(__name__)
CHECKER_DRIVER = """
from pathlib import Path
from checker import check
answer = check(Path("input.txt").read_text(), Path("output.txt").read_text())
if not isinstance(answer, bool):
    raise TypeError("check must return bool")
print("yes" if answer else "no")
"""

# Keep stdout and diagnostics separate. Bound both files before returning logs.
RUNNER = """
ulimit -c 0
ulimit -f "$3" || exit 1
start=$(date +%s%N)
timeout -k 1 "$1" sh -c "$2" >/tmp/out 2>/tmp/err
rc=$?
finish=$(date +%s%N)
peak=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null || echo 0)
echo "$(( (finish-start)/1000000 )) $peak"
if [ "$(wc -c </tmp/out)" -gt 65536 ] || [ "$(wc -c </tmp/err)" -gt 65536 ]; then
    exit 153
fi
cat /tmp/out
cat /tmp/err >&2
exit "$rc"
"""


def _execute(client, image, directory, command, seconds, memory, build=False, profile=None):
    with budget.reserve(memory):
        return _container(client, image, directory, command, seconds, memory, build, profile or {})


def _container(client, image, directory, command, seconds, memory, build, profile):
    tmp_mb = profile.get("build_tmp_mb", 64) if build else 64
    # The CLR reserves a sparse memory-backed file at startup. Bound actual writes
    # with tmpfs and the container memory limit, and enforce the same log cap.
    file_kb = profile.get("build_file_kb" if build else "run_file_kb", 2048)
    container = client.containers.run(
        image, command=["sh", "-c", RUNNER, "judge", str(seconds), command, str(file_kb)],
        volumes={str(directory): {"bind": "/app", "mode": "rw" if build else "ro"}},
        working_dir="/app", user="65534:65534", read_only=True,
        tmpfs={"/tmp": f"rw,nosuid,nodev,size={tmp_mb}m,mode=1777"},
        mem_limit=f"{memory}m", memswap_limit=f"{memory}m",
        nano_cpus=1_000_000_000, pids_limit=64, network_disabled=True,
        cap_drop=["ALL"], security_opt=["no-new-privileges"], detach=True,
    )
    try:
        rc = container.wait(timeout=seconds + 10)["StatusCode"]
        container.reload()
        if container.attrs["State"].get("OOMKilled"):
            return {"status": "Memory Limit Exceeded"}
        header, _, output = container.logs(stderr=False).partition(b"\n")
        elapsed, peak = map(int, header.split())
        stats = {"runtime_ms": elapsed, "memory_kb": peak // 1024 or None}
        if rc == 124:
            return {**stats, "status": "Time Limit Exceeded"}
        if rc == 153:
            return {**stats, "status": "Output Limit Exceeded"}
        if rc:
            error = container.logs(stdout=False).decode("utf-8", "replace").strip()
            return {**stats, "status": "Compilation Error" if build else "Runtime Error",
                    "error": error or f"Process exited with code {rc}"}
        return {**stats, "output": output.decode("utf-8", "replace").strip()}
    finally:
        container.remove(force=True)


@lru_cache(maxsize=1)
def engine_version():
    # Compare the active engine and conversion rules before historical replay.
    digest = hashlib.sha256()
    for filename in ("judge.py", "contract.py", "generator.py"):
        digest.update(Path(__file__).with_name(filename).read_text(encoding="utf8").encode())
    return digest.hexdigest()


def _check(client, source, input_data, output, image=None):
    with TemporaryDirectory() as folder:
        path = Path(folder)
        path.chmod(0o755)
        for name, data in (("checker.py", source), ("driver.py", CHECKER_DRIVER),
                           ("input.txt", input_data), ("output.txt", output)):
            (path / name).write_text(data, encoding="utf-8", newline="\n")
        result = _execute(client, image or LANGUAGES["python"]["image"], path, "python -B driver.py", 2, 128)
        if result.get("output") not in ("yes", "no"):
            raise ValueError("Checker failed or returned invalid output")
        return result["output"] == "yes"


def run_code_in_docker(language, code, test_cases, time_limit, custom_checker_code=None,
                       signature_schema=None, memory_limit=256, heartbeat=None, cache_owner=None, provenance=None):
    if language not in LANGUAGES or not test_cases:
        return {"status": "Error", "message": "Unsupported language or no test cases", "results": []}
    if not (0 < time_limit <= 60 and 6 <= memory_limit <= 2048):
        return {"status": "Error", "message": "Invalid resource limits", "results": []}

    start = perf_counter()
    metrics = {"cache": "bypass", "build_ms": 0}
    results = []
    client = None
    try:
        client = docker.from_env()
        runtime = LANGUAGES[language]
        image = runtime["image"]
        filename, compile_cmd, run_cmd = runtime["file"], runtime["build"], runtime["run"]
        with TemporaryDirectory() as folder:
            path = Path(folder)
            path.chmod(0o777 if compile_cmd else 0o755)
            source = generate_executable_wrapper(signature_schema, language, code)
            checker_image = None
            if provenance is not None:
                version = {"engine": engine_version(),
                           "wrapper": hashlib.sha256(source.encode()).hexdigest(),
                           "runtime": hashlib.sha256(json.dumps(runtime, sort_keys=True).encode()).hexdigest()}
                if provenance and any(provenance.get(k) != v for k, v in version.items()):
                    return {"status": "Runner version changed", "results": []}
                try:
                    image = client.images.get(provenance.get("image", image)).id
                    if custom_checker_code is not None:
                        checker_image = client.images.get(provenance.get("checker_image", LANGUAGES["python"]["image"])).id
                except docker.errors.ImageNotFound:
                    return {"status": "Runner image unavailable", "results": []}
                provenance.update(version, image=image, checker_image=checker_image)
            (path / filename).write_text(source, encoding="utf-8", newline="\n")
            if compile_cmd:
                key = None
                if cache_owner and builds.capacity:
                    # Pin both build and execution to the same local image, even if a tag moves.
                    if provenance is None:
                        image = client.images.get(image).id
                    key = builds.key(cache_owner, image, runtime, source)
                with builds.guard(key) if key else nullcontext():
                    if key and builds.restore(key, path):
                        metrics["cache"] = "hit"
                    else:
                        if key:
                            metrics["cache"] = "miss"
                        before = perf_counter()
                        build = _execute(client, image, path, compile_cmd, runtime.get("build_seconds", 20),
                                         512, build=True, profile=runtime)
                        metrics["build_ms"] = round((perf_counter() - before) * 1000)
                        if "status" in build:
                            return {"status": build["status"], "results": [build], "metrics": metrics}
                        if key:
                            try:
                                builds.save(key, path, runtime)
                            except OSError:
                                log.warning("Skipping unavailable build artifact for %s", language)

            for tc in test_cases:
                if heartbeat and not heartbeat():
                    return {"status": "Internal Judge Error", "results": []}
                try:
                    payload = wire_input(signature_schema, tc.input_data, language)
                except (ValueError, RecursionError):
                    return {"status": "Invalid Input", "results": [{"status": "Invalid Input",
                            "error": "Input does not match the function signature."}]}
                (path / "input.txt").write_text(payload, encoding="utf-8", newline="\n")
                result = _execute(client, image, path, run_cmd + " < input.txt", time_limit, memory_limit, profile=runtime)
                result["id"] = str(tc.id)
                if "output" in result:
                    actual = result["output"]
                    if signature_schema:
                        try:
                            actual = normalize_output(signature_schema, actual)
                            result["output"] = actual
                        except (ValueError, RecursionError):
                            result.update(status="Wrong Answer", error="Expected a single value of the declared return type.")
                            results.append(result)
                            continue
                    if tc.expected_output is None and custom_checker_code is None:
                        result["status"] = "Executed"
                        results.append(result)
                        continue
                    expected = (tc.expected_output or "").strip()
                    if signature_schema and custom_checker_code is None:
                        expected = normalize_output(signature_schema, tc.expected_output, legacy_expected=True)
                    correct = (actual == expected if custom_checker_code is None else
                               _check(client, custom_checker_code, tc.input_data, actual, checker_image))
                    result["status"] = "Accepted" if correct else "Wrong Answer"
                    if not correct:
                        result["expected"] = expected
                results.append(result)
    except Exception:
        log.exception("Judge infrastructure or checker failure")
        return {"status": "Internal Judge Error", "results": []}
    finally:
        metrics["total_ms"] = round((perf_counter() - start) * 1000)
        log.info("judge language=%s cache=%s build_ms=%d total_ms=%d cases=%d", language,
                 metrics["cache"], metrics["build_ms"], metrics["total_ms"], len(results))
        if client is not None:
            client.close()

    verdict = next((r["status"] for r in results if r["status"] != "Accepted"), "Accepted")
    return {"status": verdict, "results": results, "metrics": metrics}
