import argparse
import json
import os
import unittest
from typing import Any, Dict
from unittest import mock

from lighthouse_tool import run_record, verdict
from tests import scratch
from tests.accept_support import blocked_line, read_json, write_json

FLAKY_PATH = "export writes the csv"
FLAKY_SUITE_TEST = "suite: tests.T.test_export"
FAILURES_LINE = {
    "verdict": "failures",
    "failures": [],
    "unproven": [],
    "flaky": [FLAKY_PATH, FLAKY_SUITE_TEST],
    "tokens": 100,
    "minutes": 2,
    "dollars": None,
    "pr": None,
}


class SummaryFlakyFailuresTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo, _ = scratch.make_repo(self)
        self.store = scratch.temporary_folder(self, "lh-summary-store-")
        self.results = scratch.temporary_folder(self, "lh-summary-results-")
        environ = {
            **scratch.base_environment(),
            "HOME": scratch.make_home(self),
            "PLUGIN_METRICS_DIR": self.store,
        }
        patcher = mock.patch.dict(os.environ, environ, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def summary_of(self, line: Dict[str, Any], reason: Any) -> Dict[str, Any]:
        options = argparse.Namespace(
            core="main", feature="feat/x", results=self.results, previous=None, final=False, spec=None, parent=None
        )
        recording = run_record.begun(self.repo, options)
        self.assertIsNotNone(recording)
        run_record.finished(recording, self.results, run_record.Ending(json.dumps(line), reason, 0, None))
        path = os.path.join(
            self.store, "plugin=lighthouse", "kind=summary", "repo=" + recording.repo, recording.run + ".json"
        )
        return read_json(path)

    def test_the_summary_lists_the_flaky_failures_the_verdict_wrote(self):
        write_json(os.path.join(self.results, verdict.FLAKY_FAILURES), {"flaky_failures": [FLAKY_PATH]})
        summary = self.summary_of(FAILURES_LINE, None)
        self.assertEqual(summary["flaky_failures"], [FLAKY_PATH])
        self.assertEqual(summary["failures"], 0)
        self.assertEqual(summary["flaky"], 2)

    def test_the_summary_flaky_failures_is_null_without_the_file(self):
        reason = "worktrees: the core branch does not exist"
        summary = self.summary_of(blocked_line(reason), None)
        self.assertIn("flaky_failures", summary)
        self.assertIsNone(summary["flaky_failures"])
        self.assertEqual(summary["verdict"], "blocked")

    def test_the_catalogue_describes_flaky_failures(self):
        catalogue = read_json(run_record.CATALOGUE)
        self.assertEqual(catalogue["summary"]["fields"]["flaky_failures"]["type"], "array")
        for reading in (
            catalogue["events"]["run.end"]["fields"]["verdict"]["reading"],
            catalogue["summary"]["fields"]["verdict"]["reading"],
        ):
            self.assertIn("flaky failure", reading)
            self.assertIn("confirmed failure", reading)


if __name__ == "__main__":
    unittest.main()
