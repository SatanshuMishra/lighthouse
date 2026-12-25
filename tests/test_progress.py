import json
import os
import unittest

from tests import scratch


def lighthouse(test, *arguments):
    env = scratch.environment(scratch.make_home(test))
    return scratch.run_lighthouse(list(arguments), env)


def drive_mark(test, results, path, *rest):
    code, _, stderr = lighthouse(test, "mark", "--results", results, "--step", "drive", "--build", "feature", "--path", path, *rest)
    test.assertEqual(code, 0, stderr)


def progress(test, results):
    code, stdout, stderr = lighthouse(test, "progress", "--results", results)
    test.assertEqual(code, 0, stderr)
    return json.loads(stdout.strip().splitlines()[-1])


class ProgressTest(unittest.TestCase):
    def test_progress_tells_what_each_ended_path_showed_and_which_are_still_driven(self):
        results = scratch.temporary_folder(self, "lh-results-")
        lighthouse(self, "mark", "--results", results, "--step", "build", "--build", "feature", "start")
        lighthouse(self, "mark", "--results", results, "--step", "build", "--build", "feature", "end")
        drive_mark(self, results, "snow settles", "start")
        drive_mark(self, results, "snow settles", "--outcome", "passed", "end")
        drive_mark(self, results, "quick click", "start")
        drive_mark(self, results, "quick click", "--outcome", "failed", "--saw", "a snowball appeared", "end")
        drive_mark(self, results, "focus ring", "start")

        self.assertEqual(progress(self, results), {
            "step": "drive",
            "paths": [
                {"name": "snow settles", "build": "feature", "outcome": "passed", "saw": None},
                {"name": "quick click", "build": "feature", "outcome": "failed", "saw": "a snowball appeared"},
            ],
            "driving": [{"name": "focus ring", "build": "feature"}],
        })

    def test_a_path_driven_again_shows_only_its_latest_outcome(self):
        results = scratch.temporary_folder(self, "lh-results-")
        drive_mark(self, results, "quick click", "start")
        drive_mark(self, results, "quick click", "--outcome", "failed", "--saw", "a snowball appeared", "end")
        drive_mark(self, results, "snow settles", "start")
        drive_mark(self, results, "snow settles", "--outcome", "passed", "end")
        drive_mark(self, results, "quick click", "start")
        self.assertEqual(progress(self, results)["driving"], [{"name": "quick click", "build": "feature"}])
        drive_mark(self, results, "quick click", "--outcome", "passed", "end")

        self.assertEqual(progress(self, results)["paths"], [
            {"name": "snow settles", "build": "feature", "outcome": "passed", "saw": None},
            {"name": "quick click", "build": "feature", "outcome": "passed", "saw": None},
        ])

    def test_progress_reads_past_a_line_cut_short_and_an_end_mark_without_an_outcome(self):
        results = scratch.temporary_folder(self, "lh-results-")
        drive_mark(self, results, "snow settles", "start")
        drive_mark(self, results, "snow settles", "end")
        with open(os.path.join(results, "marks.jsonl"), "a", encoding="utf-8") as handle:
            handle.write('{"step": "drive", "bu')

        self.assertEqual(progress(self, results), {
            "step": "drive", "paths": [{"name": "snow settles", "build": "feature", "outcome": None, "saw": None}], "driving": [],
        })

    def test_progress_of_a_folder_without_marks_tells_nothing_ran(self):
        results = scratch.temporary_folder(self, "lh-results-")

        self.assertEqual(progress(self, results), {"step": None, "paths": [], "driving": []})


if __name__ == "__main__":
    unittest.main()
