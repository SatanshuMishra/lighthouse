import argparse
import os
import subprocess
import sys
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

from lighthouse_tool import metrics_writer, process_tree, run_record
from tests import scratch
from tests.accept_support import json_lines, read_json

VERSION = "0.9.0"
RACING_RUN = "feat-racing.20261201T000000Z"
REAL_SUMMARY = {"verdict": "green", "interrupted": None, "usd": 7.25, "run_seconds": 5.0}
REAP_SECONDS = 30
real_kill = os.kill


class GoneRunRaceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo, _ = scratch.make_repo(self)
        self.folder = run_record.repository_folder(self.repo)
        self.store = scratch.temporary_folder(self, "lh-gone-race-store-")
        self.environ = {
            **scratch.base_environment(),
            "HOME": scratch.make_home(self),
            "PLUGIN_METRICS_DIR": self.store,
        }
        patcher = mock.patch.dict(os.environ, self.environ, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def append(self, event: str, fields: Dict[str, Any]) -> None:
        written = metrics_writer.append_event(
            run_record.PLUGIN, VERSION, self.folder, RACING_RUN, event, fields, environ=self.environ
        )
        self.assertIsNone(written)

    def launch_ends_and_exits(self) -> None:
        self.append(run_record.RUN_END, {"verdict": "green", "child_exit": 0, "run_seconds": 5.0})
        written = metrics_writer.write_summary(
            run_record.PLUGIN, VERSION, self.folder, RACING_RUN, REAL_SUMMARY, environ=self.environ
        )
        self.assertIsNone(written)

    def ends(self) -> List[Dict[str, Any]]:
        path = metrics_writer.event_path(self.store, run_record.PLUGIN, self.folder, RACING_RUN)
        return [event for event in json_lines(path) if event["event"] == run_record.RUN_END]

    def summary(self) -> Optional[Dict[str, Any]]:
        return read_json(metrics_writer.summary_path(self.store, run_record.PLUGIN, self.folder, RACING_RUN))

    def start_launch(self) -> "subprocess.Popen[bytes]":
        launch = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.reap, launch)
        return launch

    def reap(self, launch: "subprocess.Popen[bytes]") -> None:
        if launch.stdin is not None and not launch.stdin.closed:
            launch.stdin.close()
        launch.wait(timeout=REAP_SECONDS)

    def test_a_launch_that_ends_while_the_closer_checks_its_process_keeps_its_own_end(self):
        launch = self.start_launch()
        pid_started = process_tree.started_at(launch.pid)
        self.assertIsNotNone(pid_started)
        self.append(
            run_record.RUN_START,
            {"core": "main", "feature": "feat/racing", "pid": launch.pid, "pid_started": pid_started},
        )
        checked: List[int] = []

        def launch_ends_before_the_signal_lands(pid: int, number: int) -> None:
            if pid == launch.pid and number == 0 and not checked:
                checked.append(pid)
                self.launch_ends_and_exits()
                self.reap(launch)
            real_kill(pid, number)

        options = argparse.Namespace(
            core="main", feature="feat/x", results=None, previous=None, final=False, spec=None, parent=None
        )
        with mock.patch.object(os, "kill", side_effect=launch_ends_before_the_signal_lands):
            recording = run_record.begun(self.repo, options)
        self.assertEqual(checked, [launch.pid])
        self.assertIsNotNone(recording)
        self.assertEqual([(end["verdict"], end.get("interrupted")) for end in self.ends()], [("green", None)])
        summary = self.summary()
        self.assertEqual((summary["verdict"], summary["interrupted"], summary["usd"]), ("green", None, 7.25))


if __name__ == "__main__":
    unittest.main()
