"""Problem package import: validation, storage and repeat imports."""
import json
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import import_problems as imp
from app.core.database import Base
from app.models import Problem, Topic

REPO_PROBLEMS = Path(__file__).resolve().parent.parent / "problems"


def package(root, name="pair", **meta):
    folder = Path(root) / name
    (folder / "tests").mkdir(parents=True)
    data = {"title": "Pair", "difficulty": "EASY", "topics": ["Arithmetic"], "time_limit": 1, "memory_limit": 64,
            "signature": {"function_name": "pairSum", "return_type": "integer",
                          "parameters": [{"name": "a", "type": "integer"}, {"name": "b", "type": "integer"}]}}
    data.update(meta)
    (folder / "problem.json").write_text(json.dumps(data), encoding="utf-8")
    (folder / "statement.md").write_text("Add two numbers.", encoding="utf-8")
    for name, given, answer in (("sample-1", "1\n2", "3"), ("big", "100\n200", "300")):
        (folder / "tests" / f"{name}.in").write_text(given, encoding="utf-8")
        (folder / "tests" / f"{name}.out").write_text(answer, encoding="utf-8")
    return folder


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.db = sessionmaker(engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)

    def test_load_orders_samples_first_and_hides_the_rest(self):
        loaded = imp.load(package(self.tmp.name))
        self.assertEqual([(t["name"], t["hidden"]) for t in loaded["tests"]], [("sample-1", False), ("big", True)])

    def test_rejects_bad_packages(self):
        cases = [
            ({"difficulty": "TRIVIAL"}, None, "difficulty"),
            ({"time_limit": 0}, None, "time_limit"),
            ({"signature": {"function_name": "class", "return_type": "integer", "parameters": []}}, None, "signature"),
            ({}, ("big.in", "1\n2\n3"), "does not match the signature"),
            ({}, ("big.out", '"three"'), "does not match the signature"),
        ]
        for i, (meta, overwrite, message) in enumerate(cases):
            with self.subTest(message=message):
                folder = package(self.tmp.name, f"bad{i}", **meta)
                if overwrite:
                    (folder / "tests" / overwrite[0]).write_text(overwrite[1], encoding="utf-8")
                with self.assertRaisesRegex(imp.PackageError, message):
                    imp.load(folder)
        folder = package(self.tmp.name, "nosample")
        (folder / "tests" / "sample-1.in").rename(folder / "tests" / "small.in")
        (folder / "tests" / "sample-1.out").rename(folder / "tests" / "small.out")
        with self.assertRaisesRegex(imp.PackageError, "public sample"):
            imp.load(folder)

    def test_store_reuses_topics_and_skips_existing_titles(self):
        self.db.add(Topic(name="Arithmetic"))
        self.db.commit()
        loaded = imp.load(package(self.tmp.name))
        self.assertEqual(imp.store(self.db, loaded, draft=True), "imported")
        self.assertEqual(imp.store(self.db, loaded, draft=False), "skipped")
        self.db.commit()
        problem = self.db.query(Problem).one()
        self.assertFalse(problem.published)
        self.assertEqual([t.name for t in problem.topics], ["Arithmetic"])
        self.assertEqual(self.db.query(Topic).count(), 1)
        self.assertEqual([c.is_hidden for c in problem.test_cases], [False, True])

    def test_editorials_fill_only_missing_ones(self):
        folder = package(self.tmp.name)
        imp.store(self.db, imp.load(folder), draft=False)
        (folder / "editorial.md").write_text("Add them.", encoding="utf-8")
        loaded = imp.load(folder)
        self.assertEqual(imp.store(self.db, loaded, draft=False), "skipped")
        self.assertIsNone(self.db.query(Problem).one().editorial)
        self.assertEqual(imp.store(self.db, loaded, draft=False, editorials=True), "editorial added")
        self.assertEqual(self.db.query(Problem).one().editorial, "Add them.")
        (folder / "editorial.md").write_text("Changed.", encoding="utf-8")
        imp.store(self.db, imp.load(folder), draft=False, editorials=True)
        self.assertEqual(self.db.query(Problem).one().editorial, "Add them.")

    def test_repository_problems_are_valid(self):
        loaded = [imp.load(folder) for folder in imp.folders(REPO_PROBLEMS)]
        self.assertGreaterEqual(len(loaded), 10)
        self.assertEqual(len({p["title"] for p in loaded}), len(loaded))
        self.assertTrue(all(p["solution"] and p["editorial"] for p in loaded))


if __name__ == "__main__":
    unittest.main()
