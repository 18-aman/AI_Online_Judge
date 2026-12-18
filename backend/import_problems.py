"""Import problem packages into the judge database.

A package is one folder:

  problem.json    {"title", "difficulty": "EASY|MEDIUM|HARD", "topics": [...],
                   "time_limit": seconds, "memory_limit": MiB, "signature": {...} (optional)}
  statement.md    the statement shown to players (Markdown)
  tests/          NAME.in with NAME.out; names starting with "sample" are public, others hidden.
                  Tests are ordered by name, samples first.
  checker.py      optional custom checker: def check(input_text, output_text) -> bool
  editorial.md    optional explanation, shown to a player after they solve the problem
  solution.py     optional reference solution in Python, used by --verify

Every package is validated before anything is written: limits, signature, each input against
the signature, and each expected output against the return type. With --verify, the reference
solution must be Accepted by the real judge (Docker) on every test. A problem whose title
already exists is skipped, so importing the same folder twice is safe (use --editorials to
fill in editorials for existing problems that have none); edit existing problems
in the admin console, where revisions keep past verdicts reproducible.

Usage (from backend/, with the database settings in the environment, for example inside
`python deploy/local.py dev`, or with backend/.env pointing at the database):

  python import_problems.py ../problems [--verify] [--draft] [--dry-run]
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from app.services.contract import arguments, normalize_output, validate_signature

DIFFICULTIES = {"EASY", "MEDIUM", "HARD"}


class PackageError(ValueError):
    pass


def load(folder):
    folder = Path(folder)
    try:
        meta = json.loads((folder / "problem.json").read_text(encoding="utf-8"))
        statement = (folder / "statement.md").read_text(encoding="utf-8").strip()
    except (OSError, ValueError) as exc:
        raise PackageError(f"{folder.name}: missing or unreadable problem.json or statement.md ({exc})") from exc
    title = str(meta.get("title", "")).strip()
    if not title or len(title) > 200:
        raise PackageError(f"{folder.name}: title must be 1 to 200 characters")
    if meta.get("difficulty") not in DIFFICULTIES:
        raise PackageError(f"{title}: difficulty must be EASY, MEDIUM or HARD")
    topics = meta.get("topics", [])
    if not isinstance(topics, list) or not all(isinstance(t, str) and 0 < len(t.strip()) <= 50 for t in topics):
        raise PackageError(f"{title}: topics must be a list of names up to 50 characters")
    time_limit, memory_limit = meta.get("time_limit", 1), meta.get("memory_limit", 256)
    if not (isinstance(time_limit, (int, float)) and 0 < time_limit <= 60):
        raise PackageError(f"{title}: time_limit must be above 0 and at most 60 seconds")
    if not (isinstance(memory_limit, int) and 6 <= memory_limit <= 2048):
        raise PackageError(f"{title}: memory_limit must be 6 to 2048 MiB")
    signature = meta.get("signature")
    try:
        validate_signature(signature)
    except ValueError as exc:
        raise PackageError(f"{title}: invalid signature: {exc}") from exc
    checker = folder / "checker.py"
    checker_code = checker.read_text(encoding="utf-8") if checker.exists() else None
    tests = []
    inputs = sorted((folder / "tests").glob("*.in"), key=lambda p: (not p.name.startswith("sample"), p.name))
    for path in inputs:
        expected_path = path.with_suffix(".out")
        if not expected_path.exists():
            raise PackageError(f"{title}: {path.name} has no matching .out file")
        data = path.read_text(encoding="utf-8")
        expected = expected_path.read_text(encoding="utf-8").strip()
        if signature:
            try:
                arguments(signature, data)
                normalize_output(signature, expected, legacy_expected=True)
            except (ValueError, RecursionError) as exc:
                raise PackageError(f"{title}: {path.name} does not match the signature ({exc})") from exc
        tests.append({"name": path.stem, "input": data, "expected": expected,
                      "hidden": not path.name.startswith("sample")})
    if not tests:
        raise PackageError(f"{title}: no tests found in tests/")
    if not any(not t["hidden"] for t in tests):
        raise PackageError(f"{title}: add at least one public sample test (tests/sample-*.in)")
    solution = folder / "solution.py"
    editorial = folder / "editorial.md"
    return {"editorial": editorial.read_text(encoding="utf-8").strip() if editorial.exists() else None,
            "folder": folder.name, "title": title, "difficulty": meta["difficulty"], "topics": topics,
            "statement": statement, "time_limit": float(time_limit), "memory_limit": memory_limit,
            "signature": signature, "checker": checker_code, "tests": tests,
            "solution": solution.read_text(encoding="utf-8") if solution.exists() else None}


def verify(package):
    """Run the reference solution through the real judge on every test."""
    from app.services.judge import run_code_in_docker
    if not package["solution"]:
        raise PackageError(f"{package['title']}: --verify needs solution.py")
    cases = [SimpleNamespace(id=t["name"], input_data=t["input"], expected_output=t["expected"])
             for t in package["tests"]]
    result = run_code_in_docker("python", package["solution"], cases, package["time_limit"], package["checker"],
                                package["signature"], package["memory_limit"])
    if result["status"] != "Accepted":
        failed = next((r for r in result["results"] if r.get("status") != "Accepted"), {})
        raise PackageError(f"{package['title']}: reference solution got {result['status']}"
                           f" on {failed.get('id', 'a test')}")
    return max((r.get("runtime_ms") or 0 for r in result["results"]), default=0)


def store(db, package, draft, editorials=False):
    """Add one validated package. Returns "imported", "editorial added" or "skipped".

    With editorials, an existing problem that has no editorial gets the package's one;
    nothing else about an existing problem changes.
    """
    from app.models import Problem, TestCase, Topic
    existing = db.query(Problem).filter(Problem.title == package["title"]).first()
    if existing:
        if editorials and package["editorial"] and not existing.editorial:
            existing.editorial = package["editorial"]
            return "editorial added"
        return "skipped"
    topics = []
    for name in dict.fromkeys(t.strip() for t in package["topics"]):
        topic = db.query(Topic).filter(Topic.name == name).first() or Topic(name=name)
        topics.append(topic)
    db.add(Problem(title=package["title"], description=package["statement"], difficulty=package["difficulty"],
                   time_limit=package["time_limit"], memory_limit=package["memory_limit"],
                   signature_schema=package["signature"], published=not draft, topics=topics,
                   editorial=package["editorial"],
                   has_custom_checker=package["checker"] is not None, checker_code=package["checker"],
                   test_cases=[TestCase(input_data=t["input"], expected_output=t["expected"], is_hidden=t["hidden"])
                               for t in package["tests"]]))
    db.flush()
    return "imported"


def folders(root):
    root = Path(root)
    return [root] if (root / "problem.json").exists() else sorted(p for p in root.iterdir() if (p / "problem.json").exists())


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import problem packages.")
    parser.add_argument("path", help="a package folder, or a folder of packages")
    parser.add_argument("--verify", action="store_true", help="require each reference solution to pass (needs Docker)")
    parser.add_argument("--draft", action="store_true", help="import as drafts hidden from players")
    parser.add_argument("--dry-run", action="store_true", help="validate only; write nothing")
    parser.add_argument("--editorials", action="store_true",
                        help="also add editorials to existing problems that have none")
    args = parser.parse_args(argv)
    packages, errors = [], []
    for folder in folders(args.path):
        try:
            package = load(folder)
            if args.verify:
                slowest = verify(package)
                print(f"verified  {package['title']} (slowest test {slowest} ms)")
            packages.append(package)
        except PackageError as exc:
            errors.append(str(exc))
    for message in errors:
        print(f"error     {message}", file=sys.stderr)
    if errors:
        print("Nothing imported: fix the packages above first.", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"{len(packages)} packages are valid. Dry run: nothing written.")
        return 0
    from app.core.database import SessionLocal
    with SessionLocal() as db:
        outcomes = [(p["title"], store(db, p, args.draft, args.editorials)) for p in packages]
        db.commit()
    for title, outcome in outcomes:
        print(f"{outcome:<16}{title}" + (" (title exists)" if outcome == "skipped" else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
