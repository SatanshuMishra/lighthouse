import argparse
import os
import subprocess
import sys
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

from lighthouse_tool import metrics_writer, process_tree, run_record
from tests import scratch
from tests.accept_support import json_lines, read_json, wait_for

OLD_VERSION = "0.9.0"
PARENT = "pipeline/feat-a.20261201T000000Z"
OTHER_REPO = "another-repo"
PROCESS_SECONDS = 30
GONE_REASON = "the lighthouse launch process ended without writing a run end; a later launch closed the run"
START_FIELDS = {
    "core": "main",
    "feature": "feat/old",
    "results": "/tmp/old-results",
    "retest": False,
    "final": True,
    "spec": False,
}


class GoneRunsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo, _ = scratch.make_repo(self)
        self.folder = run_record.repository_folder(self.repo)
        self.store = scratch.temporary_folder(self, "lh-gone-store-")
        self.environ = {
            **scratch.base_environment(),
            "HOME": scratch.make_home(self),
            "PLUGIN_METRICS_DIR": self.store,
        }
        patcher = mock.patch.dict(os.environ, self.environ, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def seed(self, run: str, fields: Dict[str, Any], repo: Optional[str] = None, parent: Optional[str] = None) -> None:
        environ = {**self.environ, **({metrics_writer.PARENT_VARIABLE: parent} if parent else {})}
        written = metrics_writer.append_event(
            run_record.PLUGIN, OLD_VERSION, repo or self.folder, run, run_record.RUN_START, fields, environ=environ
        )
        self.assertIsNone(written)

    def seed_end(self, run: str) -> None:
        fields = {"verdict": "green", "child_exit": 0, "run_seconds": 5.0}
        written = metrics_writer.append_event(
            run_record.PLUGIN, OLD_VERSION, self.folder, run, run_record.RUN_END, fields, environ=self.environ
        )
        self.assertIsNone(written)

    def gone_identity(self) -> Dict[str, Any]:
        process = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
        )
        try:
            wait_for(lambda: process_tree.started_at(process.pid) is not None, PROCESS_SECONDS, "the start time to read")
            identity = {"pid": process.pid, "pid_started": process_tree.started_at(process.pid)}
        finally:
            process.stdin.close()
            process.wait(timeout=PROCESS_SECONDS)
        return identity

    def own_identity(self) -> Dict[str, Any]:
        return {"pid": os.getpid(), "pid_started": process_tree.started_at(os.getpid())}

    def events_of(self, run: str, repo: Optional[str] = None) -> List[Dict[str, Any]]:
        return json_lines(metrics_writer.event_path(self.store, run_record.PLUGIN, repo or self.folder, run))

    def summary_of(self, run: str) -> Optional[Dict[str, Any]]:
        path = metrics_writer.summary_path(self.store, run_record.PLUGIN, self.folder, run)
        return read_json(path) if os.path.exists(path) else None

    def ends_of(self, run: str, repo: Optional[str] = None) -> List[Dict[str, Any]]:
        return [event for event in self.events_of(run, repo) if event["event"] == run_record.RUN_END]

    def begin(self) -> run_record.Recording:
        options = argparse.Namespace(
            core="main", feature="feat/x", results=None, previous=None, final=False, spec=None, parent=None
        )
        recording = run_record.begun(self.repo, options)
        self.assertIsNotNone(recording)
        return recording

    def new_start(self, recording: run_record.Recording) -> Dict[str, Any]:
        return self.events_of(recording.run)[0]

    def test_run_start_records_the_launch_process(self):
        recording = self.begin()
        start = self.new_start(recording)
        self.assertEqual(start["event"], run_record.RUN_START)
        self.assertEqual(start["pid"], os.getpid())
        self.assertEqual(start["pid_started"], process_tree.started_at(os.getpid()))

    def test_a_gone_launch_is_closed_by_the_next_launch(self):
        gone = "feat-old.20261201T000000Z"
        self.seed(gone, {**START_FIELDS, **self.gone_identity()}, parent=PARENT)
        recording = self.begin()
        events = self.events_of(gone)
        self.assertEqual([event["event"] for event in events], [run_record.RUN_START, run_record.RUN_END])
        end = events[-1]
        self.assertEqual(
            (end["verdict"], end["child_exit"], end["run_seconds"], end["interrupted"], end["parent"]),
            ("blocked", None, None, "gone", PARENT),
        )
        self.assertEqual(end["plugin_version"], OLD_VERSION)
        new_path = metrics_writer.event_path(self.store, run_record.PLUGIN, self.folder, recording.run)
        gone_path = metrics_writer.event_path(self.store, run_record.PLUGIN, self.folder, gone)
        self.assertLessEqual(os.stat(gone_path).st_mtime_ns, os.stat(new_path).st_mtime_ns)
        self.assertLessEqual(end["ts"], self.new_start(recording)["ts"])
        summary = self.summary_of(gone)
        self.assertEqual(
            (summary["verdict"], summary["interrupted"], summary["reason"], summary["ended"], summary["run_seconds"]),
            ("blocked", "gone", GONE_REASON, None, None),
        )
        self.assertEqual((summary["parent"], summary["plugin_version"]), (PARENT, OLD_VERSION))
        self.assertEqual((summary["started"], summary["feature"], summary["final"]), (events[0]["ts"], "feat/old", True))

    def test_a_live_launch_is_left_open(self):
        live = "feat-live.20261201T000000Z"
        self.seed(live, {**START_FIELDS, **self.own_identity()})
        recording = self.begin()
        self.assertEqual(self.ends_of(live), [])
        self.assertIsNone(self.summary_of(live))
        self.assertEqual(self.new_start(recording)["pid"], os.getpid())

    def test_a_run_start_without_a_pid_is_left_open(self):
        unknown = "feat-unknown.20261201T000000Z"
        gone = "feat-gone.20261201T000000Z"
        self.seed(unknown, dict(START_FIELDS))
        self.seed(gone, {**START_FIELDS, **self.gone_identity()})
        recording = self.begin()
        self.assertEqual(self.ends_of(unknown), [])
        self.assertEqual(len(self.ends_of(gone)), 1)
        self.assertEqual(self.new_start(recording)["pid"], os.getpid())

    def test_an_ended_run_and_another_repositorys_run_are_not_closed(self):
        identity = self.gone_identity()
        ended = "feat-ended.20261201T000000Z"
        elsewhere = "feat-elsewhere.20261201T000000Z"
        gone = "feat-gone.20261201T000000Z"
        self.seed(ended, {**START_FIELDS, **identity})
        self.seed_end(ended)
        self.seed(elsewhere, {**START_FIELDS, **identity}, repo=OTHER_REPO)
        self.seed(gone, {**START_FIELDS, **identity})
        self.begin()
        self.assertEqual(len(self.ends_of(ended)), 1)
        self.assertEqual(self.ends_of(elsewhere, OTHER_REPO), [])
        self.assertEqual(len(self.ends_of(gone)), 1)

    def test_a_live_launch_whose_start_time_cannot_be_read_is_left_open(self):
        unreadable = "feat-unreadable.20261201T000000Z"
        self.seed(unreadable, {**START_FIELDS, "pid": os.getpid(), "pid_started": 1.0})
        with mock.patch.object(process_tree, "started_at", return_value=None):
            recording = self.begin()
        self.assertEqual(self.ends_of(unreadable), [])
        self.assertIsNone(self.summary_of(unreadable))
        start = self.new_start(recording)
        self.assertEqual(start["pid"], os.getpid())
        self.assertIsNone(start["pid_started"])


if __name__ == "__main__":
    unittest.main()
