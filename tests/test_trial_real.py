import json
import os
import signal
import subprocess
import sys
import time
import unittest
from typing import Any, Callable, Dict, List, Sequence, Tuple

from lighthouse_tool import trial
from tests import real_claude, scratch

ROOT = scratch.ROOT
PLUGIN = "lighthouse"
REQUEST = "Reply only OK."
NAME = "real"
REFUSED_OPTION = "--no-such-lighthouse-option"
STOP_SECONDS = 60
POLL_SECONDS = 0.1


def configuration() -> str:
    return trial.config_folder(os.environ)


def cache_folder() -> str:
    return os.path.join(configuration(), trial.PLUGIN_CACHE)


def installed_lighthouse_folder() -> str:
    record = os.path.join(configuration(), trial.INSTALLED)
    with open(record, encoding="utf-8") as handle:
        plugins = json.load(handle)["plugins"]
    paths = [
        entry["installPath"]
        for key in trial.installed_copies(configuration(), PLUGIN)
        for entry in plugins[key]
        if isinstance(entry, dict) and os.path.isdir(entry.get("installPath", ""))
    ]
    if not paths:
        raise AssertionError("this Mac's configuration records no installed lighthouse copy with a folder")
    return paths[0]


def value_after(argv: Sequence[str], flag: str) -> str:
    return argv[list(argv).index(flag) + 1]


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


def holds_result(transcript: str) -> bool:
    if not os.path.exists(transcript):
        return False
    with open(transcript, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "result":
                return True
    return False


class RealTrial:
    def __init__(self, test: unittest.TestCase, path_first: Sequence[str] = ()) -> None:
        self.test = test
        target = real_claude.require_claude()
        self.wrapper = real_claude.write_wrapper(scratch.temporary_folder(test, "lh-wrapper-"), target)
        signed_in = real_claude.signed_in_environment(self.wrapper, scratch.temporary_folder(test, "lh-store-"))
        self.env = {**signed_in, "PATH": os.pathsep.join([*path_first, signed_in["PATH"]])}
        self.folders = [scratch.temporary_folder(test, "lh-trial-{}-".format(number)) for number in (1, 2)]
        self.evidence = os.path.join(scratch.temporary_folder(test, "lh-evidence-"), "evidence")
        self.processes: List["subprocess.Popen[str]"] = []
        test.addCleanup(self.cleanup)

    def arguments(self, passed_on: Sequence[str]) -> List[str]:
        folders = [part for folder in self.folders for part in ("--folder", folder)]
        separated = ["--", *passed_on] if passed_on else []
        return [
            sys.executable, scratch.LIGHTHOUSE, "trial",
            "--plugin-dir", ROOT, "--request", REQUEST, "--evidence", self.evidence, "--name", NAME,
            *folders, "--model", real_claude.SONNET, "--effort", "low", *separated,
        ]

    def start(self, passed_on: Sequence[str] = ()) -> "subprocess.Popen[str]":
        process = subprocess.Popen(
            self.arguments(passed_on),
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.processes.append(process)
        return process

    def run(self, passed_on: Sequence[str] = ()) -> Tuple[int, str, str]:
        process = self.start(passed_on)
        stdout, stderr = process.communicate()
        return process.returncode, stdout, stderr

    def transcripts(self) -> List[str]:
        return [os.path.join(self.evidence, "{}-{}.jsonl".format(NAME, number)) for number in (1, 2)]

    def made_files(self) -> List[str]:
        names = ["{}-{}.{}".format(NAME, number, suffix) for number in (1, 2) for suffix in ("jsonl", "stderr")]
        return [name for name in names if os.path.exists(os.path.join(self.evidence, name))]

    def cleanup(self) -> None:
        for process in self.processes:
            if process.poll() is None:
                process.kill()
                process.communicate()
        for record in real_claude.calls(self.wrapper):
            kill_quietly(record["pid"])


def report_of(stdout: str) -> Dict[str, Any]:
    return json.loads(stdout.strip().splitlines()[-1])


class RealTrialTest(unittest.TestCase):
    def test_a_real_trial_runs_each_session_on_the_build(self):
        real_claude.require_claude()
        cached = installed_lighthouse_folder()
        self.assertTrue(trial.inside(cache_folder(), cached), cached)
        ran = RealTrial(self, path_first=(cached,))
        process = ran.start()
        real_claude.wait_for_call(ran.wrapper, 2)
        self.assertFalse(any(holds_result(transcript) for transcript in ran.transcripts()))
        stdout, stderr = process.communicate()
        self.assertEqual(process.returncode, 0, stderr)
        report = report_of(stdout)
        disabled = trial.installed_copies(configuration(), PLUGIN)
        self.assertGreaterEqual(len(disabled), 1)
        self.assertEqual((report["model"], report["effort"]), (real_claude.SONNET, "low"))
        self.assertEqual(report["disabled"], disabled)
        self.assertEqual(len(report["trials"]), 2)
        for row in report["trials"]:
            self.assertEqual(row["exit"], 0)
            self.assertEqual(len(row["loaded"]), 1, row["loaded"])
            self.assertTrue(trial.same_file(row["loaded"][0], ROOT), row["loaded"])
        records = real_claude.calls(ran.wrapper)
        self.assertEqual(len(records), 2)
        self.assertEqual(sorted(os.path.realpath(record["cwd"]) for record in records), sorted(ran.folders))
        for record in records:
            argv = record["argv"]
            env = record["env"]
            self.assertTrue(trial.same_file(value_after(argv, "--plugin-dir"), ROOT))
            self.assertEqual(value_after(argv, "--setting-sources"), "project,local")
            self.assertEqual(json.loads(value_after(argv, "--settings")), {"enabledPlugins": {key: False for key in disabled}})
            self.assertEqual(value_after(argv, "--output-format"), "stream-json")
            self.assertIn("--verbose", argv)
            self.assertEqual(value_after(argv, "--model"), real_claude.SONNET)
            self.assertEqual(value_after(argv, "--effort"), "low")
            self.assertIs(record["stdin_null"], True)
            cached_entries = [entry for entry in env.get("PATH", "").split(os.pathsep) if trial.inside(cache_folder(), entry)]
            self.assertEqual(cached_entries, [])
            self.assertEqual(env.get("CLAUDE_CODE_PROMPT_CACHE_TTL"), "5m")
            self.assertFalse("CLAUDE_CODE_EFFORT_LEVEL" in env, "a session holds CLAUDE_CODE_EFFORT_LEVEL")

    def test_stopping_a_real_trial_stops_its_sessions(self):
        ran = RealTrial(self)
        process = ran.start()
        records = real_claude.wait_for_call(ran.wrapper, 2)
        program = os.path.join(ran.wrapper, "claude")
        pids = [record["pid"] for record in records]
        for pid in pids:
            wait_until(lambda: program not in command_of(pid), STOP_SECONDS, "the wrapper to exec the real claude")
        process.send_signal(signal.SIGTERM)
        process.communicate()
        for pid in pids:
            wait_until(lambda: not is_running(pid), STOP_SECONDS, "the real claude process {} to stop".format(pid))
        self.assertEqual(ran.made_files(), [])
        code, stdout, stderr = ran.run((REFUSED_OPTION,))
        self.assertEqual(code, 1, stderr)
        self.assertEqual(report_of(stdout)["error"], trial.FAILED_SESSION)

    def test_a_session_that_exits_nonzero_fails_the_call(self):
        ran = RealTrial(self)
        code, stdout, stderr = ran.run((REFUSED_OPTION,))
        self.assertEqual(code, 1, stderr)
        report = report_of(stdout)
        self.assertEqual(report["error"], trial.FAILED_SESSION)
        self.assertIn(trial.FAILED_SESSION, stderr)
        self.assertEqual(len(report["trials"]), 2)
        self.assertTrue(all(row["exit"] != 0 for row in report["trials"]), report["trials"])


if __name__ == "__main__":
    unittest.main()
