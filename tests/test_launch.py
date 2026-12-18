import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from lighthouse_tool import launch as launch_tool
from lighthouse_tool.repo import Refusal
from tests import real_claude, scratch

CAFFEINATE_STUB = """#!{python}
import json
import os
import signal
import sys
import time

folder = os.path.dirname(os.path.realpath(__file__))
arguments = sys.argv[1:]
watched = int(arguments[arguments.index("-w") + 1])
follows_the_child = not os.path.exists(os.path.join(folder, "caffeinate-ignores-the-child"))


def alive():
    try:
        os.kill(watched, 0)
    except ProcessLookupError:
        return False
    return True


def record(stopped):
    with open(os.path.join(folder, "caffeinate-calls.jsonl"), "a", encoding="utf-8") as calls:
        calls.write(json.dumps({{"argv": arguments, "alive_at_start": alive_at_start, "ended_after_child": not alive(), "stopped": stopped}}) + "\\n")


def on_stop(number, frame):
    record(True)
    os._exit(0)


alive_at_start = alive()
signal.signal(signal.SIGTERM, on_stop)
open(os.path.join(folder, "caffeinate-ready"), "w").close()
deadline = time.monotonic() + 600
while (alive() or not follows_the_child) and time.monotonic() < deadline:
    time.sleep(0.05)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
record(False)
"""

SYSTEMD_INHIBIT_STUB = """#!{python}
import json
import os
import sys

folder = os.path.dirname(os.path.realpath(__file__))
arguments = sys.argv[1:]
with open(os.path.join(folder, "systemd-inhibit-calls.jsonl"), "a", encoding="utf-8") as calls:
    calls.write(json.dumps({{"argv": arguments}}) + "\\n")
wrapped = [argument for argument in arguments if not argument.startswith("--what=") and not argument.startswith("--why=")]
os.execvp(wrapped[0], wrapped)
"""

WAITING_CHILD = """
import os
import sys
import time

print(os.getpid(), flush=True)
deadline = time.monotonic() + 60
while not os.path.exists(sys.argv[1]) and time.monotonic() < deadline:
    time.sleep(0.05)
"""

GREEN_LINE = '{"verdict": "green", "failures": [], "unproven": [], "flaky": [], "tokens": 1200, "minutes": 3, "dollars": 1.25, "pr": null}'
FINDINGS = {
    "version": 1,
    "suite": {"result": "passed", "reason": None, "failures": [], "pre_existing": [], "flaky": [], "core": None, "feature": None},
    "build": {"result": "ok", "reason": None},
    "paths": [
        {
            "name": "one",
            "kind": "new",
            "surface": "cli",
            "expected": "works",
            "evidence": ["evidence/one.log"],
            "status": "passed",
            "retry": None,
            "core": None,
            "trials": None,
            "check": {"kind": "direct", "why": "it answers"},
        }
    ],
    "spend": {"tokens": 10, "minutes": 1, "dollars": None},
}


def write_stub(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text.format(python=sys.executable, lighthouse=scratch.LIGHTHOUSE))
    os.chmod(path, 0o755)


def calls_of(folder, name):
    path = os.path.join(folder, name + "-calls.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle.read().splitlines()]


def recording_wrapper(test):
    folder = scratch.temporary_folder(test, "lh-wrapper-")
    installed = real_claude.installed_claude(os.environ)
    return real_claude.write_wrapper(folder, installed if installed is not None else os.path.join(folder, "absent"))


def launch_environment(test, home, wrapper):
    return {**scratch.environment(home, wrapper), "PLUGIN_METRICS_DIR": scratch.temporary_folder(test, "lh-store-")}


def launch_flags(repo, results):
    return ["--repo", repo, "--core", "main", "--feature", "feat/x", "--results", results]


def write_awake_stand_ins(folder):
    write_stub(folder, "caffeinate", CAFFEINATE_STUB)
    write_stub(folder, "systemd-inhibit", SYSTEMD_INHIBIT_STUB)
    return folder


def awake_stand_ins(test):
    return write_awake_stand_ins(scratch.temporary_folder(test, "lh-awake-"))


def platform_keep_awake():
    if sys.platform == "darwin":
        return launch_tool.CAFFEINATE
    if sys.platform.startswith("linux"):
        return launch_tool.SYSTEMD_INHIBIT
    return launch_tool.NO_KEEP_AWAKE


LAUNCH_FLAGS = (
    "--repo", "--core", "--feature", "--results", "--previous", "--spec", "--record", "--parent",
    "--final", "--no-pr", "--no-suite",
)


class LaunchTest(unittest.TestCase):
    def test_help_names_every_flag_and_starts_nothing(self):
        home = scratch.make_home(self)

        code, stdout, stderr = scratch.run_lighthouse(["launch", "--help"], scratch.environment(home))

        self.assertEqual((code, stderr), (0, ""))
        self.assertTrue(stdout.startswith("usage: lighthouse launch "), stdout)
        self.assertEqual([flag for flag in LAUNCH_FLAGS if flag not in stdout.split()], [])
        self.assertEqual(os.listdir(home), [])

    def test_no_suite_is_forwarded_to_the_child(self):
        options = launch_tool.parser().parse_args(
            ["--repo", "/r", "--core", "main", "--feature", "feat/x", "--results", "/out", "--no-suite", "--no-pr"]
        )
        self.assertEqual(launch_tool.test_flags(options)[-2:], ["--no-pr", "--no-suite"])

    def test_launch_refuses_no_pr_beside_final(self):
        repo, _ = scratch.make_repo(self)
        wrapper = recording_wrapper(self)
        env = launch_environment(self, scratch.make_home(self), wrapper)
        results = os.path.join(scratch.temporary_folder(self, "lh-results-"), "results")
        code, stdout, stderr = scratch.run_lighthouse(["launch", *launch_flags(repo, results), "--no-pr", "--final"], env)
        self.assertEqual(code, 2, stderr)
        error = json.loads(stdout.strip().splitlines()[-1])["error"]
        self.assertIn("--no-pr", error)
        self.assertIn("--final", error)
        self.assertEqual(real_claude.calls(wrapper), [])

    def test_launch_refuses_results_inside_the_repository(self):
        repo, _ = scratch.make_repo(self)
        wrapper = recording_wrapper(self)
        results = os.path.join(repo, "results")
        env = launch_environment(self, scratch.make_home(self), wrapper)
        code, stdout, _ = scratch.run_lighthouse(["launch", *launch_flags(repo, results)], env)
        self.assertEqual(code, 2)
        self.assertIn("error", json.loads(stdout))
        self.assertEqual(real_claude.calls(wrapper), [])
        self.assertFalse(os.path.exists(results))

    def test_launch_keeps_the_machine_awake(self):
        stand_ins = awake_stand_ins(self)
        work = scratch.temporary_folder(self, "lh-work-")
        path = os.pathsep.join([stand_ins, os.environ.get("PATH", os.defpath)])
        environment = {**scratch.base_environment(), "PATH": path}
        caffeinated_command = [sys.executable, "-c", WAITING_CHILD, os.path.join(stand_ins, "caffeinate-ready")]
        inhibited_command = [sys.executable, "-c", WAITING_CHILD, work]
        with mock.patch.dict(os.environ, {"PATH": path}):
            chosen = launch_tool.keep_awake_tool()
            caffeinated = launch_tool.run_child(caffeinated_command, work, launch_tool.CAFFEINATE, environment)
            inhibited = launch_tool.run_child(inhibited_command, work, launch_tool.SYSTEMD_INHIBIT, environment)
        self.assertEqual(chosen, platform_keep_awake())
        self.assertEqual((caffeinated.exit, caffeinated.problem), (0, None), caffeinated.errors)
        caffeinate_calls = calls_of(stand_ins, "caffeinate")
        self.assertEqual(len(caffeinate_calls), 1, caffeinate_calls)
        self.assertEqual(caffeinate_calls[0]["argv"], ["-i", "-w", caffeinated.output.decode("utf-8").strip()])
        self.assertTrue(caffeinate_calls[0]["alive_at_start"])
        self.assertTrue(caffeinate_calls[0]["ended_after_child"])
        self.assertEqual((inhibited.exit, inhibited.problem), (0, None), inhibited.errors)
        inhibit_calls = calls_of(stand_ins, "systemd-inhibit")
        self.assertEqual(len(inhibit_calls), 1, inhibit_calls)
        self.assertEqual(inhibit_calls[0]["argv"], ["--what=idle:sleep", "--why=lighthouse", *inhibited_command])

    def test_the_printed_line_is_checked_against_h13(self):
        broken = launch_tool.Conversation((), {"verdict": "green", "pr": None}, None)
        with self.assertRaises(Refusal) as raised:
            launch_tool.printed_line(broken)
        self.assertIn("h13-lighthouse-verdict-line", str(raised.exception))
        passing = launch_tool.Conversation((), json.loads(GREEN_LINE), None)
        self.assertEqual(json.loads(launch_tool.printed_line(passing)), json.loads(GREEN_LINE))

    def test_a_refused_launch_leaves_a_checkout_it_cannot_judge_untouched(self):
        repo, _ = scratch.make_repo(self)
        user = os.path.join(scratch.temporary_folder(self, "lh-user-"), "checkout")
        os.makedirs(os.path.join(user, ".vscode"))
        scratch.run_git(user, "init", "-q")
        for name in ("launch.json", "child.json"):
            with open(os.path.join(user, ".vscode", name), "w", encoding="utf-8") as handle:
                handle.write("{}\n")
        scratch.run_git(user, "add", "-A")
        scratch.run_git(user, "-c", "user.name=u", "-c", "user.email=u@example.invalid", "commit", "-qm", "init")
        plain = scratch.temporary_folder(self, "lh-plain-")
        wrapper = recording_wrapper(self)
        env = launch_environment(self, scratch.make_home(self), wrapper)
        unjudged = {
            "repo omitted": lambda results: [flag for flag in launch_flags(repo, results) if flag not in ("--repo", repo)],
            "repo not a git repository": lambda results: launch_flags(plain, results),
        }
        for refusal, flags_for in unjudged.items():
            for results in (os.path.join(user, ".vscode"), os.path.join(user, "out", "run")):
                with self.subTest(refusal=refusal, results=results):
                    code, _, stderr = scratch.run_lighthouse(["launch", *flags_for(results)], env)
                    self.assertEqual(code, 2, stderr)
                    status = subprocess.run(
                        ["git", "-C", user, "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True
                    )
                    self.assertEqual(status.stdout, "")
        self.assertEqual(real_claude.calls(wrapper), [])

    def test_launch_refuses_a_results_path_that_is_a_file_without_a_traceback(self):
        repo, _ = scratch.make_repo(self)
        results = os.path.join(scratch.temporary_folder(self, "lh-results-"), "results")
        with open(results, "w", encoding="utf-8") as handle:
            handle.write("not a folder\n")
        wrapper = recording_wrapper(self)
        env = launch_environment(self, scratch.make_home(self), wrapper)
        code, stdout, stderr = scratch.run_lighthouse(["launch", *launch_flags(repo, results)], env)
        self.assertEqual(code, 2, stderr)
        self.assertIn("error", json.loads(stdout.strip().splitlines()[-1]))
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(real_claude.calls(wrapper), [])


class UncreatableStateFolderTest(unittest.TestCase):
    def setUp(self):
        self.repo, _ = scratch.make_repo(self)
        self.home = scratch.make_home(self)
        open(os.path.join(self.home, ".lighthouse"), "w").close()
        self.results = os.path.join(scratch.temporary_folder(self, "lh-results-"), "results")
        self.wrapper = recording_wrapper(self)
        self.env = launch_environment(self, self.home, self.wrapper)

    def test_a_refused_launch_with_an_uncreatable_state_folder_writes_nothing_into_its_results_folder(self):
        flags = [flag for flag in launch_flags(self.repo, self.results) if flag not in ("--core", "main")]
        code, stdout, stderr = scratch.run_lighthouse(["launch", *flags], self.env)
        self.assertEqual(code, 2, stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertIn("error", json.loads(stdout.strip().splitlines()[-1]))
        self.assertFalse(os.path.exists(self.results))
        self.assertEqual(real_claude.calls(self.wrapper), [])

    def test_a_blocked_verdict_with_an_uncreatable_state_folder_prints_its_line_without_a_traceback(self):
        code, stdout, stderr = scratch.run_lighthouse(["verdict", "--blocked", "x"], self.env)
        self.assertEqual(code, 0, stderr)
        self.assertNotIn("Traceback", stderr)
        line = json.loads(stdout.strip().splitlines()[-1])
        self.assertEqual((line["verdict"], line["reason"]), ("blocked", "x"))
        self.assertTrue(os.path.isfile(os.path.join(self.home, ".lighthouse")))
        self.assertEqual(real_claude.calls(self.wrapper), [])


if __name__ == "__main__":
    unittest.main()
