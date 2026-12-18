import logging
import hashlib
import json
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import ExitStack, nullcontext
from time import perf_counter
from app.services.resources import builds, budget
from pathlib import Path
from tempfile import TemporaryDirectory

import docker
from app.languages import LANGUAGES

from app.services.contract import normalize_output, wire_input
from app.services.generator import generate_executable_wrapper

log = logging.getLogger(__name__)
CHECKER_MB = 128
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


# Each test case in a shared runner container starts here, as the same unprivileged user as
# the submission. kill -1 reaches every process of that user (whatever the previous case
# left running) and nothing else: the container's init and keep-alive run as a different
# user. Then the writable areas are emptied and verified before the program starts. The
# header gains the cgroup OOM-kill count before and after the run, so MLE is detectable
# although the container itself survives.
SESSION_RUNNER = r"""
n=0
while :; do
    kill -9 -1 2>/dev/null
    left=0
    for p in /proc/[0-9]*; do
        [ "${p#/proc/}" = "$$" ] && continue
        [ -O "$p" ] && left=1
    done
    [ "$left" = 0 ] && break
    n=$((n+1)); [ "$n" -ge 100 ] && { echo unclean; exit 250; }
    sleep 0.01
done
rm -rf /tmp/* /tmp/.[!.]* /tmp/..?* /dev/shm/* /dev/shm/.[!.]* /dev/shm/..?* 2>/dev/null
[ -z "$(ls -A /tmp)" ] && [ -z "$(ls -A /dev/shm)" ] || { echo unclean; exit 250; }
ooms() { cat /sys/fs/cgroup/memory.events /sys/fs/cgroup/memory/memory.oom_control 2>/dev/null | sed -n 's/^oom_kill //p'; }
before=$(ooms)
""" + RUNNER.replace('echo "$(( (finish-start)/1000000 )) $peak"',
                     'after=$(ooms)\necho "$(( (finish-start)/1000000 )) $peak ${before:-x} ${after:-x}"')
assert SESSION_RUNNER.count("after=$(ooms)") == 1
KEEPALIVE_USER = "65533:65533"
RUN_USER = "65534:65534"
# Turn off System V IPC and POSIX message queues: they outlive processes, so a test case
# could leave data for the next one. /dev/shm stays available and is emptied before each case.
NO_IPC = {"kernel.shmmax": "0", "kernel.shmall": "0", "kernel.msgmni": "0",
          "kernel.sem": "0 0 0 0", "fs.mqueue.queues_max": "0"}


def _limits(seconds, memory, build, profile):
    tmp_mb = profile.get("build_tmp_mb", 64) if build else 64
    return dict(tmpfs={"/tmp": f"rw,nosuid,nodev,size={tmp_mb}m,mode=1777"},
                mem_limit=f"{memory}m", memswap_limit=f"{memory}m", nano_cpus=1_000_000_000,
                network_disabled=True, cap_drop=["ALL"], security_opt=["no-new-privileges"])


def _interpret(rc, stdout, stderr, build):
    header, _, output = stdout.partition(b"\n")
    elapsed, peak = map(int, header.split()[:2])
    stats = {"runtime_ms": elapsed, "memory_kb": peak // 1024 or None}
    if rc == 124:
        return {**stats, "status": "Time Limit Exceeded"}
    if rc == 153:
        return {**stats, "status": "Output Limit Exceeded"}
    if rc:
        error = stderr.decode("utf-8", "replace").strip()
        return {**stats, "status": "Compilation Error" if build else "Runtime Error",
                "error": error or f"Process exited with code {rc}"}
    return {**stats, "output": output.decode("utf-8", "replace").strip()}


class Session:
    """One runner container per submission; each test case runs as a fresh process inside it.

    Starting a container costs about as much as a whole short test case, so the run phase
    reuses one. Before each test case SESSION_RUNNER kills every process the submission left,
    empties /tmp and /dev/shm, and checks both; if that fails, or the container stopped, the
    case runs in a new container instead (at most three per submission). Limits, read-only
    root, no network and dropped capabilities are the same as for single-use containers. Memory is reserved once for the
    session, including room for a custom checker, which then runs without a second reservation.
    """

    def __init__(self, client, image, directory, memory, profile, extra_mb=0, reserve=True):
        self.client, self.image, self.directory = client, image, directory
        self.memory, self.profile, self.extra_mb, self.reserve = memory, profile, extra_mb, reserve
        self.container = self.reservation = None
        self.started = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._discard()
        if self.reservation is not None:
            self.reservation.__exit__(None, None, None)
            self.reservation = None

    def _discard(self):
        if self.container is not None:
            try:
                self.container.remove(force=True)
            except docker.errors.APIError:
                log.warning("Could not remove runner container %s", self.container.id)
            self.container = None

    def _exec(self, script, args, seconds):
        api = self.client.api
        exec_id = api.exec_create(self.container.id, ["sh", "-c", script, "judge", *args],
                                  user=RUN_USER, workdir="/app")["Id"]
        # timeout inside the script bounds the program; this bounds the call itself.
        pool = ThreadPoolExecutor(1)
        try:
            stdout, stderr = pool.submit(api.exec_start, exec_id, demux=True).result(timeout=seconds + 10)
        except FutureTimeout:
            self._discard()
            raise
        finally:
            pool.shutdown(wait=False)
        return api.exec_inspect(exec_id)["ExitCode"], stdout or b"", stderr or b""

    def _start(self):
        if self.started >= 3:
            raise RuntimeError("runner containers keep failing cleanup")
        if self.reserve and self.reservation is None:
            self.reservation = budget.reserve(self.memory + self.extra_mb)
            self.reservation.__enter__()
        self.container = self.client.containers.run(
            self.image, command=["sh", "-c", "while :; do sleep 600; done"], init=True,
            user=KEEPALIVE_USER, volumes={str(self.directory): {"bind": "/app", "mode": "ro"}},
            working_dir="/app", read_only=True, pids_limit=67, sysctls=NO_IPC, detach=True,
            **_limits(0, self.memory, False, self.profile))
        self.started += 1

    def run(self, command, seconds):
        args = [str(seconds), command, str(self.profile.get("run_file_kb", 2048))]
        while True:
            if self.container is None:
                self._start()
            try:
                rc, stdout, stderr = self._exec(SESSION_RUNNER, args, seconds)
            except docker.errors.APIError:
                # The container stopped (for example its keep-alive was OOM-killed): replace it.
                log.warning("Replacing a runner container that stopped")
                self._discard()
                continue
            if rc == 250 and stdout.strip() == b"unclean":
                # Leftovers could not be removed: never run the next case beside them.
                log.warning("Discarding runner container after failed cleanup")
                self._discard()
                continue
            break
        header = stdout.partition(b"\n")[0].split()
        if len(header) == 4 and header[2].isdigit() and header[3].isdigit():
            if int(header[3]) > int(header[2]):
                return {"status": "Memory Limit Exceeded"}
        elif rc == 137 and not stdout:
            return {"status": "Memory Limit Exceeded"}
        return _interpret(rc, stdout, stderr, False)


def _execute(client, image, directory, command, seconds, memory, build=False, profile=None, session=None):
    if session is not None:
        return session.run(command, seconds)
    with budget.reserve(memory):
        return _container(client, image, directory, command, seconds, memory, build, profile or {})


def _container(client, image, directory, command, seconds, memory, build, profile):
    # The CLR reserves a sparse memory-backed file at startup. Bound actual writes
    # with tmpfs and the container memory limit, and enforce the same log cap.
    file_kb = profile.get("build_file_kb" if build else "run_file_kb", 2048)
    container = client.containers.run(
        image, command=["sh", "-c", RUNNER, "judge", str(seconds), command, str(file_kb)],
        volumes={str(directory): {"bind": "/app", "mode": "rw" if build else "ro"}},
        working_dir="/app", user=RUN_USER, read_only=True, pids_limit=64, detach=True,
        **_limits(seconds, memory, build, profile))
    try:
        rc = container.wait(timeout=seconds + 10)["StatusCode"]
        container.reload()
        if container.attrs["State"].get("OOMKilled"):
            return {"status": "Memory Limit Exceeded"}
        return _interpret(rc, container.logs(stderr=False), container.logs(stdout=False), build)
    finally:
        container.remove(force=True)


@lru_cache(maxsize=1)
def engine_version():
    # Compare the active engine and conversion rules before historical replay.
    digest = hashlib.sha256()
    for filename in ("judge.py", "contract.py", "generator.py"):
        digest.update(Path(__file__).with_name(filename).read_text(encoding="utf8").encode())
    return digest.hexdigest()


class Checker:
    """A custom checker for one submission, reusing one container across its test cases.

    The checker source is written once; each case writes its input and the program's output
    beside it. It runs inside the submission's memory reservation (Session extra_mb).
    """

    def __init__(self, client, source, image, stack):
        self.path = Path(stack.enter_context(TemporaryDirectory()))
        self.path.chmod(0o755)
        for name, data in (("checker.py", source), ("driver.py", CHECKER_DRIVER)):
            (self.path / name).write_text(data, encoding="utf-8", newline="\n")
        self.session = stack.enter_context(Session(client, image, self.path, CHECKER_MB, {}, reserve=False))

    def __call__(self, input_data, output):
        for name, data in (("input.txt", input_data), ("output.txt", output)):
            (self.path / name).write_text(data, encoding="utf-8", newline="\n")
        result = _execute(None, None, self.path, "python -B driver.py", 2, CHECKER_MB, session=self.session)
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
    client = session = None
    try:
        client = docker.from_env()
        runtime = LANGUAGES[language]
        image = runtime["image"]
        filename, compile_cmd, run_cmd = runtime["file"], runtime["build"], runtime["run"]
        # The stack closes the runner session before the directory it mounts is deleted.
        with TemporaryDirectory() as folder, ExitStack() as stack:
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

            session = stack.enter_context(Session(client, image, path, memory_limit, runtime,
                                                  CHECKER_MB if custom_checker_code is not None else 0))
            checker = None
            if custom_checker_code is not None:
                checker = Checker(client, custom_checker_code, checker_image or LANGUAGES["python"]["image"], stack)
            for tc in test_cases:
                if heartbeat and not heartbeat():
                    return {"status": "Internal Judge Error", "results": []}
                try:
                    payload = wire_input(signature_schema, tc.input_data, language)
                except (ValueError, RecursionError):
                    return {"status": "Invalid Input", "results": [{"status": "Invalid Input",
                            "error": "Input does not match the function signature."}]}
                (path / "input.txt").write_text(payload, encoding="utf-8", newline="\n")
                result = _execute(client, image, path, run_cmd + " < input.txt", time_limit, memory_limit, profile=runtime,
                                  session=session)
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
                               checker(tc.input_data, actual))
                    result["status"] = "Accepted" if correct else "Wrong Answer"
                    if not correct:
                        result["expected"] = expected
                results.append(result)
    except Exception:
        log.exception("Judge infrastructure or checker failure")
        return {"status": "Internal Judge Error", "results": []}
    finally:
        metrics["total_ms"] = round((perf_counter() - start) * 1000)
        if session is not None:
            metrics["containers"] = session.started
        log.info("judge language=%s cache=%s build_ms=%d total_ms=%d cases=%d", language,
                 metrics["cache"], metrics["build_ms"], metrics["total_ms"], len(results))
        if client is not None:
            client.close()

    verdict = next((r["status"] for r in results if r["status"] != "Accepted"), "Accepted")
    return {"status": verdict, "results": results, "metrics": metrics}
