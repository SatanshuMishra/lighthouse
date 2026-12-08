import json
import os
import unittest
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lighthouse_tool import verdict
from tests.accept_support import (
    CORE_COMMIT,
    DIRECT_CHECK,
    FEATURE_COMMIT,
    H13,
    PASSED_SUITE,
    exact_line,
    folder,
    read_json,
    record_with,
    referee_errors,
    valid_findings,
    write_json,
    write_text,
)

LINE_KEYS = ["dollars", "failures", "flaky", "minutes", "pr", "tokens", "unproven", "verdict"]
NEW_PATH = "export writes the csv"
NEIGHBOUR_PATH = "import reads the csv"
NEIGHBOUR_SURFACE = "importer"
SUITE_TEST = "tests.T.test_export"
CHECK_ID = "C1.1"


def product_path(name: str, kind: str, surface: str, status: str, retry: Optional[str]) -> Dict[str, Any]:
    return {
        "name": name,
        "kind": kind,
        "surface": surface,
        "expected": "the rows come back",
        "evidence": ["evidence/{}.log".format(name.replace(" ", "-"))],
        "status": status,
        "retry": retry,
        "core": "passed" if kind == "neighbour" else None,
        "trials": None,
        "check": dict(DIRECT_CHECK),
    }


def flaky_new_path() -> Dict[str, Any]:
    return product_path(NEW_PATH, "new", "cli", "failed", "passed")


def passed_new_path() -> Dict[str, Any]:
    return product_path(NEW_PATH, "new", "cli", "passed", None)


def results_with(
    test: unittest.TestCase, paths: Sequence[Dict[str, Any]], suite: Optional[Dict[str, Any]] = None
) -> str:
    results = folder(test, "lh-flaky-results-")
    recorded_suite = dict(PASSED_SUITE) if suite is None else suite
    write_json(os.path.join(results, "commits.json"), {"core": CORE_COMMIT, "feature": FEATURE_COMMIT})
    write_json(os.path.join(results, "suite.json"), recorded_suite)
    write_json(os.path.join(results, "findings.json"), valid_findings(suite=recorded_suite, paths=list(paths)))
    for path in paths:
        for item in path["evidence"]:
            write_text(os.path.join(results, item), "the path ran and printed its output\n")
    return results


def check_result(status: str, evidence: str) -> Dict[str, Any]:
    return {
        "check_id": CHECK_ID,
        "commit": FEATURE_COMMIT,
        "surface": {"family": "cli", "target": "bin/lighthouse"},
        "status": status,
        "evidence": [evidence],
        "seconds": 0.5,
        "runner": "lighthouse execute",
    }


def judged(results: str) -> Tuple[int, Dict[str, Any], str]:
    code, printed, message = verdict.run(["verdict", "--results", results])
    return code, json.loads(printed), message or ""


def flaky_failures_file(results: str) -> Any:
    return read_json(os.path.join(results, verdict.FLAKY_FAILURES))


def verdict_section(results: str) -> List[str]:
    with open(os.path.join(results, verdict.REPORT), encoding="utf-8") as handle:
        report = handle.read()
    return report.split("## Verdict\n", 1)[1].split("\n## ", 1)[0].splitlines()


class FlakyFailuresTest(unittest.TestCase):
    def test_a_flaky_new_path_is_named_as_a_flaky_failure(self):
        results = results_with(self, [flaky_new_path()])
        code, line, message = judged(results)
        self.assertEqual(code, 0, message)
        self.assertEqual(line["verdict"], "failures", line)
        self.assertEqual(line["failures"], [], line)
        self.assertEqual(line["flaky"], [NEW_PATH], line)
        self.assertEqual(flaky_failures_file(results), {"flaky_failures": [NEW_PATH]})
        written = read_json(os.path.join(results, verdict.VERDICT))
        self.assertEqual(written, line)
        self.assertEqual(sorted(line), LINE_KEYS)
        self.assertEqual(referee_errors(H13, line), ())
        self.assertEqual(verdict.flaky_failures(verdict.judged_run(results)), [NEW_PATH])

    def test_a_flaky_check_is_named_as_a_flaky_failure(self):
        results = results_with(self, [])
        write_json(os.path.join(results, "record.json"), record_with([exact_line(CHECK_ID, "test -f feature.txt")]))
        write_json(
            os.path.join(results, "plan.json"),
            {"checks": [{"id": CHECK_ID, "kind": "exact", "trials": 3}], "neighbours": [], "changed": [], "reach": {}},
        )
        statuses = ("pass", "pass", "fail")
        evidence = [
            write_text(os.path.join(results, "evidence", "checks", "{}-{}.log".format(CHECK_ID, run)), "exit\n")
            for run in range(1, len(statuses) + 1)
        ]
        with open(os.path.join(results, "checks.jsonl"), "w", encoding="utf-8") as handle:
            for status, path in zip(statuses, evidence):
                handle.write(json.dumps(check_result(status, os.path.relpath(path, results))) + "\n")
        code, line, message = judged(results)
        self.assertEqual(code, 0, message)
        self.assertEqual(line["verdict"], "failures", line)
        self.assertEqual(line["failures"], [], line)
        self.assertEqual(flaky_failures_file(results), {"flaky_failures": [CHECK_ID]})

    def test_suite_and_neighbour_flaky_entries_are_not_flaky_failures(self):
        suite = {**PASSED_SUITE, "flaky": [SUITE_TEST]}
        neighbour = product_path(NEIGHBOUR_PATH, "neighbour", NEIGHBOUR_SURFACE, "failed", "passed")
        results = results_with(self, [passed_new_path(), neighbour], suite)
        write_json(
            os.path.join(results, "plan.json"),
            {"checks": [], "neighbours": [NEIGHBOUR_SURFACE], "changed": [], "reach": {}},
        )
        code, line, message = judged(results)
        self.assertEqual(code, 0, message)
        self.assertNotEqual(line["verdict"], "failures", line)
        self.assertIn("suite: " + SUITE_TEST, line["flaky"])
        self.assertIn(NEIGHBOUR_PATH, line["flaky"])
        self.assertEqual(flaky_failures_file(results), {"flaky_failures": []})

    def test_a_refused_verdict_writes_no_flaky_failures_file(self):
        results = results_with(self, [flaky_new_path()])
        write_text(os.path.join(results, "findings.json"), "not json {\n")
        code, printed, _ = verdict.run(["verdict", "--results", results])
        self.assertEqual(code, 2, printed)
        self.assertIn("error", json.loads(printed))
        self.assertFalse(os.path.exists(os.path.join(results, verdict.VERDICT)))
        self.assertFalse(os.path.exists(os.path.join(results, verdict.FLAKY_FAILURES)))
        write_json(
            os.path.join(results, "findings.json"),
            valid_findings(suite=dict(PASSED_SUITE), paths=[flaky_new_path()]),
        )
        code, line, message = judged(results)
        self.assertEqual(code, 0, message)
        self.assertEqual(flaky_failures_file(results), {"flaky_failures": [NEW_PATH]})

    def test_a_run_with_nothing_flaky_writes_an_empty_list(self):
        results = results_with(self, [passed_new_path()])
        code, line, message = judged(results)
        self.assertEqual(code, 0, message)
        self.assertEqual(line["verdict"], "green", line)
        self.assertEqual(flaky_failures_file(results), {"flaky_failures": []})

    def test_the_report_lists_the_flaky_failures_in_its_verdict_section(self):
        results = results_with(self, [flaky_new_path()])
        code, _, message = judged(results)
        self.assertEqual(code, 0, message)
        section = verdict_section(results)
        failures_at = section.index("Failures:")
        flaky_at = section.index("Flaky failures:")
        self.assertGreater(flaky_at, failures_at)
        self.assertEqual(section[flaky_at - 1], "")
        self.assertEqual(section[flaky_at + 1], "- " + NEW_PATH)

    def test_the_report_says_none_without_flaky_failures(self):
        results = results_with(self, [passed_new_path()])
        code, _, message = judged(results)
        self.assertEqual(code, 0, message)
        section = verdict_section(results)
        flaky_at = section.index("Flaky failures:")
        self.assertEqual(section[flaky_at + 1], "None.")


if __name__ == "__main__":
    unittest.main()
