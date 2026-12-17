"""Append-only problem snapshots. Serialize writers on the parent problem."""
from hashlib import sha256
import json
from types import SimpleNamespace

from fastapi import HTTPException
from app.models import Problem, ProblemRevision, TestCase


def capture(db, problem_id, required=True):
    db.flush()
    problem = db.query(Problem).filter_by(id=problem_id).populate_existing().with_for_update().first()
    if not problem:
        raise HTTPException(404, "Problem unavailable.")
    cases = db.query(TestCase).filter_by(problem_id=problem_id).order_by(
        TestCase.is_hidden, TestCase.id).all()
    if not cases:
        if required:
            raise HTTPException(409, "This problem has no tests yet.")
        return None
    payload = {
        "title": problem.title, "description": problem.description, "difficulty": problem.difficulty,
        "time_limit": problem.time_limit, "memory_limit": problem.memory_limit,
        "signature_schema": problem.signature_schema,
        "checker": problem.checker_code if problem.has_custom_checker else None,
        "policy": "typed-json-or-trimmed-text-v1",
        "cases": [dict(id=str(tc.id), input_data=tc.input_data, expected_output=tc.expected_output,
                       is_hidden=tc.is_hidden is not False) for tc in cases],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    checksum = sha256(encoded.encode()).hexdigest()
    latest = db.query(ProblemRevision.id, ProblemRevision.number, ProblemRevision.checksum).filter_by(
        problem_id=problem_id).order_by(ProblemRevision.number.desc()).first()
    if latest and latest.checksum == checksum:
        return latest.id
    revision = ProblemRevision(problem_id=problem_id, number=latest.number + 1 if latest else 1,
        checksum=checksum, payload=json.loads(encoded),
        public_ids=[case["id"] for case in payload["cases"] if not case["is_hidden"]])
    db.add(revision)
    db.flush()
    return revision.id


def grading_args(submission, revision):
    data = revision.payload
    return (submission.language, submission.code, [SimpleNamespace(**case) for case in data["cases"]],
            data["time_limit"], data["checker"], data["signature_schema"], data["memory_limit"])
