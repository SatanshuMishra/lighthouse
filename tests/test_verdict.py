import json
import os
import unittest
from unittest import mock

from lighthouse_tool import verdict
from tests import scratch
from tests import test_k3_verdict as k3


def results_folder(test, files=()):
    results = scratch.temporary_folder(test, "lh-results-")
    os.makedirs(os.path.join(results, "evidence"))
    for name in files:
        os.makedirs(os.path.dirname(os.path.join(results, name)), exist_ok=True)
        with open(os.path.join(results, name), "w", encoding="utf-8") as handle:
            handle.write(name + "\n")
    return results


def lighthouse_verdict(test, findings, plan=None, files=None):
    named = evidence_named(findings) if files is None else files
    return verdict_in(test, results_folder(test, named), findings, plan)


def evidence_named(findings):
    paths = findings.get("paths", []) if isinstance(findings, dict) else []
    return [item for path in paths for item in path.get("evidence", [])]


def verdict_in(test, results, findings, plan=None):
    with open(os.path.join(results, "findings.json"), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(findings, indent=2) + "\n")
    if plan is not None:
        with open(os.path.join(results, "retest.json"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(plan, indent=2) + "\n")
    write_matching_suite(results, findings)
    env = scratch.environment(scratch.make_home(test))
    code, stdout, stderr = scratch.run_lighthouse(["verdict", "--results", results], env)
    return code, stdout, stderr, results


def write_matching_suite(results, findings):
    suite_path = os.path.join(results, "suite.json")
    copy = findings.get("suite") if isinstance(findings, dict) else None
    if not isinstance(copy, dict):
        return
    try:
        with open(suite_path, encoding="utf-8") as handle:
            recorded = json.load(handle)
    except FileNotFoundError:
        recorded = {}
    with open(suite_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({**copy, **recorded}, indent=2) + "\n")


VERDICT_KEYS = ("dollars", "failures", "flaky", "minutes", "pr", "tokens", "unproven", "verdict")


def verdict_line(test, stdout, results):
    line = json.loads(stdout.strip().splitlines()[-1])
    test.assertEqual(sorted(line), sorted(VERDICT_KEYS + (("reason",) if line["verdict"] == "blocked" else ())))
    with open(os.path.join(results, "verdict.json"), encoding="utf-8") as handle:
        test.assertEqual(json.load(handle), line)
    with open(os.path.join(results, "report.md"), encoding="utf-8") as handle:
        report = handle.read()
    for title in ("Verdict", "Suite", "New behaviour", "Neighbours", "Unproven", "Flaky", "Pre-existing", "Spend"):
        test.assertIn("## " + title + "\n", report)
    return line, report


DIRECT_CHECK = {"kind": "direct", "why": "the command prints the outcome"}


RETEST_PLAN = {"full": False, "changed": ["src/importer.py"], "retest": ["import reads the csv back"], "surfaces": ["cli"], "carried": [], "carried_paths": []}


def retest_findings(evidence):
    return {
        "version": 1,
        "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
        "build": {"result": "ok", "reason": None},
        "paths": [
            {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": evidence, "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
        ],
        "spend": {"tokens": 6000, "minutes": 2},
    }


def spend_findings(spend):
    return {
        "version": 1,
        "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
        "build": {"result": "ok", "reason": None},
        "paths": [
            {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
        ],
        "spend": spend,
    }


def write_json(folder, name, value):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(value) + "\n")


class LedgerRetiredTest(unittest.TestCase):
    def test_verdict_refuses_repo(self):
        repo, _ = scratch.make_repo(self)
        results = results_folder(self, ["evidence/export.txt"])
        write_json(results, "findings.json", spend_findings({"tokens": 6000, "minutes": 2}))
        code, stdout, stderr = scratch.run_lighthouse(
            ["verdict", "--results", results, "--repo", repo], scratch.environment(scratch.make_home(self))
        )
        self.assertEqual(code, 2, stderr)
        self.assertIn("--repo", json.loads(stdout.strip().splitlines()[-1])["error"])

    def test_blocked_line_carries_reason(self):
        home = scratch.make_home(self)
        results = scratch.temporary_folder(self, "lh-results-")
        code, stdout, stderr = scratch.run_lighthouse(
            ["verdict", "--blocked", "worktrees: no core branch", "--results", results], scratch.environment(home)
        )
        self.assertEqual(code, 0, stderr)
        line = json.loads(stdout.strip().splitlines()[-1])
        self.assertEqual(line["reason"], "worktrees: no core branch")
        self.assertEqual(line["verdict"], "blocked")
        self.assertEqual(
            sorted(line), ["failures", "flaky", "minutes", "pr", "reason", "tokens", "unproven", "verdict"]
        )
        self.assertEqual(os.listdir(results), [])
        self.assertFalse(os.path.exists(os.path.join(home, ".lighthouse")))


class SpendTest(unittest.TestCase):
    def test_verdict_line_adds_dollars_and_keeps_every_key(self):
        code, stdout, stderr, results = lighthouse_verdict(
            self, spend_findings({"tokens": 10, "minutes": 2, "dollars": 0.5}), files=["evidence/export.txt"]
        )
        self.assertEqual(code, 0, stderr)
        line = json.loads(stdout.strip().splitlines()[-1])
        self.assertEqual(sorted(line), ["dollars", "failures", "flaky", "minutes", "pr", "tokens", "unproven", "verdict"])
        self.assertEqual(line["tokens"], 10)
        self.assertEqual(line["dollars"], 0.5)

    def test_findings_without_dollars_still_judged(self):
        code, stdout, stderr, results = lighthouse_verdict(
            self, spend_findings({"tokens": 10, "minutes": 2}), files=["evidence/export.txt"]
        )
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertIsNone(line["dollars"])

    def test_refuses_negative_dollars(self):
        code, stdout, _, _ = lighthouse_verdict(
            self, spend_findings({"tokens": 10, "minutes": 2, "dollars": -1}), files=["evidence/export.txt"]
        )
        self.assertEqual(code, 2)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/spend/dollars")
        self.assertIn("h14-lighthouse-findings", printed["error"])


def checked_path(check, kind="new", name="export writes a csv"):
    path = {"name": name, "kind": kind, "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "trials": None}
    return path if check is None else {**path, "check": check}


def check_findings(paths, suite=None):
    return {
        "version": 1,
        "suite": suite or {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
        "build": {"result": "ok", "reason": None},
        "paths": paths,
        "spend": {"tokens": 6000, "minutes": 2},
    }


def suite_record(feature_tests, core_tests=None):
    return {
        "result": "passed",
        "reason": None,
        "failures": [],
        "pre_existing": [],
        "flaky": [],
        "core": {"exit": 0, "log": "suite-core.log", "prepare_minutes": 0, "suite_minutes": 1, "tests": core_tests},
        "feature": {"exit": 0, "log": "suite-feature.log", "prepare_minutes": 0, "suite_minutes": 1, "rerun_minutes": None, "tests": feature_tests},
    }


def judged_with_suite(test, findings, suite):
    results = results_folder(test, ["evidence/export.txt"])
    write_json(results, "suite.json", suite)
    return verdict_in(test, results, findings)


class CheckTest(unittest.TestCase):
    def test_path_without_check_is_refused(self):
        code, stdout, _, results = lighthouse_verdict(self, check_findings([checked_path(None)]), files=["evidence/export.txt"])
        self.assertEqual(code, 2)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/paths/0/check")
        self.assertIn("the lighthouse:test child session", printed["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_check_kind_outside_the_three_is_refused(self):
        code, stdout, _, _ = lighthouse_verdict(
            self, check_findings([checked_path({"kind": "glance", "why": "it looked right"})]), files=["evidence/export.txt"]
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["key"], "#/paths/0/check/kind")

    def test_suite_check_naming_no_test_is_refused(self):
        code, stdout, _, _ = lighthouse_verdict(
            self,
            check_findings([checked_path({"kind": "suite", "why": "the export test asserts the header", "tests": []})]),
            files=["evidence/export.txt"],
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["key"], "#/paths/0/check/tests")

    def test_empty_why_is_refused(self):
        code, stdout, _, _ = lighthouse_verdict(
            self, check_findings([checked_path({"kind": "drive", "why": " "})]), files=["evidence/export.txt"]
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["key"], "#/paths/0/check/why")

    def test_suite_check_whose_tests_passed_proves_the_path(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        code, stdout, stderr, results = judged_with_suite(
            self,
            check_findings([checked_path(check)]),
            suite_record({"passed": ["tests.T.test_export"], "failed": []}),
        )
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertEqual(line["unproven"], [])

    def test_suite_check_with_a_named_test_not_passing_is_unproven(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        code, stdout, stderr, results = judged_with_suite(
            self,
            check_findings([checked_path(check)]),
            suite_record({"passed": [], "failed": ["tests.T.test_export"]}),
        )
        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["unproven"], ["export writes a csv"])
        unproven = report.split("## Unproven\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("export writes a csv", unproven)
        self.assertIn("tests.T.test_export did not pass on FEATURE's first run", unproven)

    def test_suite_check_without_junit_is_unproven(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        code, stdout, stderr, results = judged_with_suite(self, check_findings([checked_path(check)]), suite_record(None))
        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["export writes a csv"])
        self.assertIn("records no test ids", report)

    def test_neighbour_suite_check_needs_core_to_pass(self):
        check = {"kind": "suite", "why": "test_totals asserts the totals", "tests": ["tests.T.test_totals"]}
        paths = [
            checked_path(DIRECT_CHECK),
            {**checked_path(check, kind="neighbour", name="report totals match"), "core": "passed"},
        ]
        code, stdout, stderr, results = judged_with_suite(
            self,
            check_findings(paths),
            suite_record(
                {"passed": ["tests.T.test_totals"], "failed": []},
                {"passed": [], "failed": ["tests.T.test_totals"]},
            ),
        )
        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["unproven"], ["report totals match"])
        self.assertIn("tests.T.test_totals did not pass on core's first run", report)

    def test_carried_path_without_check_is_accepted(self):
        carried = {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": ["previous/evidence/import.txt"], "status": "passed", "retry": None, "core": None, "trials": None}
        plan = {"full": False, "changed": ["src/exporter.py"], "retest": [], "surfaces": ["cli"], "carried": ["import reads the csv back"], "carried_paths": [carried]}
        code, stdout, stderr, results = lighthouse_verdict(
            self,
            check_findings([checked_path(DIRECT_CHECK), carried]),
            plan,
            files=["evidence/export.txt", "previous/evidence/import.txt"],
        )
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")

    def test_report_lists_each_path_check(self):
        code, stdout, stderr, results = lighthouse_verdict(
            self,
            check_findings([checked_path({"kind": "drive", "why": "the outcome is on screen"})]),
            files=["evidence/export.txt"],
        )
        self.assertEqual(code, 0, stderr)
        _, report = verdict_line(self, stdout, results)
        path_lines = [line for line in report.splitlines() if line.startswith("- export writes a csv")]
        self.assertEqual(len(path_lines), 1)
        self.assertIn("drive", path_lines[0])
        self.assertIn("the outcome is on screen", path_lines[0])

    def test_a_flaky_test_cannot_prove_a_path(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        suite = suite_record({"passed": [], "failed": ["tests.T.test_export"]})
        suite = {**suite, "flaky": ["tests.T.test_export"], "feature": {**suite["feature"], "rerun_minutes": 1}}
        code, stdout, stderr, results = judged_with_suite(self, check_findings([checked_path(check)], suite), suite)
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["export writes a csv"])

    def test_passed_ids_come_from_suite_json_not_findings(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        claimed = {
            "result": "passed",
            "reason": None,
            "failures": [],
            "pre_existing": [],
            "flaky": [],
            "core": None,
            "feature": {"tests": {"passed": ["tests.T.test_export"], "failed": []}},
        }
        code, stdout, stderr, results = judged_with_suite(
            self,
            check_findings([checked_path(check)], claimed),
            suite_record({"passed": [], "failed": ["tests.T.test_export"]}),
        )
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["unproven"], ["export writes a csv"])

    def test_suite_check_never_hides_a_confirmed_failure(self):
        check = {"kind": "suite", "why": "test_export asserts the header row", "tests": ["tests.T.test_export"]}
        failing = {**checked_path(check), "status": "failed", "retry": "failed"}
        code, stdout, stderr, results = judged_with_suite(
            self,
            check_findings([checked_path(DIRECT_CHECK, name="import reads the csv back"), failing]),
            suite_record(None),
        )
        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "failures")
        self.assertEqual(line["failures"], ["export writes a csv"])


class VerdictTest(unittest.TestCase):
    def test_blocked_line_needs_no_results_folder(self):
        env = scratch.environment(scratch.make_home(self))
        code, stdout, stderr = scratch.run_lighthouse(["verdict", "--blocked", "the results folder is inside the checkout"], env)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(
            json.loads(stdout.strip().splitlines()[-1]),
            {
                "verdict": "blocked",
                "failures": [],
                "unproven": [],
                "flaky": [],
                "tokens": 0,
                "minutes": 0,
                "pr": None,
                "reason": "the results folder is inside the checkout",
            },
        )
        self.assertIn("the results folder is inside the checkout", stderr)

    def test_takes_a_results_folder_or_a_blocked_reason(self):
        env = scratch.environment(scratch.make_home(self))
        for arguments in ([], ["--blocked", " "]):
            code, _, _ = scratch.run_lighthouse(["verdict", *arguments], env)
            self.assertEqual(code, 2, arguments)

    def test_green(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": ["evidence/import.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "settings page loads", "kind": "neighbour", "surface": "web page", "expected": "the page renders", "evidence": [], "status": "unproven", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "sync api lists items", "kind": "neighbour", "surface": "HTTP API", "expected": "the same list on both builds", "evidence": [], "status": "unproven", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 12000, "minutes": 4.5},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertEqual(line["unproven"], ["settings page loads", "sync api lists items"])
        self.assertEqual(line["failures"], [])
        self.assertEqual((line["tokens"], line["minutes"], line["pr"]), (12000, 4.5, None))
        self.assertIn("evidence/export.txt", report)
        self.assertIn("a csv with a header row", report)

    def test_failures(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "report totals match", "kind": "neighbour", "surface": "cli", "expected": "the same totals on both builds", "evidence": ["evidence/totals-feature.txt", "evidence/totals-core.txt"], "status": "failed", "retry": "failed", "core": "passed", "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 9000, "minutes": 3},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "failures")
        self.assertEqual(line["failures"], ["report totals match"])
        self.assertIn("evidence/totals-core.txt", report)

    def test_a_neighbour_failing_every_trial_on_both_builds_is_pre_existing(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "model names the file", "kind": "neighbour", "surface": "skill", "expected": "a file name", "evidence": ["evidence/names.txt"], "status": "failed", "retry": None, "core": "failed", "check": DIRECT_CHECK, "trials": {"count": 3, "feature_passed": 0, "core_passed": 0}},
                {"name": "model sums the rows", "kind": "neighbour", "surface": "skill", "expected": "the total", "evidence": ["evidence/sums.txt"], "status": "failed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": {"count": 3, "feature_passed": 0, "core_passed": None}},
            ],
            "spend": {"tokens": 5000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertEqual(line["flaky"], [])
        self.assertEqual(line["unproven"], ["model sums the rows"])
        pre_existing = report.split("## Pre-existing\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("model names the file", pre_existing)

    def test_a_neighbour_passing_every_feature_trial_is_proven_with_no_core_trial(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "model names the file", "kind": "neighbour", "surface": "skill", "expected": "a file name", "evidence": ["evidence/names.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": {"count": 3, "feature_passed": 3, "core_passed": None}},
            ],
            "spend": {"tokens": 5000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertEqual(line["unproven"], [])
        self.assertEqual(line["failures"], [])

    def test_a_flaky_new_path_never_blocks(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export-1.txt", "evidence/export-2.txt"], "status": "failed", "retry": "passed", "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 5000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")
        self.assertEqual(line["flaky"], ["export writes a csv"])
        self.assertEqual(line["failures"], [])
        self.assertFalse(os.path.exists(os.path.join(results, "flaky-failures.json")))

    def test_blocked(self):
        findings = {
            "version": 1,
            "suite": {"result": "blocked", "reason": "build: npm run build exited 1", "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 3000, "minutes": 1},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "blocked")
        self.assertEqual(line["reason"], "the suite is blocked: build: npm run build exited 1")

    def test_a_skipped_suite_leaves_the_verdict_to_the_paths(self):
        skipped = {
            "result": "skipped",
            "reason": "the caller runs the project's suite (--no-suite); lighthouse drove the product only",
            "failures": [],
            "pre_existing": [],
            "flaky": [],
            "core": None,
            "feature": None,
        }
        findings = check_findings([checked_path(DIRECT_CHECK)], suite=skipped)
        results = results_folder(self, ["evidence/export.txt"])
        write_json(results, "suite.json", skipped)
        write_json(results, "findings.json", findings)

        with mock.patch.dict(os.environ, {"HOME": scratch.make_home(self)}):
            judgement = verdict.judged_run(results)

        self.assertEqual(verdict.verdict_of(judgement), "green")
        self.assertEqual(verdict.verdict_line(judgement)["failures"], [])

    def test_a_blocked_verdict_names_every_blocked_part_on_one_line(self):
        findings = {
            "version": 1,
            "suite": {"result": "blocked", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "blocked", "reason": "start: port never opened\n  after 30 tries "},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": [], "status": "unproven", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 3000, "minutes": 1},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(
            line["reason"],
            "the suite is blocked: no reason given; the FEATURE build is blocked: start: port never opened after 30 tries",
        )

    def test_unproven(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "camera captures a photo", "kind": "new", "surface": "device", "expected": "a saved photo", "evidence": [], "status": "unproven", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "gallery lists photos", "kind": "neighbour", "surface": "web page", "expected": "the same list on both builds", "evidence": ["evidence/gallery.png"], "status": "passed", "retry": None, "core": "passed", "check": DIRECT_CHECK, "trials": None},
                {"name": "upload api accepts a file", "kind": "neighbour", "surface": "HTTP API", "expected": "201 on both builds", "evidence": ["evidence/upload.json"], "status": "passed", "retry": None, "core": "passed", "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 7000, "minutes": 2.5},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["camera captures a photo"])

    def assert_unproven_entries(self, results, line, expected):
        with open(os.path.join(results, "unproven.json"), encoding="utf-8") as handle:
            entries = json.load(handle)
        self.assertEqual(entries, expected)
        self.assertEqual([entry["name"] for entry in entries], line["unproven"])

    def test_each_unproven_name_states_its_cause_and_need(self):
        account = {"cause": "owner", "needs": "a signed-in staff account"}
        phone = {"cause": "owner", "needs": "a phone with a camera"}
        sign_in = {"cause": "profile", "needs": "a sign_in command that signs in"}
        unproven = {"status": "unproven", "evidence": []}
        paths = [
            {**checked_path(DIRECT_CHECK, name="staff export"), **unproven, "unproven": sign_in},
            {**checked_path(DIRECT_CHECK, "neighbour", "staff list"), **unproven, "surface": "web", "unproven": account},
            {**checked_path(DIRECT_CHECK, "neighbour", "photo list"), **unproven, "surface": "web", "unproven": phone},
        ]
        results = results_folder(self)
        write_json(results, "plan.json", {"checks": [], "neighbours": ["web"], "reach": {"cli": False}})

        code, stdout, stderr, _ = verdict_in(self, results, check_findings(paths))

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assert_unproven_entries(
            results,
            line,
            [
                {"name": "staff export", "reason": "surface cli did not answer its reach command this run", **sign_in},
                {"name": "staff list", "reason": DIRECT_CHECK["why"], **account},
                {"name": "photo list", "reason": DIRECT_CHECK["why"], **phone},
                {
                    "name": "neighbour web",
                    "reason": "no neighbour path on it was proven",
                    "cause": "owner",
                    "needs": "a signed-in staff account; a phone with a camera",
                },
            ],
        )
        section = report.split("## Unproven\n", 1)[1].split("\n## ", 1)[0]
        for need in (sign_in, account, phone):
            self.assertIn("needs from the {cause}: {needs}".format(**need), section)

    def test_an_unproven_name_with_no_stated_cause_has_a_null_cause(self):
        account = {"cause": "owner", "needs": "a signed-in staff account"}
        sign_in = {"cause": "profile", "needs": "a sign_in command that signs in"}
        unproven = {"status": "unproven", "evidence": []}
        paths = [
            {**checked_path(DIRECT_CHECK, name="export unstated"), **unproven},
            {**checked_path(DIRECT_CHECK, name="export unevidenced"), "evidence": [], "unproven": account},
            {**checked_path(DIRECT_CHECK, "neighbour", "web staff"), **unproven, "surface": "web", "unproven": account},
            {**checked_path(DIRECT_CHECK, "neighbour", "web guest"), **unproven, "surface": "web", "unproven": sign_in},
            {**checked_path(DIRECT_CHECK, "neighbour", "api staff"), **unproven, "surface": "api", "unproven": account},
            {**checked_path(DIRECT_CHECK, "neighbour", "api guest"), **unproven, "surface": "api"},
        ]
        suite = {**check_findings([])["suite"], "result": "unproven", "reason": "no report"}
        results = results_folder(self)
        plan = {"checks": [{"id": "C1.1", "kind": "exact", "trials": 1}], "neighbours": ["web", "api", "docs"], "reach": {}}
        write_json(results, "plan.json", plan)

        code, stdout, stderr, _ = verdict_in(self, results, check_findings(paths, suite), RETEST_PLAN)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        unstated = {"cause": None, "needs": None}
        why = DIRECT_CHECK["why"]
        no_neighbour = "no neighbour path on it was proven"
        self.assert_unproven_entries(
            results,
            line,
            [
                {"name": "C1.1", "reason": "runs 0 of 1 required (0 pass, 0 fail, 0 could-not-run)", **unstated},
                {"name": "export unstated", "reason": why, **unstated},
                {"name": "export unevidenced", "reason": "no evidence", **unstated},
                {"name": "web staff", "reason": why, **account},
                {"name": "web guest", "reason": why, **sign_in},
                {"name": "api staff", "reason": why, **account},
                {"name": "api guest", "reason": why, **unstated},
                {"name": "neighbour web", "reason": no_neighbour, **unstated},
                {"name": "neighbour api", "reason": no_neighbour, **unstated},
                {"name": "neighbour docs", "reason": no_neighbour, **unstated},
                {"name": "suite: no report", "reason": "no report", **unstated},
                {
                    "name": "import reads the csv back",
                    "reason": "planned for retest but not driven again",
                    **unstated,
                },
            ],
        )

    def test_an_unproven_suite_makes_the_verdict_unproven_and_is_listed(self):
        reason = "the suite failed on core and on FEATURE and writes no JUnit report"
        findings = {
            "version": 1,
            "suite": {"result": "unproven", "reason": reason, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 7000, "minutes": 2.5},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["suite: " + reason])
        self.assertIn("Result: unproven; " + reason, report)
        self.assertIn("- suite: " + reason, report.split("## Unproven", 1)[1].split("## ", 1)[0])

    def test_a_confirmed_failure_outranks_an_unproven_suite(self):
        findings = {
            "version": 1,
            "suite": {"result": "unproven", "reason": "no report", "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "failed", "retry": "failed", "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 7000, "minutes": 2.5},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "failures")
        self.assertEqual(line["unproven"], ["suite: no report"])

    def test_refuses_malformed_findings(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "spend": {"tokens": 1000, "minutes": 1},
        }

        code, _, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 2)
        self.assertIn("paths", stderr)
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_blocked_when_feature_does_not_start(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "blocked", "reason": "start: port never opened"},
            "paths": [
                {"name": "dashboard shows totals", "kind": "new", "surface": "web page", "expected": "the totals panel", "evidence": [], "status": "unproven", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 4000, "minutes": 1.5},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "blocked")
        self.assertEqual(line["reason"], "the FEATURE build is blocked: start: port never opened")
        self.assertIn("start: port never opened", report)

    def test_missing_retest_path_is_unproven(self):
        plan = {"full": False, "changed": ["src/importer.py"], "retest": ["import reads the csv back"], "surfaces": ["cli"], "carried": [], "carried_paths": []}
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "gallery lists photos", "kind": "neighbour", "surface": "web page", "expected": "the same list on both builds", "evidence": ["evidence/gallery.png"], "status": "passed", "retry": None, "core": "passed", "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 6000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings, plan)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["import reads the csv back"])

    def test_retest_path_with_only_copied_evidence_is_unproven(self):
        plan = {"full": False, "changed": ["src/importer.py"], "retest": ["import reads the csv back"], "surfaces": ["cli"], "carried": [], "carried_paths": []}
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": ["previous/evidence/import.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 6000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings, plan)

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["import reads the csv back"])

    def test_retest_path_driven_again_counts(self):
        plan = {"full": False, "changed": ["src/importer.py"], "retest": ["import reads the csv back"], "surfaces": ["cli"], "carried": [], "carried_paths": []}
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": ["evidence/import.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 6000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings, plan, files=["evidence/export.txt", "evidence/import.txt"])

        self.assertEqual(code, 0, stderr)
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")

    def test_no_plan_judges_as_before(self):
        findings = {
            "version": 1,
            "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
            "build": {"result": "ok", "reason": None},
            "paths": [
                {"name": "export writes a csv", "kind": "new", "surface": "cli", "expected": "a csv with a header row", "evidence": ["evidence/export.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
                {"name": "import reads the csv back", "kind": "new", "surface": "cli", "expected": "the same rows", "evidence": ["evidence/import.txt"], "status": "passed", "retry": None, "core": None, "check": DIRECT_CHECK, "trials": None},
            ],
            "spend": {"tokens": 6000, "minutes": 2},
        }

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 0, stderr)
        self.assertFalse(os.path.exists(os.path.join(results, "retest.json")))
        line, _ = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "green")

    def assert_retest_not_driven(self, results, evidence):
        code, stdout, stderr, _ = verdict_in(self, results, retest_findings(evidence), RETEST_PLAN)

        self.assertEqual(code, 0, stderr)
        line, report = verdict_line(self, stdout, results)
        self.assertEqual(line["verdict"], "unproven")
        self.assertEqual(line["unproven"], ["import reads the csv back"])
        self.assertIn("import reads the csv back: planned for retest but not driven again", report)

    def test_retest_path_passed_with_no_evidence_is_unproven(self):
        self.assert_retest_not_driven(results_folder(self, ["evidence/export.txt"]), [])

    def test_retest_path_with_copied_evidence_spelled_from_dot_is_unproven(self):
        results = results_folder(self, ["evidence/export.txt", "previous/evidence/import.txt"])
        self.assert_retest_not_driven(results, ["./previous/evidence/import.txt"])

    def test_retest_path_with_evidence_spelled_absolute_is_refused(self):
        results = results_folder(self, ["evidence/export.txt", "previous/evidence/import.txt"])
        absolute = os.path.join(results, "previous", "evidence", "import.txt")

        code, stdout, _, _ = verdict_in(self, results, retest_findings([absolute]), RETEST_PLAN)

        self.assertEqual(code, 2, stdout)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/paths/1/evidence/0")
        self.assertIn("h14-lighthouse-findings", printed["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_retest_path_whose_evidence_is_not_in_the_results_folder_is_unproven(self):
        self.assert_retest_not_driven(results_folder(self, ["evidence/export.txt"]), ["evidence/import.txt"])

    def test_retest_path_with_evidence_linked_into_previous_is_unproven(self):
        results = results_folder(self, ["evidence/export.txt", "previous/evidence/import.txt"])
        os.symlink(os.path.join(results, "previous", "evidence", "import.txt"), os.path.join(results, "evidence", "import.txt"))
        self.assert_retest_not_driven(results, ["evidence/import.txt"])

    @unittest.skipUnless(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "TEST_VERDICT.PY")), "the file system tells letter case apart")
    def test_retest_path_with_copied_evidence_spelled_in_capitals_is_unproven(self):
        results = results_folder(self, ["evidence/export.txt", "previous/evidence/import.txt"])
        self.assert_retest_not_driven(results, ["PREVIOUS/evidence/import.txt"])



def h14_findings(**changes):
    return {**check_findings([checked_path(DIRECT_CHECK)]), **changes}


class ProducerCheckTest(unittest.TestCase):
    def test_blocked_reason_spanning_two_lines_is_refused(self):
        results = scratch.temporary_folder(self, "lh-results-")
        env = scratch.environment(scratch.make_home(self))

        code, stdout, stderr = scratch.run_lighthouse(
            ["verdict", "--blocked", "the build stopped\nat step two", "--results", results], env
        )

        self.assertEqual(code, 2, stderr)
        printed = json.loads(stdout.strip().splitlines()[-1])
        self.assertEqual(sorted(printed), ["error"])
        self.assertIn("h13-lighthouse-verdict-line", printed["error"])
        self.assertIn("the blocked line", printed["error"])
        self.assertIn("/reason", printed["error"])
        self.assertEqual(os.listdir(results), [])

    def test_a_verdict_line_breaking_h13_writes_neither_file(self):
        suite = {"result": "failures", "reason": None, "failures": ["tests.T\ntest_export"], "pre_existing": [], "flaky": [], "core": None, "feature": None}

        code, stdout, stderr, results = lighthouse_verdict(self, h14_findings(suite=suite))

        self.assertEqual(code, 2, stderr)
        printed = json.loads(stdout.strip().splitlines()[-1])
        self.assertIn("h13-lighthouse-verdict-line", printed["error"])
        self.assertIn("verdict.json with the verdict line", printed["error"])
        self.assertIn("/failures/0", printed["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))
        self.assertFalse(os.path.exists(os.path.join(results, "report.md")))


class ConsumerCheckTest(unittest.TestCase):
    def test_a_path_key_h14_does_not_define_is_refused(self):
        findings = h14_findings(paths=[{**checked_path(DIRECT_CHECK), "note": "seen twice"}])

        code, stdout, stderr, results = lighthouse_verdict(self, findings)

        self.assertEqual(code, 2, stderr)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/paths/0/note")
        self.assertIn("findings.json from the lighthouse:test child session fails h14-lighthouse-findings", printed["error"])
        self.assertIn("note", printed["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_suite_entries_are_test_ids_only(self):
        suite = {"result": "failures", "reason": None, "failures": [{"id": "tests.T.test_export"}], "pre_existing": [], "flaky": [], "core": None, "feature": None}

        code, stdout, stderr, results = lighthouse_verdict(self, h14_findings(suite=suite))

        self.assertEqual(code, 2, stderr)
        self.assertEqual(json.loads(stdout)["key"], "#/suite/failures/0")
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_every_h14_error_is_named(self):
        findings = h14_findings(build={"result": "maybe", "reason": None}, spend={"tokens": -1, "minutes": 1})

        code, stdout, stderr, _ = lighthouse_verdict(self, findings)

        self.assertEqual(code, 2, stderr)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/build/result")
        self.assertIn("#/build/result enum", printed["error"])
        self.assertIn("#/spend/tokens minimum", printed["error"])

    def test_trials_passing_more_often_than_they_ran_are_refused(self):
        path = {**checked_path(DIRECT_CHECK), "trials": {"count": 2, "feature_passed": 3, "core_passed": None}}

        code, stdout, stderr, _ = lighthouse_verdict(self, h14_findings(paths=[path]))

        self.assertEqual(code, 2, stderr)
        self.assertEqual(json.loads(stdout)["key"], "#/paths/0/trials/feature_passed")

    def test_evidence_linked_out_of_the_results_folder_is_refused(self):
        results = results_folder(self, [])
        outside = scratch.temporary_folder(self, "lh-outside-")
        with open(os.path.join(outside, "export.txt"), "w", encoding="utf-8") as handle:
            handle.write("export\n")
        os.symlink(os.path.join(outside, "export.txt"), os.path.join(results, "evidence", "export.txt"))

        code, stdout, stderr, _ = verdict_in(self, results, h14_findings())

        self.assertEqual(code, 2, stderr)
        self.assertEqual(json.loads(stdout)["key"], "#/paths/0/evidence/0")
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))

    def test_a_check_id_planned_twice_is_refused(self):
        results = results_folder(self, ["evidence/export.txt"])
        plan = {"checks": [{"id": "C2.4", "kind": "exact", "trials": 1}, {"id": "C2.4", "kind": "judged", "trials": 3}], "neighbours": [], "reach": {}}
        write_json(results, "plan.json", plan)

        code, stdout, stderr, _ = verdict_in(self, results, h14_findings())

        self.assertEqual(code, 2, stderr)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/checks/1/id")
        self.assertIn("C2.4", printed["error"])
        self.assertIn("plan.json from lighthouse execute", printed["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "verdict.json")))


class MixedRunsTest(unittest.TestCase):
    def test_check_that_failed_then_could_not_run_is_unproven(self):
        results = k3.results_folder(self)
        failed = k3.write_evidence(results, "evidence/checks/C1.1-1.log")
        stopped = k3.write_evidence(results, "evidence/checks/C1.1-2.log")
        k3.write_json(results, "plan.json", k3.plan_with([k3.exact_check()]))
        k3.write_checks(results, [k3.k3_result("fail", [failed]), k3.k3_result("could-not-run", [stopped])])
        line = k3.run_verdict(self, results)
        self.assertEqual(line["verdict"], "unproven", line)
        self.assertIn("C1.1", line["unproven"])
        self.assertNotIn("C1.1", line["failures"])


class ReportEvidenceTest(unittest.TestCase):
    def test_the_report_links_each_evidence_file(self):
        path = {**checked_path(DIRECT_CHECK), "evidence": ["evidence/open a.png", "evidence/open-a.log"]}
        linked = verdict.path_line(path, "passed", None)
        self.assertIn(
            "evidence: [evidence/open a.png](evidence/open%20a.png), [evidence/open-a.log](evidence/open-a.log)", linked
        )
        self.assertTrue(verdict.path_line({**path, "evidence": []}, "passed", None).endswith("evidence: none"))


if __name__ == "__main__":
    unittest.main()
