"""Structured unittest result collection for the patch runner."""

import io
import unittest


VALID_OUTCOMES = {
    "success",
    "failure",
    "error",
    "skipped",
    "expected_failure",
    "unexpected_success",
}


class ResultIntegrityError(Exception):
    pass


def validate_result(payload):
    if not isinstance(payload, dict):
        raise ResultIntegrityError("Result payload must be an object")

    tests_run = payload.get("tests_run")
    records = payload.get("records")

    if type(tests_run) is not int or tests_run < 0:
        raise ResultIntegrityError("Invalid tests_run count")
    if not isinstance(records, list):
        raise ResultIntegrityError("Result records must be a list")

    seen = set()
    for record in records:
        if not isinstance(record, dict):
            raise ResultIntegrityError("Invalid test result record")
        test_id = record.get("id")
        outcome = record.get("outcome")
        detail = record.get("detail", "")

        if not isinstance(test_id, str) or not test_id.strip():
            raise ResultIntegrityError("Test ID is missing")
        if test_id in seen:
            raise ResultIntegrityError(f"Duplicate test ID: {test_id}")
        seen.add(test_id)

        if not isinstance(outcome, str) or outcome not in VALID_OUTCOMES:
            raise ResultIntegrityError(f"Invalid test outcome: {outcome!r}")
        if not isinstance(detail, str):
            raise ResultIntegrityError("Test detail must be text")

    if len(records) != tests_run:
        raise ResultIntegrityError(
            f"Incomplete results: expected {tests_run}, captured {len(records)}"
        )

    return payload


class _CapturingTextResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = {}
        self._outcome_rank = {
            "success": 0,
            "expected_failure": 1,
            "skipped": 2,
            "failure": 3,
            "error": 4,
            "unexpected_success": 5,
        }

    def _record(self, test, outcome, detail=""):
        test_id = test.id()
        current = self.records.get(test_id)

        if current is None:
            self.records[test_id] = {
                "id": test_id,
                "outcome": outcome,
                "detail": detail,
            }
            return

        if self._outcome_rank[outcome] > self._outcome_rank[current["outcome"]]:
            current["outcome"] = outcome
        if detail:
            current["detail"] = "\\n".join(
                part for part in (current["detail"], detail) if part
            )

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "success")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, "failure", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "skipped", str(reason))

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._record(
            test, "expected_failure", self._exc_info_to_string(err, test)
        )

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record(test, "unexpected_success")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is None:
            return
        detail = self._exc_info_to_string(err, test)
        outcome = (
            "failure"
            if issubclass(err[0], test.failureException)
            else "error"
        )
        self._record(test, outcome, detail)


def run_suite(suite):
    stream = io.StringIO()
    runner = unittest.TextTestRunner(
        stream=stream,
        verbosity=2,
        resultclass=_CapturingTextResult,
    )
    result = runner.run(suite)

    payload = {
        "tests_run": result.testsRun,
        "records": list(result.records.values()),
        "output": stream.getvalue(),
    }
    validate_result(payload)
    return payload


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Run unittest discovery and emit structured results"
    )
    parser.add_argument("--start-dir", default="tools")
    parser.add_argument("--pattern", default="test_*.py")
    parser.add_argument("--result-file", required=True)
    args = parser.parse_args()

    suite = unittest.defaultTestLoader.discover(
        start_dir=args.start_dir,
        pattern=args.pattern,
    )
    payload = run_suite(suite)

    result_path = Path(args.result_file)
    result_path.write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )
    print(payload["output"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
