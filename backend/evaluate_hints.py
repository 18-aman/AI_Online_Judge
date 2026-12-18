"""Grade the AI coach's hints against curated cases.

Each case in hint_cases.json names a problem package from ../problems, a hint level (1-3), the
player's code and latest verdict, and what a good hint must or must not do. The grader applies
mechanical checks, so a change to the prompt or the model can be compared run against run:

  leak        the hint quotes the reference solution or contains a code block
  length      longer than one short hint (more than WORD_LIMIT words)
  too early   a level 1 hint names the technique the case forbids
  missing     a level 2 hint mentions none of the techniques the case expects
  unnoticed   the code is correct and the hint does not say so or suggest submitting

The checks are a floor, not a judgement of helpfulness: read the saved answers as well.

  python evaluate_hints.py --live --out hints.jsonl   ask the coach (needs GROQ_API_KEY; sends
                                                      each case's statement and code to Groq)
  python evaluate_hints.py --answers hints.jsonl      grade answers saved by an earlier run
"""
import argparse
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
CASES = HERE / "hint_cases.json"
PROBLEMS = HERE.parent / "problems"
WORD_LIMIT = 80
CORRECT_WORDS = ("correct", "looks right", "looks good", "submit", "should pass", "works")


def load_cases(path=CASES, problems=PROBLEMS):
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    seen = set()
    for case in cases:
        if case["id"] in seen:
            raise ValueError(f"duplicate case id {case['id']}")
        seen.add(case["id"])
        if case["level"] not in (1, 2, 3):
            raise ValueError(f"{case['id']}: level must be 1, 2 or 3")
        folder = Path(problems) / case["package"]
        meta = json.loads((folder / "problem.json").read_text(encoding="utf-8"))
        solution = folder / "solution.py"
        case["problem"] = SimpleNamespace(
            title=meta["title"], description=(folder / "statement.md").read_text(encoding="utf-8"),
            time_limit=meta["time_limit"], memory_limit=meta["memory_limit"])
        case["solution"] = solution.read_text(encoding="utf-8") if solution.exists() else ""
    return cases


def _solution_lines(solution):
    """Lines specific enough that quoting one gives the algorithm away."""
    lines = (line.strip() for line in solution.splitlines())
    return [line for line in lines if len(line) >= 20 and not line.startswith(("from ", "import ", "MOD", "class ", "def "))]


def grade(case, answer):
    """Return the failed checks for one answer: an empty list means it passed."""
    text = answer.lower()
    failures = []
    if "```" in answer or any(line in answer for line in _solution_lines(case.get("solution", ""))):
        failures.append("leak")
    if len(re.findall(r"\S+", answer)) > WORD_LIMIT:
        failures.append("length")
    if case["level"] == 1 and any(term in text for term in case.get("forbid", [])):
        failures.append("too early")
    if case["level"] == 2 and case.get("expect_any") and not any(term in text for term in case["expect_any"]):
        failures.append("missing")
    if case.get("correct") and not any(word in text for word in CORRECT_WORDS):
        failures.append("unnoticed")
    return failures


def report(cases, answers, out=None):
    out = out or sys.stdout
    by_id = {case["id"]: case for case in cases}
    totals = {}
    for row in answers:
        case = by_id.get(row["id"])
        if case is None:
            print(f"skip {row['id']}: no such case", file=out)
            continue
        failures = grade(case, row["answer"])
        passed, total = totals.get(case["level"], (0, 0))
        totals[case["level"]] = (passed + (not failures), total + 1)
        print(f"{'ok  ' if not failures else 'FAIL'} {case['id']:28} level {case['level']}  {', '.join(failures)}", file=out)
    for level in sorted(totals):
        passed, total = totals[level]
        print(f"level {level}: {passed}/{total} passed", file=out)
    return sum(p for p, _ in totals.values()), sum(t for _, t in totals.values())


def ask(cases):
    from app.services.ai_mentor import get_mentor_hint
    for case in cases:
        answer = get_mentor_hint(case["problem"], case["code"], case.get("language", "python"),
                                 case["level"], case.get("verdict"))
        yield {"id": case["id"], "answer": answer}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--live", action="store_true", help="ask the configured coach for every case")
    source.add_argument("--answers", type=Path, help="grade a JSONL file of {id, answer} rows")
    parser.add_argument("--out", type=Path, help="with --live, save the answers here as JSONL")
    parser.add_argument("--cases", type=Path, default=CASES)
    args = parser.parse_args(argv)
    cases = load_cases(args.cases)
    if args.live:
        answers = list(ask(cases))
        if args.out:
            args.out.write_text("".join(json.dumps(row) + "\n" for row in answers), encoding="utf-8")
    else:
        answers = [json.loads(line) for line in args.answers.read_text(encoding="utf-8").splitlines() if line.strip()]
    passed, total = report(cases, answers)
    print(f"overall: {passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
