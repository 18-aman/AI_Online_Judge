import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from app.languages import LANGUAGES
from app.services.judge import run_code_in_docker
from app.services.resources import BuildCache, MemoryBudget


class ResourceTests(unittest.TestCase):
    def test_budget_and_cleanup(self):
        budget = MemoryBudget(2048)
        started = Event()
        entered = Event()

        def job():
            started.set()
            with budget.reserve(1024):
                entered.set()

        with ThreadPoolExecutor(1) as pool:
            with budget.reserve(1536):
                future = pool.submit(job)
                self.assertTrue(started.wait(2))
                self.assertFalse(entered.wait(0.05))
            future.result(timeout=2)
        self.assertTrue(entered.is_set())
        with self.assertRaises(ValueError), budget.reserve(2048):
            raise ValueError()
        self.assertEqual(budget.available, 2048)

    def test_limits_expiry_and_unknown_files(self):
        cache = BuildCache(5, ttl=10)
        runtime = {"file": "code", "artifact": "solution"}
        with TemporaryDirectory() as src, TemporaryDirectory() as dst:
            root = Path(src)
            artifact = root / "solution"
            artifact.write_bytes(b"abcdef")
            cache.save("big", root, runtime)
            self.assertEqual(cache.size, 0)
            artifact.write_bytes(b"abc")
            with patch("app.services.resources.monotonic", return_value=10):
                cache.save("first", root, runtime)
                cache.save("second", root, runtime)
                self.assertFalse(cache.restore("first", Path(dst)))
                self.assertTrue(cache.restore("second", Path(dst)))
            with patch("app.services.resources.monotonic", return_value=20):
                self.assertFalse(cache.restore("second", Path(dst)))
            (root / "input.txt").write_text("private")
            cache.save("extra", root, runtime)
            self.assertEqual(cache.size, 0)

    @patch("app.services.judge.builds", new_callable=lambda: BuildCache(4096))
    @patch("app.services.judge.docker.from_env")
    @patch("app.services.judge._execute")
    def test_reuse_isolation_and_failures(self, execute, client, cache):
        image = client.return_value.images.get.return_value
        image.id = "sha256:first"

        def fake(client, image_id, path, command, *args, build=False, **kwargs):
            self.assertEqual(image_id, expected_image)
            if build:
                if (path / "solution.cpp").read_text() == "invalid":
                    return {"status": "Compilation Error"}
                (path / "solution").write_bytes(b"binary")
                return {"output": ""}
            self.assertEqual((path / "solution").read_bytes(), b"binary")
            return {"output": (path / "input.txt").read_text()}

        execute.side_effect = fake
        expected_image = image.id
        case = SimpleNamespace(id=1, input_data="1", expected_output="1")

        def run(owner="a", code="one"):
            return run_code_in_docker("cpp", code, [case], 1, cache_owner=owner)

        self.assertEqual(run()["metrics"]["cache"], "miss")
        case.input_data = "2"
        again = run()
        self.assertEqual(again["metrics"]["cache"], "hit")
        self.assertEqual(again["status"], "Wrong Answer")
        self.assertEqual(run("b")["metrics"]["cache"], "miss")
        self.assertEqual(run(code="two")["metrics"]["cache"], "miss")
        expected_image = image.id = "sha256:second"
        self.assertEqual(run()["metrics"]["cache"], "miss")
        expected_image = LANGUAGES["cpp"]["image"]
        self.assertEqual(run(None)["metrics"]["cache"], "bypass")
        expected_image = image.id
        for _ in range(2):
            self.assertEqual(run(code="invalid")["metrics"]["cache"], "miss")
        self.assertEqual(len(cache.entries), 4)
