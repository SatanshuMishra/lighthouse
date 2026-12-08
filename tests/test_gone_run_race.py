import argparse
import os
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

from lighthouse_tool import metrics_writer, process_tree, run_record
from tests import scratch
from tests.accept_support import json_lines, read_json

VERSION = "0.9.0"
RACING_RUN = "feat-racing.20261201T000000Z"
REAL_SUMMARY = {"verdict": "green", "interrupted": None, "usd": 7.25, "run_seconds": 5.0}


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

    def test_a_launch_that_ends_while_the_closer_checks_its_process_keeps_its_own_end(self):
        self.append(
            run_record.RUN_START,
            {"core": "main", "feature": "feat/racing", "pid": os.getpid(), "pid_started": process_tree.started_at(os.getpid())},
        )

        def ended_then_exited(pid: int, pid_started: float) -> bool:
            self.launch_ends_and_exits()
            return True

        options = argparse.Namespace(
            core="main", feature="feat/x", results=None, previous=None, final=False, spec=None, parent=None
        )
        with mock.patch.object(run_record, "is_gone", side_effect=ended_then_exited):
            recording = run_record.begun(self.repo, options)
        self.assertIsNotNone(recording)
        self.assertEqual([(end["verdict"], end.get("interrupted")) for end in self.ends()], [("green", None)])
        summary = self.summary()
        self.assertEqual((summary["verdict"], summary["interrupted"], summary["usd"]), ("green", None, 7.25))


if __name__ == "__main__":
    unittest.main()
