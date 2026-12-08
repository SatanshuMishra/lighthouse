import json
import os
import signal
import subprocess
import sys
import time
import unittest
from typing import Any, Dict, List

from tests.accept_support import (
    COMMAND_SECONDS,
    H13,
    LIGHTHOUSE,
    Stubs,
    environment,
    feature_repo,
    is_running,
    json_lines,
    launch_flags,
    read_json,
    referee_form_errors,
    results_folder,
    stop_quietly,
    wait_for,
    write_program,
)

STUB_SECONDS = 300
PID_FILE = "claude.pid"
SIGHUP_GAP_SECONDS = 1.0
SLEEPING_CLAUDE = """#!{python}
import os
import time

with open({pid_file!r}, "w", encoding="utf-8") as handle:
    handle.write(str(os.getpid()))
time.sleep({seconds})
"""
STARTER = """import os
import signal
import sys

for number in (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT):
    signal.signal(number, signal.SIG_DFL)
signal.signal(signal.SIGHUP, signal.SIG_IGN if sys.argv[1] == "ignore" else signal.SIG_DFL)
os.execv(sys.executable, [sys.executable, *sys.argv[2:]])
"""


class Launch:
    def __init__(self, test: unittest.TestCase, sighup: str = "default") -> None:
        repo, _ = feature_repo(test)
        self.results = results_folder(test)
        stubs = Stubs(test)
        self.pid_file = os.path.join(stubs.calls_folder, PID_FILE)
        write_program(
            os.path.join(stubs.folder, "claude"),
            SLEEPING_CLAUDE.format(python=sys.executable, pid_file=self.pid_file, seconds=STUB_SECONDS),
        )
        self.env = environment(test, stubs.folder)
        self.process = subprocess.Popen(
            [sys.executable, "-c", STARTER, sighup, LIGHTHOUSE, "launch", *launch_flags(repo, self.results)],
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        test.addCleanup(self.cleanup)
        wait_for(self.stub_started, COMMAND_SECONDS, "the claude stub to write its pid")
        with open(self.pid_file, encoding="utf-8") as handle:
            self.stub_pid = int(handle.read())

    def stub_started(self) -> bool:
        if self.process.poll() is not None:
            raise AssertionError("lighthouse launch exited {} before the child started".format(self.process.returncode))
        return os.path.exists(self.pid_file) and os.path.getsize(self.pid_file) > 0

    def send(self, number: int) -> None:
        os.kill(self.process.pid, number)

    def finish(self) -> Dict[str, Any]:
        stdout, stderr = self.process.communicate(timeout=COMMAND_SECONDS)
        return {"code": self.process.returncode, "stdout": stdout, "stderr": stderr}

    def cleanup(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.communicate(timeout=COMMAND_SECONDS)
        if os.path.exists(self.pid_file) and os.path.getsize(self.pid_file) > 0:
            with open(self.pid_file, encoding="utf-8") as handle:
                stop_quietly(int(handle.read()))

    def store_lines(self, kind: str) -> List[Dict[str, Any]]:
        store = self.env["PLUGIN_METRICS_DIR"]
        return [
            line
            for directory, _, names in os.walk(store)
            if os.path.basename(os.path.dirname(directory)) == "kind=" + kind
            for name in sorted(names)
            for line in json_lines(os.path.join(directory, name))
        ]


class InterruptedLaunchTest(unittest.TestCase):
    def assert_interrupted(self, launch: Launch, ran: Dict[str, Any], name: str, number: int) -> None:
        self.assertEqual(ran["code"], 128 + number, ran["stdout"] + ran["stderr"])
        reason = "lighthouse launch was interrupted by {}".format(name)
        line = json.loads(ran["stdout"].strip().splitlines()[-1])
        self.assertEqual((line["verdict"], line["reason"]), ("blocked", reason))
        self.assertEqual(referee_form_errors(H13, "blocked", line), ())
        self.assertEqual(read_json(os.path.join(launch.results, "launch.json")), line)
        ends = [event for event in launch.store_lines("event") if event["event"] == "run.end"]
        self.assertEqual(len(ends), 1, ends)
        self.assertEqual((ends[0]["verdict"], ends[0]["interrupted"], ends[0]["child_exit"]), ("blocked", name, None))
        summaries = launch.store_lines("summary")
        self.assertEqual(len(summaries), 1, summaries)
        summary = summaries[0]
        self.assertEqual((summary["verdict"], summary["interrupted"], summary["reason"]), ("blocked", name, reason))
        wait_for(lambda: not is_running(launch.stub_pid), COMMAND_SECONDS, "the claude stub to stop")

    def test_sigterm_while_the_child_runs_ends_the_run(self):
        launch = Launch(self)
        launch.send(signal.SIGTERM)
        self.assert_interrupted(launch, launch.finish(), "SIGTERM", signal.SIGTERM)

    def test_sigint_while_the_child_runs_ends_the_run(self):
        launch = Launch(self)
        launch.send(signal.SIGINT)
        self.assert_interrupted(launch, launch.finish(), "SIGINT", signal.SIGINT)

    def test_a_second_signal_starts_no_second_end(self):
        launch = Launch(self)
        launch.send(signal.SIGTERM)
        launch.send(signal.SIGTERM)
        self.assert_interrupted(launch, launch.finish(), "SIGTERM", signal.SIGTERM)

    def test_an_inherited_ignored_sighup_stays_ignored(self):
        launch = Launch(self, sighup="ignore")
        launch.send(signal.SIGHUP)
        time.sleep(SIGHUP_GAP_SECONDS)
        self.assertTrue(is_running(launch.stub_pid))
        self.assertIsNone(launch.process.poll())
        launch.send(signal.SIGTERM)
        ran = launch.finish()
        self.assert_interrupted(launch, ran, "SIGTERM", signal.SIGTERM)
        self.assertNotIn("SIGHUP", ran["stdout"])


if __name__ == "__main__":
    unittest.main()
