import json
import os
import shutil
import signal
import unittest
from typing import Any, Dict, List, Sequence
from unittest import mock

from lighthouse_tool import launch, results
from lighthouse_tool.repo import Refusal
from tests import real_claude, scratch
from tests.accept_support import H13, read_bytes, read_json, referee_form_errors, write_text

RUN = "feat-x.20261208T000000Z"
OTHER_RUN = "feat-y.20261208T000000Z"


def folder_bytes(path: str) -> Dict[str, bytes]:
    files = (
        os.path.relpath(os.path.join(directory, name), path)
        for directory, _, names in os.walk(path)
        for name in names
    )
    return {name: read_bytes(os.path.join(path, name)) for name in sorted(files)}


def idle_wrapper(test: unittest.TestCase, outside: Dict[str, str]) -> str:
    folder = scratch.temporary_folder(test, "lh-claim-wrapper-")
    target = real_claude.installed_claude(outside) or os.path.join(folder, "no-installed-cli")
    return real_claude.write_wrapper(folder, target)


def summaries(store: str) -> List[Dict[str, Any]]:
    found = [
        os.path.join(directory, name)
        for directory, _, names in os.walk(store)
        if os.path.basename(os.path.dirname(directory)) == "kind=summary"
        for name in names
    ]
    return [read_json(path) for path in found]


class ResultsClaimTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo, _ = scratch.make_repo(self)
        self.store = scratch.temporary_folder(self, "lh-claim-store-")
        self.outside = dict(os.environ)
        self.wrapper = idle_wrapper(self, self.outside)
        environ = {
            **scratch.base_environment(),
            "HOME": scratch.make_home(self),
            "PLUGIN_METRICS_DIR": self.store,
            "PATH": os.pathsep.join([self.wrapper, os.environ.get("PATH", os.defpath)]),
        }
        patcher = mock.patch.dict(os.environ, environ, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def launched(self, flags: Sequence[str]) -> Any:
        code, printed, _ = launch.run(["launch", *flags])
        return code, json.loads(printed)

    def basic_flags(self, folder: str) -> List[str]:
        return ["--repo", self.repo, "--core", "main", "--feature", "feat/x", "--results", folder]

    def every_flag(self, folder: str) -> List[str]:
        elsewhere = scratch.temporary_folder(self, "lh-claim-inputs-")
        spec = write_text(os.path.join(elsewhere, "spec.md"), "# spec\n")
        record = write_text(os.path.join(elsewhere, "record.json"), "{}\n")
        previous = os.path.join(elsewhere, "previous")
        os.makedirs(previous)
        return [
            *self.basic_flags(folder),
            "--previous",
            previous,
            "--spec",
            spec,
            "--record",
            record,
            "--parent",
            "pipeline/feat-x.20261208T000000Z",
            "--final",
        ]

    def assert_not_empty_refusal(self, code: int, line: Dict[str, Any], folder: str) -> None:
        self.assertEqual(code, 2, line)
        self.assertEqual(referee_form_errors(H13, "refusal", line), ())
        self.assertTrue(line["error"].startswith("the results folder {} is not empty".format(folder)), line)
        self.assertEqual(len(real_claude.calls(self.wrapper)), 0)

    def test_a_launch_refuses_a_folder_an_earlier_launch_used(self):
        folder = scratch.temporary_folder(self, "lh-claim-used-")
        write_text(os.path.join(folder, "claim.json"), json.dumps({"run": OTHER_RUN}) + "\n")
        write_text(os.path.join(folder, "launch.json"), json.dumps({"verdict": "green"}) + "\n")
        write_text(os.path.join(folder, "child.json"), "{}\n")
        write_text(os.path.join(folder, "verdict.json"), json.dumps({"verdict": "green"}) + "\n")
        before = folder_bytes(folder)
        code, line = self.launched(self.every_flag(folder))
        self.assert_not_empty_refusal(code, line, folder)
        self.assertEqual(folder_bytes(folder), before)
        newest = max(summaries(self.store), key=lambda summary: summary["started"])
        self.assertEqual((newest["verdict"], newest["reason"]), ("blocked", line["error"]))

    def test_a_launch_refuses_a_folder_holding_any_file(self):
        folder = scratch.temporary_folder(self, "lh-claim-notes-")
        write_text(os.path.join(folder, "notes.txt"), "my notes\n")
        code, line = self.launched(self.basic_flags(folder))
        self.assert_not_empty_refusal(code, line, folder)
        self.assertEqual(folder_bytes(folder), {"notes.txt": b"my notes\n"})

    def test_a_launch_refused_before_its_claim_writes_nothing(self):
        folder = scratch.temporary_folder(self, "lh-claim-previous-")
        code, line = self.launched([*self.basic_flags(folder), "--previous", folder])
        self.assertEqual(code, 2, line)
        self.assertIn("--previous", line["error"])
        self.assertEqual(os.listdir(folder), [])
        self.assertEqual(len(real_claude.calls(self.wrapper)), 0)

    def test_a_claim_creates_the_claim_naming_the_run(self):
        absent = os.path.join(scratch.temporary_folder(self, "lh-claim-absent-"), "nested", "results")
        empty = scratch.temporary_folder(self, "lh-claim-empty-")
        for folder in (absent, empty):
            with self.subTest(folder=folder):
                results.claim(folder, RUN)
                self.assertEqual(os.listdir(folder), ["claim.json"])
                self.assertEqual(read_json(os.path.join(folder, "claim.json")), {"run": RUN})

    def test_a_second_claim_of_one_folder_is_refused(self):
        folder = scratch.temporary_folder(self, "lh-claim-twice-")
        results.claim(folder, RUN)
        with self.assertRaises(Refusal) as raised:
            results.claim(folder, OTHER_RUN)
        self.assertIn(folder, str(raised.exception))
        self.assertEqual(read_json(os.path.join(folder, "claim.json")), {"run": RUN})

    def test_an_interrupted_launch_sets_its_folder_aside_for_the_next_claim(self):
        folder = os.path.join(scratch.temporary_folder(self, "lh-claim-interrupted-"), "results")
        aside = "{}.{}".format(os.path.realpath(folder), RUN)
        self.addCleanup(shutil.rmtree, aside, ignore_errors=True)
        results.claim(folder, RUN)
        code, printed, told = launch.interrupted(None, folder, signal.SIGTERM, None)
        self.assertEqual(code, 128 + signal.SIGTERM)
        self.assertFalse(os.path.exists(folder))
        self.assertEqual(read_json(os.path.join(aside, "claim.json")), {"run": RUN})
        left = read_json(os.path.join(aside, "launch.json"))
        self.assertEqual(left, json.loads(printed))
        self.assertEqual(left["verdict"], "blocked")
        self.assertIn("SIGTERM", left["reason"])
        self.assertIn(aside, told)
        results.claim(folder, "next")
        self.assertEqual(read_json(os.path.join(folder, "claim.json")), {"run": "next"})

    def test_a_second_interrupted_launch_on_one_path_is_set_aside_beside_the_first(self):
        folder = os.path.join(scratch.temporary_folder(self, "lh-claim-twice-interrupted-"), "results")
        aside = "{}.{}".format(os.path.realpath(folder), RUN)
        for path in (aside, aside + "-2"):
            self.addCleanup(shutil.rmtree, path, ignore_errors=True)
        for _ in range(2):
            results.claim(folder, RUN)
            launch.interrupted(None, folder, signal.SIGINT, None)
        self.assertFalse(os.path.exists(folder))
        self.assertEqual(read_json(os.path.join(aside + "-2", "claim.json")), {"run": RUN})


if __name__ == "__main__":
    unittest.main()
