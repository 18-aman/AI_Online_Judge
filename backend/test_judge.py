import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.judge import run_code_in_docker


def sample(i=1):
    return SimpleNamespace(id=i, input_data=f"{i}\n", expected_output=str(i))


class JudgeTests(unittest.TestCase):
    @patch("app.services.judge.docker.from_env")
    @patch("app.services.judge._execute")
    def test_runner_mismatch_stops_replay(self, execute, client):
        pin = {"engine":"unknown"}
        result = run_code_in_docker("python", "print(1)", [sample()], 1, provenance=pin)
        self.assertEqual(result["status"], "Runner version changed")
        execute.assert_not_called()

    @patch("app.services.judge.docker.from_env")
    @patch("app.services.judge._execute")
    def test_missing_historical_image_stops_replay(self, execute, client):
        import docker
        from app.services.judge import engine_version
        from app.services.generator import generate_executable_wrapper
        from app.languages import LANGUAGES
        import hashlib, json
        runtime = LANGUAGES["python"]
        pin = {"engine": engine_version(), "image": "sha256:removed",
               "wrapper": hashlib.sha256(generate_executable_wrapper(None, "python", "print(1)").encode()).hexdigest(),
               "runtime": hashlib.sha256(json.dumps(runtime, sort_keys=True).encode()).hexdigest()}
        client.return_value.images.get.side_effect = docker.errors.ImageNotFound("gone")
        result = run_code_in_docker("python", "print(1)", [sample()], 1, provenance=pin)
        self.assertEqual(result["status"], "Runner image unavailable")
        client.return_value.images.get.assert_called_with("sha256:removed")
        execute.assert_not_called()

    def test_empty_suite(self):
        self.assertEqual(run_code_in_docker("python", "", [], 1)["status"], "Error")

    def test_privacy(self):
        from app.api.problems import visible_results
        public = {"id": "1", "status": "Wrong Answer", "expected": "sample"}
        hidden = {"id": "2", "status": "Wrong Answer", "expected": "secret",
                  "output": "private", "error": "private"}
        self.assertEqual(visible_results([public, hidden], {"1"}),
                         [public, {"status": "Wrong Answer", "hidden": True}])

    @patch("app.services.judge.docker.from_env")
    @patch("app.services.judge._execute")
    def test_compile_once(self, execute, client):
        execute.side_effect = [{"output": ""}, {"output": "1"}, {"output": "3"}]
        result = run_code_in_docker("cpp", "", [sample(), sample(2)], 1, memory_limit=128)
        self.assertEqual(result["status"], "Wrong Answer")
        self.assertEqual(execute.call_count, 3)
        self.assertEqual(execute.call_args.args[-1], 128)


class ProblemApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.problems import router
        from app.core.database import get_db
        from unittest.mock import MagicMock
        from uuid import uuid4
        self.api = FastAPI()
        self.api.include_router(router)
        self.client = TestClient(self.api)
        self.db = MagicMock()
        self.api.dependency_overrides[get_db] = lambda: self.db
        self.id = uuid4()

    def test_protected_actions(self):
        for action in ("submit", "run", "review", "complexity", "mentor", "explain", "debug"):
            with self.subTest(action=action):
                response = self.client.post(f"/{self.id}/{action}", json={"code": "pass", "language": "python"})
                self.assertEqual(response.status_code, 401)

    def test_submission_visibility(self):
        from app.api.deps import get_current_user
        from app.models.user import UserRole
        from uuid import uuid4
        user = SimpleNamespace(id=self.id, role=UserRole.USER)
        self.api.dependency_overrides[get_current_user] = lambda: user
        sub = SimpleNamespace(revision_id=None, problem_id=self.id, id=self.id, user_id=self.id, status="COMPLETED", verdict="Wrong Answer",
                              results=[{"id": "private", "status": "Wrong Answer", "output": "secret",
                                        "expected": "secret", "error": "secret"}],
                              problem=SimpleNamespace(test_cases=[SimpleNamespace(id="private", is_hidden=True)]))
        self.db.query.return_value.with_entities.return_value.filter.return_value.first.return_value = sub
        path = f"/submissions/{self.id}"
        self.assertEqual(self.client.get(path).json()["results"], [{"status": "Wrong Answer", "hidden": True}])
        user.id = uuid4()
        self.assertEqual(self.client.get(path).status_code, 403)
        user.role = UserRole.ADMIN
        self.assertEqual(self.client.get(path).json()["results"], sub.results)


@unittest.skipUnless(os.getenv("JUDGE_DOCKER_TESTS"), "Requires Docker")
class DockerTests(unittest.TestCase):
    def test_python(self):
        for code, status in [
            ("print(input())", "Accepted"), ("print(0)", "Wrong Answer"),
            ("raise ValueError()", "Runtime Error"), ("import time; time.sleep(3)", "Time Limit Exceeded"),
            ("print('a' * 70000)", "Output Limit Exceeded"),
        ]:
            with self.subTest(status=status):
                result = run_code_in_docker("python", code, [sample()], 1)
                self.assertEqual(result["status"], status, result["status"])
                self.assertGreaterEqual(result["results"][0]["runtime_ms"], 0)
                self.assertIn("memory_kb", result["results"][0])

    def test_checker(self):
        result = run_code_in_docker("python", "print(2)", [sample()], 1,
                                    "def check(data, output): return int(data)+1 == int(output)")
        self.assertEqual(result["status"], "Accepted", result)

    def test_cpp(self):
        code = "#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<n;}"
        result = run_code_in_docker("cpp", code, [sample(), sample(2)], 1)
        self.assertEqual(result["status"], "Accepted", result)
        result = run_code_in_docker("cpp", "invalid", [sample()], 1)
        self.assertEqual(result["status"], "Compilation Error", result)

    def test_c_and_javascript(self):
        for lang, code in [
            ("c", "#include <stdio.h>\nint main(void){int n;scanf(\"%d\",&n);printf(\"%d\",n);}"),
            ("javascript", "console.log(require('node:fs').readFileSync(0,'utf8').trim());")
        ]:
            with self.subTest(lang=lang):
                result = run_code_in_docker(lang, code, [sample(), sample(2)], 3)
                self.assertEqual(result["status"], "Accepted", result)
                result = run_code_in_docker(lang, "invalid {", [sample()], 3)
                self.assertEqual(result["status"], "Compilation Error", result)

    def test_go_and_rust(self):
        for lang,code in [
            ("go", 'package main\nimport "fmt"\nfunc main(){var n int; fmt.Scan(&n); fmt.Println(n)}'),
            ("rust", 'fn main(){let mut s=String::new();std::io::stdin().read_line(&mut s).unwrap();print!("{}",s);}')
        ]:
            with self.subTest(lang=lang):
                result = run_code_in_docker(lang, code, [sample(), sample(2)], 3)
                self.assertEqual(result["status"], "Accepted", result)
                result = run_code_in_docker(lang, "invalid {", [sample()], 3)
                self.assertEqual(result["status"], "Compilation Error", result)

    def test_typescript_and_kotlin(self):
        for lang, code, invalid in [
            ("typescript", "import {readFileSync} from 'node:fs'; console.log(readFileSync(0,'utf8').trim());",
             "const n: number = 'bad';"),
            ("kotlin", "fun main() { println(readln()) }", 'fun main() { val n: Int = "bad" }'),
        ]:
            with self.subTest(lang=lang):
                result = run_code_in_docker(lang, code, [sample(), sample(2)], 5)
                self.assertEqual(result["status"], "Accepted", result)
                result = run_code_in_docker(lang, invalid, [sample()], 5)
                self.assertEqual(result["status"], "Compilation Error", result)
                self.assertIn("error", result["results"][0]["error"].lower())

    def test_csharp_limits(self):
        code = """using System;
int n = int.Parse(Console.ReadLine());
if (n == 1) Console.Write(new string('x', 70000));
else if (n == 2) Console.Write(new byte[256 * 1024 * 1024].Length);
else Console.Write("3");"""
        result = run_code_in_docker("csharp", code, [sample(), sample(2), sample(3)], 5, memory_limit=128)
        rows = result["results"]
        self.assertEqual(rows[0]["status"], "Output Limit Exceeded", result)
        self.assertNotIn("output", rows[0])
        self.assertIn(rows[1]["status"], ("Memory Limit Exceeded", "Runtime Error"))
        self.assertEqual(rows[2]["status"], "Accepted", result)

    def test_php_ruby_csharp_swift(self):
        for lang,code in [
            ("php", "<?php echo stream_get_contents(STDIN);"),
            ("ruby", "print STDIN.read"),
            ("csharp", "using System; Console.Write(Console.In.ReadToEnd());"),
            ("swift", "while let line = readLine() { print(line) }"),
        ]:
            with self.subTest(lang=lang):
                result = run_code_in_docker(lang, code, [sample(), sample(2)], 5)
                self.assertEqual(result["status"], "Accepted", result)
                bad = "<?php function broken(" if lang == "php" else "invalid {"
                result = run_code_in_docker(lang, bad, [sample()], 5)
                self.assertEqual(result["status"], "Compilation Error", result)

    # Test cases of one submission share a runner container. These check that nothing
    # one case leaves behind reaches the next, and that failures do not leak either.
    LEFTOVERS = """
import os, subprocess, sys
seen = [f"{d}/{n}" for d in ("/tmp", "/dev/shm") for n in os.listdir(d) if n not in ("out", "err")]
for p in os.listdir("/proc"):
    if p.isdigit() and int(p) != os.getpid():
        try:
            if b"leftover-marker" in open(f"/proc/{p}/cmdline", "rb").read():
                seen.append("process " + p)
        except OSError:
            pass
open("/tmp/.left", "w").write("x")
open("/dev/shm/left", "w").write("x")
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", "leftover-marker"],
                 start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(input() if not seen else "leak " + " ".join(seen))
"""

    def test_cases_do_not_see_each_other(self):
        result = run_code_in_docker("python", self.LEFTOVERS, [sample(1), sample(2), sample(3)], 2)
        self.assertEqual([r["status"] for r in result["results"]], ["Accepted"] * 3, result)
        self.assertEqual(result["metrics"]["containers"], 1)

    def test_memory_limit_then_next_case(self):
        code = "n = int(input())\nb = bytearray(n * 1024 * 1024)\nprint(n)"
        result = run_code_in_docker("python", code, [sample(1), sample(200), sample(2)], 2, memory_limit=64)
        self.assertEqual([r["status"] for r in result["results"]],
                         ["Accepted", "Memory Limit Exceeded", "Accepted"], result)

    def test_fork_bomb_then_next_case(self):
        code = ("import os\nn = input()\nwhile n == '3':\n    try:\n        os.fork()\n"
                "    except OSError:\n        pass\nprint(n)")
        result = run_code_in_docker("python", code, [sample(3), sample(1), sample(2)], 1)
        self.assertEqual([r["status"] for r in result["results"]],
                         ["Time Limit Exceeded", "Accepted", "Accepted"], result)

    def test_checker_at_full_budget(self):
        # The session reserves the checker's memory too, so a 2048 MiB problem cannot deadlock.
        result = run_code_in_docker("python", "print(int(input()) + 1)", [sample(), sample(2)], 2,
                                    "def check(data, output): return int(data)+1 == int(output)",
                                    memory_limit=2048)
        self.assertEqual(result["status"], "Accepted", result)

    def test_java(self):
        code = "public class Main {public static void main(String[] a) throws Exception {System.out.print((char)System.in.read());}}"
        result = run_code_in_docker("java", code, [sample()], 2)
        self.assertEqual(result["status"], "Accepted", result)
