import datetime
import glob
import json
import os
import unittest
from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple
from unittest import mock

from lighthouse_tool import metrics_writer, run_record, spend
from tests import real_claude, scratch
from tests.accept_support import H13, json_lines, last_json, read_bytes, read_json, referee_form_errors

ENVELOPE = ["v", "ts", "plugin", "plugin_version", "kind", "event", "run", "parent", "session", "repo"]
REPO_FOLDER = "work"
STAMPED = r"\.\d{8}T\d{6}Z"
FEATURE = "feat/x"
MISSING_SESSION = "s-missing"
SHARED_SIGNED_OUT = "run_record_signed_out_launch"
EARLIEST = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
SPEND_KINDS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
TRUNCATED_MARKS = '{"step": "suite", "build": null, "path": null, "folder": null, "edge": "start", "time": "2026-10-16T10:00:00Z"}\n{"step": "suite", "edge": "en'
TYPE_CHECKS = {
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "null": lambda value: value is None,
}


class Refusing(NamedTuple):
    home: str
    store: str
    wrapper: str


def refusing(test: unittest.TestCase) -> Refusing:
    folder = scratch.temporary_folder(test, "lh-wrapper-")
    target = real_claude.installed_claude(os.environ) or os.path.join(folder, "absent")
    return Refusing(scratch.make_home(test), scratch.temporary_folder(test, "lh-store-"), real_claude.write_wrapper(folder, target))


def refused_launch(setup: Refusing, flags: Sequence[str], env: Optional[Mapping[str, str]] = None) -> Tuple[int, str, str]:
    environment = {**scratch.environment(setup.home, setup.wrapper), "PLUGIN_METRICS_DIR": setup.store, **(env or {})}
    return scratch.run_lighthouse(["launch", *flags], environment)


def inside_flags(repo: str, feature: str = FEATURE, extra: Sequence[str] = ()) -> List[str]:
    return ["--repo", repo, "--core", "main", "--feature", feature, "--results", os.path.join(repo, "results"), *extra]


def kind_paths(store: str, kind: str) -> List[str]:
    return sorted(glob.glob(os.path.join(store, "plugin=lighthouse", "kind=" + kind, "repo=*", "*")))


def store_folder(store: str, kind: str, repo: str) -> str:
    return os.path.join(store, "plugin=lighthouse", "kind=" + kind, "repo=" + repo)


def files_in(folder: str) -> List[str]:
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def events(store: str) -> List[Dict[str, Any]]:
    return [line for path in kind_paths(store, "event") for line in json_lines(path)]


def summaries(store: str) -> List[Dict[str, Any]]:
    return [line for path in kind_paths(store, "summary") for line in json_lines(path)]


def store_lines(store: str) -> List[Dict[str, Any]]:
    return events(store) + summaries(store)


def only_summary(test: unittest.TestCase, store: str) -> Dict[str, Any]:
    found = summaries(store)
    test.assertEqual(len(found), 1, [line.get("run") for line in found])
    return found[0]


def newest_summary(store: str) -> Dict[str, Any]:
    return max(summaries(store), key=lambda line: line["started"])


def signed_out_launch(
    store: Optional[str] = None, env: Optional[Mapping[str, str]] = None, repo: Optional[str] = None
) -> real_claude.Launch:
    wrapper = real_claude.write_wrapper(real_claude.scratch_folder("lh-real-wrapper-"), real_claude.require_claude())
    chosen = store if store is not None else real_claude.scratch_folder("lh-real-store-")
    home = real_claude.scratch_folder("lh-real-home-")
    environment = {**real_claude.signed_out_environment(wrapper, chosen, home), **(env or {})}
    return real_claude.run_launch(environment, repo if repo is not None else real_claude.feature_repo())


def shared_signed_out_launch() -> real_claude.Launch:
    return real_claude.shared(
        SHARED_SIGNED_OUT, lambda: signed_out_launch(env={metrics_writer.SESSION_VARIABLE: MISSING_SESSION})
    )


def is_number(value: Any) -> bool:
    return TYPE_CHECKS["number"](value)


def child_record(launch: real_claude.Launch) -> Dict[str, Any]:
    return read_json(os.path.join(launch.results, "child.json"))


def recorded_in_process(test: unittest.TestCase, results: str, session: Optional[str], line: str) -> Dict[str, Any]:
    store = scratch.temporary_folder(test, "lh-store-")
    environ = {metrics_writer.ROOT_VARIABLE: store, **({metrics_writer.SESSION_VARIABLE: session} if session else {})}
    fields = {"core": "main", "feature": FEATURE, "results": results, "retest": False, "final": False, "spec": False}
    recording = run_record.Recording(
        REPO_FOLDER, metrics_writer.run_id("feat-x", EARLIEST), EARLIEST, "0.0.0", environ, fields, ()
    )
    test.assertEqual(run_record.finished(recording, results, run_record.Ending(line, None, 0, session)), ())
    return only_summary(test, store)


def undescribed(label: str, value: Any, entry: Dict[str, Any]) -> List[str]:
    if value is None:
        return []
    kind = entry["type"]
    if kind == "enum":
        return [] if value in entry["values"] else ["{} is {!r}, not one of {}".format(label, value, entry["values"])]
    if not TYPE_CHECKS[kind](value):
        return ["{} is {!r}, not {}".format(label, value, kind)]
    if kind == "object" and "fields" in entry:
        return [
            problem
            for key, item in value.items()
            for problem in (
                undescribed("{}.{}".format(label, key), item, entry["fields"][key])
                if key in entry["fields"]
                else ["{}.{} is not described".format(label, key)]
            )
        ]
    if kind == "array" and "items" in entry:
        return [problem for index, item in enumerate(value) for problem in undescribed("{}[{}]".format(label, index), item, entry["items"])]
    return []


class RefusedRunRecordTest(unittest.TestCase):
    def test_parent_flag_wins(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, _, stderr = refused_launch(
            setup,
            inside_flags(repo, extra=["--parent", "pipeline/feat-a.20261001T100000Z"]),
            {"PLUGIN_METRICS_PARENT": "pipeline/other.20261001T100000Z"},
        )
        self.assertEqual(code, 2, stderr)
        lines = store_lines(setup.store)
        self.assertEqual([line["event"] for line in lines], ["run.start", "run.end", "run.summary"])
        for line in lines:
            self.assertEqual(line["parent"], "pipeline/feat-a.20261001T100000Z")
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_parent_and_session_from_environment(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, _, stderr = refused_launch(
            setup,
            inside_flags(repo),
            {"PLUGIN_METRICS_PARENT": "pipeline/other.20261001T100000Z", "CLAUDE_CODE_SESSION_ID": "s-1"},
        )
        self.assertEqual(code, 2, stderr)
        lines = store_lines(setup.store)
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertEqual(line["parent"], "pipeline/other.20261001T100000Z")
            self.assertEqual(line["session"], "s-1")
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_malformed_parent_is_left_out(self):
        for parent in ("<plugin>/<run>", "../../x' OR 1=1 --", "pipeline/" + "a" * 5000):
            with self.subTest(parent=parent[:40]):
                setup = refusing(self)
                repo, _ = scratch.make_repo(self)
                code, _, stderr = refused_launch(setup, inside_flags(repo, extra=["--parent", parent]))
                self.assertEqual(code, 2, stderr)
                self.assertEqual([line["parent"] for line in store_lines(setup.store)], [None, None, None])
                self.assertIn("--parent", stderr)
                self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_long_feature_cut_to_120(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, _, stderr = refused_launch(setup, inside_flags(repo, feature="a" * 200))
        self.assertEqual(code, 2, stderr)
        run = events(setup.store)[0]["run"]
        self.assertEqual(len(run), 120)
        self.assertRegex(run, "^a{103}" + STAMPED + "$")
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_catalogue_copied(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, _, stderr = refused_launch(setup, inside_flags(repo))
        self.assertEqual(code, 2, stderr)
        copied = read_json(os.path.join(setup.store, "plugin=lighthouse", "catalogue.json"))
        self.assertEqual(copied, read_json(os.path.join(scratch.ROOT, "lighthouse_tool", "catalogue.json")))
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_refusal_inside_repo_is_recorded(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, stdout, stderr = refused_launch(setup, inside_flags(repo))
        self.assertEqual(code, 2, stderr)
        self.assertIn("error", last_json(stdout))
        self.assertEqual([event["event"] for event in events(setup.store)], ["run.start", "run.end"])
        summary = only_summary(self, setup.store)
        self.assertEqual(summary["verdict"], "blocked")
        self.assertIn("is inside the repository", summary["reason"])
        self.assertIsNone(summary["child_exit"])
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_not_a_repository_writes_nothing(self):
        setup = refusing(self)
        plain = scratch.temporary_folder(self, "lh-plain-")
        results = os.path.join(scratch.temporary_folder(self, "lh-results-"), "results")
        code, _, stderr = refused_launch(setup, ["--repo", plain, "--core", "main", "--feature", FEATURE, "--results", results])
        self.assertEqual(code, 2, stderr)
        self.assertEqual(os.listdir(setup.store), [])
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_launch_refuses_previous_naming_the_results_folder(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        results = os.path.join(scratch.temporary_folder(self, "lh-results-"), "results")
        os.makedirs(results)
        for name in run_record.RESULTS_SOURCES:
            with open(os.path.join(results, name), "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"source": name}) + "\n")
        sources = {name: read_bytes(os.path.join(results, name)) for name in run_record.RESULTS_SOURCES}
        alias = os.path.join(scratch.temporary_folder(self, "lh-alias-"), "results")
        os.symlink(results, alias)
        spellings = {"same path": results, "trailing slash": results + os.sep, "symlink": alias}
        shapes = {
            "full flags": lambda previous: ["--repo", repo, "--core", "main", "--feature", FEATURE, "--results", results, "--previous", previous],
            "missing core": lambda previous: ["--repo", repo, "--feature", FEATURE, "--results", results, "--previous", previous],
        }
        for spelling, previous in spellings.items():
            for shape, flags in shapes.items():
                with self.subTest(spelling=spelling, shape=shape):
                    code, _, stderr = refused_launch(setup, flags(previous))
                    self.assertEqual(code, 2)
                    self.assertIn("--previous", stderr)
                    self.assertEqual({name: read_bytes(os.path.join(results, name)) for name in sources}, sources)
                    self.assertEqual(real_claude.calls(setup.wrapper), [])
                    latest = newest_summary(setup.store)
                    self.assertEqual(latest["verdict"], "blocked")
                    self.assertIn("--previous", latest["reason"])
                    self.assertIsNone(latest["child_exit"])

    def test_caller_transcript_missing_gives_null(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        code, _, stderr = refused_launch(setup, inside_flags(repo), {metrics_writer.SESSION_VARIABLE: MISSING_SESSION})
        self.assertEqual(code, 2, stderr)
        summary = only_summary(self, setup.store)
        self.assertEqual(summary["session"], MISSING_SESSION)
        self.assertIsNone(summary["caller"])
        self.assertIsNone(summary["usd"])
        self.assertTrue(TYPE_CHECKS["integer"](summary["messages"]), summary["messages"])
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_launch_prunes_old_runs(self):
        setup = refusing(self)
        repo, _ = scratch.make_repo(self)
        name = os.path.basename(repo)
        environ = {"HOME": setup.home, "PLUGIN_METRICS_DIR": setup.store}
        starts = [datetime.datetime(2026, 10, 1, 0, minute // 60, minute % 60, tzinfo=datetime.timezone.utc) for minute in range(100)]
        earlier = [metrics_writer.run_id("feat-x", start) for start in starts]
        for run, start in zip(earlier, starts):
            self.assertIsNone(metrics_writer.append_event("lighthouse", "0.3.0", name, run, "run.start", {}, environ=environ, now=start))
        other = metrics_writer.run_id("feat-y", starts[0])
        self.assertIsNone(
            metrics_writer.append_event("lighthouse", "0.3.0", "other-repo", other, "run.start", {}, environ=environ, now=starts[0])
        )
        other_path = os.path.join(store_folder(setup.store, "event", "other-repo"), other + ".jsonl")
        other_bytes = read_bytes(other_path)
        code, _, stderr = refused_launch(setup, inside_flags(repo))
        self.assertEqual(code, 2, stderr)
        remaining = files_in(store_folder(setup.store, "event", name))
        self.assertNotIn(earlier[0] + ".jsonl", remaining)
        self.assertEqual(len(remaining), 100)
        written = files_in(store_folder(setup.store, "summary", name))
        self.assertEqual(len(written), 1)
        self.assertIn(written[0][: -len(".json")] + ".jsonl", remaining)
        self.assertNotIn(written[0][: -len(".json")], earlier)
        self.assertEqual(read_bytes(other_path), other_bytes)
        self.assertEqual(real_claude.calls(setup.wrapper), [])

    def test_session_id_outside_the_projects_folder_is_not_read(self):
        home = scratch.make_home(self)
        projects = os.path.join(home, ".claude", "projects", "-caller-project")
        os.makedirs(projects)
        outside = os.path.join(scratch.temporary_folder(self, "lh-outside-"), "s")
        with open(outside + ".jsonl", "w", encoding="utf-8") as handle:
            handle.write("{}\n")
        with open(os.path.join(home, "s.jsonl"), "w", encoding="utf-8") as handle:
            handle.write("{}\n")
        with mock.patch.dict(os.environ, {"HOME": home}):
            for session in (outside, "../../s", ".."):
                with self.subTest(session=session):
                    self.assertIsNone(run_record.caller_transcript(session))


class SignedOutRunRecordTest(unittest.TestCase):
    def test_missing_sources_are_null(self):
        real_claude.require_claude()
        launch = shared_signed_out_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        summary = only_summary(self, launch.store)
        self.assertEqual(summary["verdict"], "blocked")
        for key in ("core_commit", "feature_commit", "build", "suite", "paths"):
            self.assertIsNone(summary[key], key)

    def test_records_written_before_launch_json(self):
        real_claude.require_claude()
        launch = shared_signed_out_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        launched = os.stat(os.path.join(launch.results, "launch.json")).st_mtime_ns
        written = kind_paths(launch.store, "summary") + kind_paths(launch.store, "event")
        self.assertEqual(len(written), 2, written)
        for path in written:
            self.assertLessEqual(os.stat(path).st_mtime_ns, launched, path)

    def test_written_keys_are_described(self):
        real_claude.require_claude()
        launch = shared_signed_out_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        catalogue = read_json(os.path.join(launch.store, "plugin=lighthouse", "catalogue.json"))
        lines = store_lines(launch.store)
        self.assertEqual([line["event"] for line in lines], ["run.start", "run.end", "run.summary"])
        for line in lines:
            described = (
                catalogue["summary"]["fields"] if line["kind"] == "summary" else catalogue["events"][line["event"]]["fields"]
            )
            problems = [
                problem
                for key, value in line.items()
                if key not in ENVELOPE
                for problem in (undescribed(key, value, described[key]) if key in described else [key + " is not described"])
            ]
            self.assertEqual(problems, [], line["event"])

    def test_lines_meet_the_line_schema(self):
        real_claude.require_claude()
        launch = shared_signed_out_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        schema = read_json(os.path.join(scratch.ROOT, "metrics", "schema", "line.schema.json"))
        required = schema["required"]
        lines = store_lines(launch.store)
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertEqual(list(line)[: len(required)], required)
            for key in required:
                rule = schema["properties"][key]
                kinds = rule["type"] if isinstance(rule["type"], list) else [rule["type"]]
                value = line[key]
                self.assertTrue(any(TYPE_CHECKS[kind](value) for kind in kinds), "{} is {!r}".format(key, value))
                if isinstance(value, str) and "pattern" in rule:
                    self.assertRegex(value, rule["pattern"])
                if isinstance(value, str) and "enum" in rule:
                    self.assertIn(value, rule["enum"])
                if isinstance(value, str) and "maxLength" in rule:
                    self.assertLessEqual(len(value), rule["maxLength"])

    def test_unwritable_store_keeps_the_run(self):
        real_claude.require_claude()
        store = os.path.join(real_claude.scratch_folder("lh-real-store-file-"), "store")
        with open(store, "w", encoding="utf-8") as handle:
            handle.write("not a folder\n")
        launch = signed_out_launch(store=store)
        self.assertEqual(launch.code, 0, launch.stderr)
        line = last_json(launch.stdout)
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)
        self.assertTrue(os.path.isfile(os.path.join(launch.results, "child.json")))
        self.assertIn("metrics not written: ", launch.stderr)


class SignedInRunRecordTest(unittest.TestCase):
    def assert_summary_follows_line(self, summary: Dict[str, Any], line: Dict[str, Any], results: str) -> None:
        self.assertEqual(summary["verdict"], line["verdict"])
        if referee_form_errors(H13, "verdict", line) == ():
            self.assertIsNone(summary["reason"])
            for key in ("failures", "unproven", "flaky"):
                self.assertEqual(summary[key], len(line[key]), key)
            findings = os.path.join(results, "findings.json")
            if os.path.isfile(findings):
                named = [path["name"] for path in read_json(findings)["paths"]]
                self.assertEqual([path["name"] for path in summary["paths"]], named)
        else:
            self.assertEqual(referee_form_errors(H13, "blocked", line), ())
            self.assertEqual(summary["reason"], line["reason"])

    def assert_spent(self, spent: Dict[str, Any]) -> None:
        self.assertTrue(is_number(spent["usd"]) and spent["usd"] >= 0, spent["usd"])
        self.assertEqual(sorted(spent["tokens"]), sorted(SPEND_KINDS))
        for kind, count in spent["tokens"].items():
            self.assertTrue(TYPE_CHECKS["integer"](count) and count >= 0, (kind, count))

    def test_green_run_summary(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        summary = only_summary(self, launch.store)
        self.assert_summary_follows_line(summary, last_json(launch.stdout), launch.results)
        child = child_record(launch)
        self.assertEqual(summary["child_exit"], child["exit"])
        self.assertEqual(summary["child_session"], child["session_id"])
        self.assertEqual(summary["spend_scope"], "own")
        self.assertIs(summary["imported"], False)

    def test_summary_counts_child_and_caller(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        summary = only_summary(self, launch.store)
        self.assert_summary_follows_line(summary, last_json(launch.stdout), launch.results)
        self.assert_spent(summary)
        self.assertGreater(summary["messages"], 0)
        spending = [model["model"] for model in summary["models"] if any(model["tokens"].values())]
        self.assertEqual(spending, [real_claude.SONNET])
        sonnet = next(model for model in summary["models"] if model["model"] == real_claude.SONNET)
        self.assert_spent(sonnet)
        self.assertIsNotNone(summary["caller"])
        self.assert_spent(summary["caller"])
        self.assertTrue(TYPE_CHECKS["integer"](summary["caller"]["messages"]) and summary["caller"]["messages"] >= 0)

    def test_steps_and_drives_from_marks(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        summary = only_summary(self, launch.store)
        self.assert_summary_follows_line(summary, last_json(launch.stdout), launch.results)
        marks = json_lines(os.path.join(launch.results, "marks.jsonl"))
        self.assertEqual(sorted({step["step"] for step in summary["steps"]}), sorted({mark["step"] for mark in marks}))
        driven = sorted({mark["path"] for mark in marks if mark.get("path") is not None})
        self.assertEqual(sorted({drive["path"] for drive in summary["drives"]}), driven)
        for row in summary["steps"] + summary["drives"]:
            self.assertIn(row["build"], (None, "core", "feature"))
            self.assertTrue(is_number(row["elapsed_seconds"]) and row["elapsed_seconds"] >= 0, row)

    def test_price_date_recorded(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        summary = only_summary(self, launch.store)
        self.assert_summary_follows_line(summary, last_json(launch.stdout), launch.results)
        shipped = read_json(os.path.join(scratch.ROOT, "lighthouse_tool", "prices.json"))
        self.assertEqual(summary["price_date"], shipped["date"])

    def test_child_gets_its_own_store(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        self.assert_summary_follows_line(only_summary(self, launch.store), last_json(launch.stdout), launch.results)
        child_store = os.path.join(os.path.realpath(launch.results), "plugin-metrics")
        recorded = real_claude.calls(launch.wrapper)
        self.assertTrue(recorded)
        for call in recorded:
            self.assertEqual(os.path.realpath(call["env"].get("PLUGIN_METRICS_DIR", "")), child_store)
            self.assertNotIn("PLUGIN_METRICS_PARENT", call["env"])
        written = sorted(
            os.path.relpath(os.path.join(directory, name), launch.store)
            for directory, _, names in os.walk(launch.store)
            for name in names
        )
        repo = os.path.basename(launch.repo)
        self.assertEqual(len(written), 3, written)
        self.assertEqual(written[0], os.path.join("plugin=lighthouse", "catalogue.json"))
        self.assertEqual(os.path.dirname(written[1]), os.path.join("plugin=lighthouse", "kind=event", "repo=" + repo))
        self.assertEqual(os.path.dirname(written[2]), os.path.join("plugin=lighthouse", "kind=summary", "repo=" + repo))

    def test_blocked_child_records_reason(self):
        real_claude.require_claude()
        launch = real_claude.blocked_launch().launch
        self.assertEqual(launch.code, 0, launch.stderr)
        line = last_json(launch.stdout)
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        summary = only_summary(self, launch.store)
        self.assertEqual(summary["verdict"], "blocked")
        self.assertEqual(summary["reason"], line["reason"])
        self.assertEqual(summary["child_exit"], child_record(launch)["exit"])


class SuiteSummaryTest(unittest.TestCase):
    def test_keeps_an_unproven_suite_result(self):
        results = scratch.temporary_folder(self, "lh-results-")
        reason = "the suite failed on core and on FEATURE and writes no JUnit report"
        suite = {"result": "unproven", "reason": reason, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None}
        with open(os.path.join(results, "suite.json"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(suite) + "\n")
        summary = run_record.suite_summary(results)
        self.assertEqual((summary["result"], summary["reason"]), ("unproven", reason))
        self.assertEqual((summary["failures"], summary["pre_existing"], summary["flaky"]), (0, 0, 0))

    def test_keeps_a_skipped_suite_result(self):
        results = scratch.temporary_folder(self, "lh-results-")
        reason = "the caller runs the project's suite (--no-suite); lighthouse drove the product only"
        suite = {"result": "skipped", "reason": reason, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None}
        with open(os.path.join(results, "suite.json"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(suite) + "\n")
        summary = run_record.suite_summary(results)
        self.assertEqual((summary["result"], summary["reason"]), ("skipped", reason))


class TranscriptReadingTest(unittest.TestCase):
    def test_truncated_marks_keep_the_run(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        results = scratch.temporary_folder(self, "lh-results-")
        with open(os.path.join(results, "marks.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(TRUNCATED_MARKS)
        line = launch.stdout.strip().splitlines()[-1]
        summary = recorded_in_process(self, results, child_record(launch)["session_id"], line)
        self.assertEqual(summary["verdict"], json.loads(line)["verdict"])
        for key in ("steps", "drives", "shared"):
            self.assertIsNone(summary[key], key)
        self.assertGreater(summary["caller"]["messages"], 0)

    def test_message_counted_once(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        line = launch.stdout.strip().splitlines()[-1]
        alone = recorded_in_process(self, launch.results, None, line)
        doubled = recorded_in_process(self, launch.results, child_record(launch)["session_id"], line)
        self.assertGreater(alone["messages"], 0)
        self.assertEqual(doubled["caller"]["messages"], alone["messages"])
        self.assertEqual(doubled["messages"], alone["messages"])
        self.assertEqual(doubled["usd"], alone["usd"])
        self.assertEqual(doubled["tokens"], alone["tokens"])

    def test_unpriced_model_gives_null_usd(self):
        real_claude.require_claude()
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        transcripts = run_record.results_transcripts(launch.results)
        rates = run_record.price_table().rates
        lacking = {model: rate for model, rate in rates.items() if model != real_claude.SONNET}
        priced = spend.spend_report(transcripts, EARLIEST, rates, [])
        unpriced = spend.spend_report(transcripts, EARLIEST, lacking, [])
        self.assertIn(real_claude.SONNET, priced["models"])
        self.assertTrue(is_number(priced["dollars"]), priced["dollars"])
        self.assertIsNone(unpriced["dollars"])
        self.assertIn(real_claude.SONNET, unpriced["unpriced"])
        self.assertGreater(unpriced["output"], 0)
        self.assertEqual(unpriced["output"], priced["output"])


if __name__ == "__main__":
    unittest.main()
