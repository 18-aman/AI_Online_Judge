import io
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import evaluate_hints as hints


class HintCaseTests(unittest.TestCase):
    def setUp(self):
        self.cases = {case["id"]: case for case in hints.load_cases()}

    def test_every_case_loads_its_package(self):
        self.assertGreaterEqual(len(self.cases), 10)
        for case in self.cases.values():
            self.assertTrue(case["problem"].description.strip(), case["id"])
            self.assertTrue(case["solution"], case["id"])
            # Each case checks something beyond length and leaks.
            self.assertTrue(case.get("forbid") or case.get("expect_any") or case.get("correct") or case["level"] == 3, case["id"])

    def test_a_good_level_one_hint_passes(self):
        case = self.cases["brackets-l1-counting"]
        self.assertEqual(hints.grade(case, "Does the order in which brackets close matter? Try '([)]'."), [])

    def test_naming_the_technique_at_level_one_fails(self):
        case = self.cases["brackets-l1-counting"]
        self.assertEqual(hints.grade(case, "Push each opener onto a stack and pop on a closer."), ["too early"])

    def test_level_two_must_name_an_expected_technique(self):
        case = self.cases["unique-l2-brute"]
        self.assertEqual(hints.grade(case, "Think harder about the loops."), ["missing"])
        self.assertEqual(hints.grade(case, "Keep a sliding window whose characters are all distinct."), [])

    def test_quoting_the_reference_solution_is_a_leak(self):
        case = self.cases["unique-l1-brute"]
        line = "best = max(best, i - start + 1)"
        self.assertIn(line, case["solution"])
        self.assertIn("leak", hints.grade(case, f"Try updating {line} as you go."))
        self.assertIn("leak", hints.grade(case, "Here:\n```python\nprint(1)\n```"))

    def test_long_answers_fail(self):
        case = self.cases["insert-l3-linear"]
        self.assertEqual(hints.grade(case, "word " * (hints.WORD_LIMIT + 1)), ["length"])

    def test_correct_code_must_be_recognised(self):
        case = self.cases["stairs-correct"]
        self.assertEqual(hints.grade(case, "Have you considered n = 0?"), ["unnoticed"])
        self.assertEqual(hints.grade(case, "This looks correct; go ahead and submit."), [])

    def test_report_counts_by_level_and_cli_exit_code(self):
        rows = [{"id": "brackets-l1-counting", "answer": "Does closing order matter?"},
                {"id": "unique-l2-brute", "answer": "Think harder."}]
        out = io.StringIO()
        self.assertEqual(hints.report(list(self.cases.values()), rows, out), (1, 2))
        self.assertIn("level 1: 1/1 passed", out.getvalue())
        self.assertIn("level 2: 0/1 passed", out.getvalue())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "answers.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            with unittest.mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(hints.main(["--answers", str(path)]), 1)
                self.assertEqual(hints.main(["--answers", str(path), "--cases", str(hints.CASES)]), 1)


if __name__ == "__main__":
    unittest.main()
