import json
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from typing import Any, Callable, Dict, List, NamedTuple

from lighthouse_tool import launch as launch_tool
from lighthouse_tool import noninteractive
from tests import real_claude, scratch
from tests.accept_support import H13, json_lines, read_bytes, read_json, referee_errors, referee_form_errors
from tests.test_launch import awake_stand_ins, calls_of

ROOT = scratch.ROOT
ONE_WEEK_MS = 7 * 24 * 60 * 60 * 1000
LONGEST_TIMER_MS = 2**31 - 1
TEN_MINUTES_MS = 10 * 60 * 1000
ASKED_TIMEOUT = re.compile(r"timeout argument set to (\d+)")
INSTRUCTIONS = tuple(scratch.skill_path(name) for name in ("test", "init", "doctor")) + (
    os.path.join(ROOT, "agents", "driver.md"),
)
CALLER_PARENT = "pipeline/real-claude.20261210T000000Z"
CALLER = {
    "CLAUDE_CODE_EFFORT_LEVEL": "low",
    "HARNESS_UNATTENDED": "0",
    "BASH_DEFAULT_TIMEOUT_MS": str(ONE_WEEK_MS),
    "BASH_MAX_TIMEOUT_MS": str(TEN_MINUTES_MS),
    "PLUGIN_METRICS_PARENT": CALLER_PARENT,
}
RECORD_BYTES = b'{"criteria": []}\n'
RE_ASKED_REASON = "the child session's reply still broke its owned format after one re-ask"
NO_STRUCTURED_OUTPUT = "no structured_output"
STOP_SECONDS = 60
SIGHUP_WATCH_SECONDS = 1.0
POLL_SECONDS = 0.1
ENVELOPE_TYPES: Dict[str, Callable[[Any], bool]] = {
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "string": lambda value: isinstance(value, str),
    "null": lambda value: value is None,
}


class SignedOut(NamedTuple):
    launch: real_claude.Launch
    home: str
    record: str


def last_line(stdout: str) -> Dict[str, Any]:
    return json.loads(stdout.strip().splitlines()[-1])


def value_after(argv: List[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


def signed_out_env(home: str) -> Dict[str, str]:
    wrapper = real_claude.write_wrapper(real_claude.scratch_folder("lh-real-wrapper-"), real_claude.require_claude())
    return real_claude.signed_out_environment(wrapper, real_claude.scratch_folder("lh-real-store-"), home)


def made_signed_out_launch() -> SignedOut:
    home = real_claude.scratch_folder("lh-real-home-")
    record = os.path.join(real_claude.scratch_folder("lh-real-record-"), "chosen.json")
    with open(record, "wb") as handle:
        handle.write(RECORD_BYTES)
    env = {**signed_out_env(home), **CALLER}
    ran = real_claude.run_launch(
        env, real_claude.feature_repo(), ("--record", record, "--no-pr"), ("nice", "-n", "5")
    )
    return SignedOut(ran, home, record)


def signed_out_launch() -> SignedOut:
    return real_claude.shared("signed_out_launch", made_signed_out_launch)


def store_lines(store: str, kind: str) -> List[Dict[str, Any]]:
    return [
        line
        for directory, _, names in sorted(os.walk(store))
        if os.path.basename(os.path.dirname(directory)) == "kind=" + kind
        for name in sorted(names)
        for line in json_lines(os.path.join(directory, name))
    ]


def store_files(store: str) -> List[str]:
    return sorted(
        os.path.relpath(os.path.join(directory, name), store) for directory, _, names in os.walk(store) for name in names
    )


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def command_of(pid: int) -> str:
    listing = subprocess.run(
        ["ps", "-o", "command=", "-p", str(pid)], stdin=subprocess.DEVNULL, capture_output=True, text=True
    )
    return listing.stdout.strip()


def wait_until(condition: Callable[[], bool], seconds: float, what: str) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() >= deadline:
            raise AssertionError("gave up after {:g} seconds waiting for {}".format(seconds, what))
        time.sleep(POLL_SECONDS)


def kill_quietly(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class Started:
    def __init__(self, test: unittest.TestCase, ignore_sighup: bool = False) -> None:
        wrapper = real_claude.write_wrapper(scratch.temporary_folder(test, "lh-wrapper-"), real_claude.require_claude())
        self.wrapper = wrapper
        self.store = scratch.temporary_folder(test, "lh-store-")
        env = real_claude.signed_in_environment(wrapper, self.store)
        self.process, self.results = real_claude.start_launch(
            env, real_claude.verdict_repo(), ("--no-pr",), ignore_sighup
        )
        test.addCleanup(self.cleanup)
        self.claude_pid = real_claude.wait_for_call(wrapper)[0]["pid"]
        program = os.path.join(wrapper, "claude")
        wait_until(lambda: program not in command_of(self.claude_pid), STOP_SECONDS, "the wrapper to exec the real claude")

    def send(self, number: int) -> None:
        os.kill(self.process.pid, number)

    def finish(self) -> Dict[str, Any]:
        stdout, stderr = self.process.communicate()
        return {"code": self.process.returncode, "stdout": stdout, "stderr": stderr}

    def cleanup(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.communicate()
        for record in real_claude.calls(self.wrapper):
            kill_quietly(record["pid"])


class SignedOutLaunchTest(unittest.TestCase):
    def test_the_child_starts_with_lighthouses_flags(self):
        ran = signed_out_launch()
        launch = ran.launch
        self.assertEqual(launch.code, 0, launch.stderr)
        first = real_claude.calls(launch.wrapper)[0]
        argv = first["argv"]
        prompt = "/lighthouse:test --child --repo {} --core main --feature feat/x --results {} --record {} --no-pr".format(
            launch.repo, launch.results, ran.record
        )
        self.assertEqual(argv[:2], ["-p", prompt])
        self.assertEqual(value_after(argv, "--model"), "opus")
        self.assertEqual(value_after(argv, "--effort"), "high")
        plugin = value_after(argv, "--plugin-dir")
        self.assertEqual(os.path.realpath(plugin), os.path.realpath(ROOT))
        self.assertTrue(os.path.isfile(os.path.join(plugin, ".claude-plugin", "plugin.json")))
        self.assertEqual(value_after(argv, "--permission-mode"), "bypassPermissions")
        self.assertEqual(value_after(argv, "--disallowedTools"), "AskUserQuestion")
        self.assertEqual(value_after(argv, "--output-format"), "json")
        schema = json.loads(value_after(argv, "--json-schema"))
        self.assertEqual(schema["type"], "object")
        self.assertEqual(schema["required"], ["verdict_line"])
        self.assertNotIn("$schema", schema)
        self.assertNotIn("--resume", argv)
        self.assertEqual(os.path.realpath(first["cwd"]), os.path.realpath(os.path.join(launch.results, "work")))

    def test_the_child_environment_is_unattended_and_noninteractive(self):
        launch = signed_out_launch().launch
        self.assertEqual(launch.code, 0, launch.stderr)
        records = real_claude.calls(launch.wrapper)
        self.assertEqual(len(records), 2)
        asked = [int(value) for path in INSTRUCTIONS for value in ASKED_TIMEOUT.findall(scratch.read_text(path))]
        self.assertTrue(asked, "no skill or agent asks for a timeout")
        for number, record in enumerate(records, start=1):
            env = record["env"]
            where = "call {}".format(number)
            self.assertEqual(env.get("HARNESS_UNATTENDED"), "1", where)
            self.assertFalse("CLAUDE_CODE_EFFORT_LEVEL" in env, where + " holds CLAUDE_CODE_EFFORT_LEVEL")
            self.assertFalse("BASH_DEFAULT_TIMEOUT_MS" in env, where + " holds BASH_DEFAULT_TIMEOUT_MS")
            self.assertFalse("PLUGIN_METRICS_PARENT" in env, where + " holds PLUGIN_METRICS_PARENT")
            longest = int(env.get("BASH_MAX_TIMEOUT_MS") or "0")
            self.assertGreaterEqual(longest, ONE_WEEK_MS, where)
            self.assertLessEqual(longest, LONGEST_TIMER_MS, where)
            self.assertGreaterEqual(longest, max(asked), where)
            self.assertEqual(env.get("PLUGIN_METRICS_DIR"), os.path.join(launch.results, "plugin-metrics"), where)
            for name, value in noninteractive.FIXED_VALUES:
                self.assertEqual(env.get(name), value, "{} {}".format(where, name))
            self.assertTrue((env.get("GIT_SSH_COMMAND") or "").endswith(noninteractive.SSH_OPTIONS), where)
            configured = {
                env.get("GIT_CONFIG_KEY_{}".format(index)): env.get("GIT_CONFIG_VALUE_{}".format(index))
                for index in range(int(env.get("GIT_CONFIG_COUNT") or "0"))
            }
            for key, value in noninteractive.GIT_CONFIG_PAIRS:
                self.assertEqual(configured.get(key), value, "{} {}".format(where, key))
            self.assertIs(record["stdin_null"], True, where)

    def test_the_record_is_copied_before_the_child_starts(self):
        launch = signed_out_launch().launch
        self.assertEqual(launch.code, 0, launch.stderr)
        first = real_claude.calls(launch.wrapper)[0]
        self.assertIn("claim.json", first["siblings"])
        self.assertIn("record.json", first["siblings"])
        self.assertEqual(read_bytes(os.path.join(launch.results, "record.json")), RECORD_BYTES)

    def test_a_reply_without_structured_output_is_re_asked_once_then_blocked(self):
        launch = signed_out_launch().launch
        self.assertEqual(launch.code, 0, launch.stderr)
        records = real_claude.calls(launch.wrapper)
        self.assertEqual(len(records), 2)
        child = read_json(os.path.join(launch.results, "child.json"))
        session = child["session_id"]
        self.assertIsInstance(session, str)
        first, second = records[0]["argv"], records[1]["argv"]
        self.assertEqual(value_after(second, "--resume"), session)
        self.assertIn(NO_STRUCTURED_OUTPUT, value_after(second, "-p"))
        self.assertEqual(value_after(second, "--json-schema"), value_after(first, "--json-schema"))
        self.assertEqual(os.path.realpath(records[1]["cwd"]), os.path.realpath(os.path.join(launch.results, "work")))
        line = last_line(launch.stdout)
        self.assertEqual(line["verdict"], "blocked")
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertTrue(line["reason"].startswith(RE_ASKED_REASON), line["reason"])
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)
        self.assertEqual([entry["session_id"] for entry in child["calls"]], [session, session])
        self.assertTrue(all(entry["exit"] != 0 for entry in child["calls"]), child["calls"])
        self.assertEqual(child["cost"], {})
        self.assertEqual(child["priority"]["nice"], 5)
        self.assertIn("re-asked once", launch.stderr)

    def test_the_run_is_recorded_in_the_store_and_no_ledger_is_written(self):
        ran = signed_out_launch()
        launch = ran.launch
        self.assertEqual(launch.code, 0, launch.stderr)
        events = store_lines(launch.store, "event")
        self.assertEqual(sorted(event["event"] for event in events), ["run.end", "run.start"])
        summaries = store_lines(launch.store, "summary")
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["verdict"], "blocked")
        schema = read_json(os.path.join(ROOT, "metrics", "schema", "line.schema.json"))
        required = schema["required"]
        for line in events + summaries:
            self.assertEqual(list(line)[: len(required)], required)
            for key in required:
                rule = schema["properties"][key]
                kinds = rule["type"] if isinstance(rule["type"], list) else [rule["type"]]
                value = line[key]
                self.assertTrue(any(ENVELOPE_TYPES[kind](value) for kind in kinds), "{} is {!r}".format(key, value))
                if isinstance(value, str) and "pattern" in rule:
                    self.assertRegex(value, rule["pattern"])
                if isinstance(value, str) and "enum" in rule:
                    self.assertIn(value, rule["enum"])
                if isinstance(value, str) and "maxLength" in rule:
                    self.assertLessEqual(len(value), rule["maxLength"])
        ledgers = [
            os.path.join(directory, name)
            for directory, _, names in os.walk(os.path.join(ran.home, ".lighthouse"))
            for name in names
            if name == "runs.jsonl"
        ]
        self.assertEqual(ledgers, [])


class SpecLaunchTest(unittest.TestCase):
    def test_the_record_beside_the_spec_is_copied_before_the_child_starts(self):
        folder = scratch.temporary_folder(self, "lh-spec-")
        spec = os.path.join(folder, "change.md")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("# A change\n")
        with open(os.path.join(folder, "change.record.json"), "wb") as handle:
            handle.write(RECORD_BYTES)
        launch = real_claude.run_launch(signed_out_env(scratch.make_home(self)), real_claude.feature_repo(), ("--spec", spec))
        self.assertEqual(launch.code, 0, launch.stderr)
        self.assertEqual(read_bytes(os.path.join(launch.results, "record.json")), RECORD_BYTES)
        self.assertIn("record.json", real_claude.calls(launch.wrapper)[0]["siblings"])


class UncreatableStateFolderLaunchTest(unittest.TestCase):
    def test_an_uncreatable_state_folder_keeps_the_printed_line(self):
        home = scratch.make_home(self)
        open(os.path.join(home, ".lighthouse"), "w").close()
        launch = real_claude.run_launch(signed_out_env(home), real_claude.feature_repo())
        self.assertEqual(launch.code, 0, launch.stderr)
        self.assertNotIn("Traceback", launch.stderr)
        line = last_line(launch.stdout)
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)


class SignedInBlockedLaunchTest(unittest.TestCase):
    def test_a_real_blocked_reply_is_printed_and_recorded(self):
        wrapper = real_claude.write_wrapper(scratch.temporary_folder(self, "lh-wrapper-"), real_claude.require_claude())
        store = scratch.temporary_folder(self, "lh-store-")
        stand_ins = awake_stand_ins(self)
        open(os.path.join(stand_ins, "caffeinate-ignores-the-child"), "w").close()
        env = real_claude.signed_in_environment(wrapper, store)
        first, rest = env["PATH"].split(os.pathsep, 1)
        launch = real_claude.run_launch(
            {**env, "PATH": os.pathsep.join([first, stand_ins, rest])}, real_claude.feature_repo(missing_feature=True)
        )
        self.assertEqual(launch.code, 0, launch.stderr)
        records = real_claude.calls(wrapper)
        self.assertIn(len(records), (1, 2))
        if len(records) == 2:
            self.assertIn("--resume", records[1]["argv"])
        line = last_line(launch.stdout)
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)
        child = read_json(os.path.join(launch.results, "child.json"))
        self.assertEqual(
            sorted(child), ["calls", "cost", "exit", "keep_awake", "minutes", "priority", "session_id"]
        )
        self.assertEqual(list(child["cost"]), [real_claude.SONNET])
        self.assertGreater(child["cost"][real_claude.SONNET], 0)
        self.assertGreater(child["minutes"], 0)
        self.assertNotIn("unpriced", launch.stderr)
        if sys.platform == "darwin":
            guards = calls_of(stand_ins, "caffeinate")
            self.assertEqual(
                [guard["argv"] for guard in guards], [["-i", "-w", str(record["pid"])] for record in records]
            )
            for guard in guards:
                self.assertTrue(guard["alive_at_start"], guard)
                self.assertTrue(guard["stopped"], guard)
                self.assertTrue(guard["ended_after_child"], guard)
        state = os.path.join(os.path.expanduser("~"), ".lighthouse", os.path.basename(launch.repo))
        limits = [
            os.path.join(directory, name)
            for folder in (launch.results, state)
            for directory, _, names in os.walk(folder)
            for name in names
            if name == "limits.json"
        ]
        self.assertEqual(limits, [])
        self.assertNotIn("time limit", launch.stdout + launch.stderr)
        summaries = store_lines(store, "summary")
        self.assertEqual(len(summaries), 1)
        self.assertEqual((summaries[0]["verdict"], summaries[0]["reason"]), (line["verdict"], line["reason"]))


class SignedInVerdictLaunchTest(unittest.TestCase):
    def test_a_real_verdict_reply_prints_verdict_json_with_its_pr(self):
        launch = real_claude.verdict_launch()
        self.assertEqual(launch.code, 0, launch.stderr)
        line = last_line(launch.stdout)
        self.assertEqual(referee_errors(H13, line), ())
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)
        if referee_form_errors(H13, "verdict", line) == ():
            self.assertEqual(line, {**read_json(os.path.join(launch.results, "verdict.json")), "pr": None})
        else:
            self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        summaries = store_lines(launch.store, "summary")
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertEqual(summary["verdict"], line["verdict"])
        marked = sorted({mark["step"] for mark in json_lines(os.path.join(launch.results, "marks.jsonl"))})
        self.assertEqual(sorted({step["step"] for step in summary["steps"] or []}), marked)
        self.assertEqual(summary["price_date"], read_json(os.path.join(ROOT, "lighthouse_tool", "prices.json"))["date"])
        self.assertIsNotNone(summary["caller"])
        files = store_files(launch.store)
        self.assertEqual(len(files), 3, files)
        self.assertEqual(files[0], os.path.join("plugin=lighthouse", "catalogue.json"))
        self.assertTrue(files[1].startswith(os.path.join("plugin=lighthouse", "kind=event", "")), files)
        self.assertTrue(files[2].startswith(os.path.join("plugin=lighthouse", "kind=summary", "")), files)
        child_store = os.path.join(launch.results, "plugin-metrics")
        for record in real_claude.calls(launch.wrapper):
            self.assertEqual(record["env"].get("PLUGIN_METRICS_DIR"), child_store)


class KilledChildTest(unittest.TestCase):
    def test_a_killed_child_leaves_its_output_in_child_out_and_blocks(self):
        started = Started(self)
        os.kill(started.claude_pid, signal.SIGKILL)
        ran = started.finish()
        self.assertEqual(ran["code"], 0, ran["stderr"])
        self.assertEqual(len(real_claude.calls(started.wrapper)), 1)
        line = last_line(ran["stdout"])
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        kept = os.path.join(started.results, "child.out")
        self.assertIn(kept, line["reason"])
        self.assertTrue(os.path.isfile(kept))
        child = read_json(os.path.join(started.results, "child.json"))
        self.assertIsNone(child["session_id"])
        self.assertEqual(child["cost"], {})
        self.assertEqual(child["exit"], -signal.SIGKILL)


class InterruptedLaunchTest(unittest.TestCase):
    def assert_interrupted(self, started: Started, ran: Dict[str, Any], number: int) -> None:
        name = signal.Signals(number).name
        self.assertEqual(ran["code"], 128 + number, ran["stderr"])
        reason = "lighthouse launch was interrupted by {}".format(name)
        line = last_line(ran["stdout"])
        self.assertEqual((line["verdict"], line["reason"]), ("blocked", reason))
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertEqual(read_json(os.path.join(started.results, "launch.json")), line)
        ends = [event for event in store_lines(started.store, "event") if event["event"] == "run.end"]
        self.assertEqual(len(ends), 1)
        self.assertEqual((ends[0]["interrupted"], ends[0]["child_exit"]), (name, None))
        summaries = store_lines(started.store, "summary")
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["interrupted"], name)
        wait_until(lambda: not is_running(started.claude_pid), STOP_SECONDS, "the real claude process to stop")

    def test_sigterm_twice_ends_the_run_once_and_stops_the_child(self):
        started = Started(self)
        started.send(signal.SIGTERM)
        started.send(signal.SIGTERM)
        self.assert_interrupted(started, started.finish(), signal.SIGTERM)

    def test_sigint_ends_the_run_and_stops_the_child(self):
        started = Started(self)
        started.send(signal.SIGINT)
        self.assert_interrupted(started, started.finish(), signal.SIGINT)

    def test_an_inherited_ignored_sighup_stays_ignored(self):
        started = Started(self, ignore_sighup=True)
        started.send(signal.SIGHUP)
        watched_until = time.monotonic() + SIGHUP_WATCH_SECONDS
        while time.monotonic() < watched_until:
            self.assertIsNone(started.process.poll(), "lighthouse launch ended on SIGHUP")
            self.assertTrue(is_running(started.claude_pid), "the real claude process ended on SIGHUP")
            time.sleep(POLL_SECONDS)
        started.send(signal.SIGTERM)
        ran = started.finish()
        self.assert_interrupted(started, ran, signal.SIGTERM)
        self.assertNotIn("SIGHUP", ran["stdout"])
        self.assertNotIn("SIGHUP", ran["stderr"])


class ChildStderrRealTest(unittest.TestCase):
    def test_child_out_keeps_what_a_real_claude_prints_on_stderr(self):
        command = [real_claude.require_claude(), "--no-such-lighthouse-option"]
        work = scratch.temporary_folder(self, "lh-child-")
        env = scratch.base_environment()
        ran = launch_tool.run_child(command, work, launch_tool.NO_KEEP_AWAKE, env)
        self.assertIsNotNone(ran.exit)
        self.assertNotEqual(ran.exit, 0)
        answer = launch_tool.answered(launch_tool.Call(ran, None), work, {})
        kept = os.path.join(work, launch_tool.CHILD_OUT)
        self.assertIn(kept, answer.reason)
        direct = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True)
        self.assertTrue(direct.stderr, "the real CLI printed nothing on stderr for an option it refuses")
        self.assertIn(direct.stderr, read_bytes(kept))


if __name__ == "__main__":
    unittest.main()
