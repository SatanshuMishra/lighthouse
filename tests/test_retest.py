import json
import os
import unittest

from lighthouse_tool import retest as retest_tool
from tests import scratch


def surface(name, paths):
    return {
        "name": name,
        "kind": "command line",
        "paths": paths,
        "driver": "the shell",
        "available": True,
        "sign_in": {"method": "none", "command": None},
        "credentials": [],
        "trials": 1,
    }


def project(test):
    work, _ = scratch.make_repo(test)
    scratch.commit_files(work, {"a/x.txt": "a\n", "b/y.txt": "b\n", "c/z.txt": "c\n"}, "add the surfaces")
    scratch.run_git(work, "push", "-q", "origin", "main")
    scratch.run_git(work, "checkout", "-q", "-b", "feat/x")
    scratch.commit_files(work, {"feature.txt": "the feature\n"}, "add the feature")
    scratch.run_git(work, "push", "-q", "-u", "origin", "feat/x")
    scratch.run_git(work, "checkout", "-q", "main")
    return work


def profile_file(test, surface_a_paths=("a",)):
    profile = scratch.sample_profile(surfaces=[surface("A", list(surface_a_paths)), surface("B", ["b"])])
    return scratch.write_profile(scratch.make_home(test), profile)


def path_entry(name, surface_name, status):
    return {
        "name": name,
        "kind": "new",
        "surface": surface_name,
        "expected": "it answers",
        "evidence": ["evidence/{}.txt".format(name)],
        "status": status,
        "retry": None,
        "core": None,
        "trials": None,
    }


def findings(paths, build_result="ok"):
    return {
        "version": 1,
        "suite": {
            "result": "passed",
            "reason": None,
            "failures": [],
            "pre_existing": [],
            "flaky": [],
            "core": None,
            "feature": None,
        },
        "build": {"result": build_result, "reason": None},
        "paths": paths,
        "spend": {"tokens": 100, "minutes": 1},
    }


def tips_of(work):
    return {
        "core": scratch.run_git(work, "rev-parse", "main").strip(),
        "feature": scratch.run_git(work, "rev-parse", "feat/x").strip(),
    }


def write_json(folder, name, value):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2) + "\n")


def previous_folder(test, work, paths, build_result="ok", with_findings=True, with_commits=True):
    folder = os.path.join(scratch.make_home(test), "previous")
    os.makedirs(os.path.join(folder, "evidence"))
    for path in paths:
        for item in path["evidence"]:
            with open(os.path.join(folder, item), "w", encoding="utf-8") as handle:
                handle.write("evidence of {}\n".format(path["name"]))
    if with_findings:
        write_json(folder, "findings.json", findings(paths, build_result))
    if with_commits:
        write_json(folder, "commits.json", tips_of(work))
    return folder


def commit_on(work, branch, files, message):
    scratch.run_git(work, "checkout", "-q", branch)
    scratch.commit_files(work, files, message)
    scratch.run_git(work, "push", "-q", "origin", branch)
    scratch.run_git(work, "checkout", "-q", "main")


def rewrite_feature(work):
    scratch.run_git(work, "checkout", "-q", "feat/x")
    scratch.run_git(work, "reset", "-q", "--hard", "main")
    scratch.commit_files(work, {"rewritten.txt": "a different feature\n"}, "rewrite the feature")
    scratch.run_git(work, "push", "-q", "--force", "origin", "feat/x")
    scratch.run_git(work, "checkout", "-q", "main")


def move_on(work, branch, source, destination, message):
    scratch.run_git(work, "checkout", "-q", branch)
    scratch.run_git(work, "mv", source, destination)
    scratch.run_git(work, "commit", "-q", "-m", message)
    scratch.run_git(work, "push", "-q", "origin", branch)
    scratch.run_git(work, "checkout", "-q", "main")


def pin_submodule_on(work, branch, commit, message):
    scratch.run_git(work, "checkout", "-q", branch)
    scratch.run_git(work, "update-index", "--add", "--cacheinfo", "160000,{},a/mod".format(commit))
    scratch.run_git(work, "commit", "-q", "-m", message)
    scratch.run_git(work, "push", "-q", "origin", branch)
    scratch.run_git(work, "checkout", "-q", "main")


def results_folder(test):
    return os.path.join(scratch.make_home(test), "results")


def retest(test, work, previous, results, profile):
    env = scratch.environment(scratch.make_home(test))
    arguments = [
        "retest",
        "--previous", previous,
        "--results", results,
        "--repo", work,
        "--core", "main",
        "--feature", "feat/x",
        "--profile", profile,
    ]
    return scratch.run_lighthouse(arguments, env)


def planned(test, work, previous, profile):
    results = results_folder(test)
    code, stdout, stderr = retest(test, work, previous, results, profile)
    test.assertEqual(code, 0, stderr)
    test.assertEqual(len(stdout.splitlines()), 1)
    return json.loads(stdout), results


def planned_in_process(work, paths, commits):
    surfaces = [surface("A", ["a"]), surface("B", ["b"])]
    return retest_tool.planned(work, findings(paths), commits, tips_of(work), surfaces)


def record_of(results):
    with open(os.path.join(results, "retest.json"), encoding="utf-8") as handle:
        return json.load(handle)


class RetestTest(unittest.TestCase):
    def test_failed_and_unproven_paths_retest(self):
        work = project(self)
        paths = [path_entry("open a", "A", "failed"), path_entry("open b", "B", "unproven")]
        previous = previous_folder(self, work, paths)
        commit_on(work, "feat/x", {"c/z.txt": "c changed\n"}, "change neither surface")
        plan, results = planned(self, work, previous, profile_file(self))
        self.assertFalse(plan["full"])
        self.assertEqual(plan["retest"], ["open a", "open b"])
        self.assertEqual(plan["carried"], [])
        self.assertEqual(plan["changed"], ["c/z.txt"])
        self.assertEqual(record_of(results), {**plan, "previous": previous, "carried_paths": []})

    def test_passed_path_on_a_touched_surface_retests_by_name(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        commits = tips_of(work)
        commit_on(work, "feat/x", {"a/x.txt": "a changed\n"}, "change surface A")
        plan = planned_in_process(work, paths, commits)
        self.assertFalse(plan["full"])
        self.assertEqual(plan["changed"], ["a/x.txt"])
        self.assertIn("open a", plan["retest"])
        self.assertNotIn("open a", plan["carried"])

    def test_untouched_passed_path_carries(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        commit_on(work, "feat/x", {"a/x.txt": "a changed\n"}, "change surface A only")
        plan, results = planned(self, work, previous, profile_file(self))
        self.assertEqual(plan["carried"], ["open b"])
        expected_entry = {
            "name": "open b",
            "kind": "new",
            "surface": "B",
            "expected": "it answers",
            "evidence": ["previous/evidence/open b.txt"],
            "status": "passed",
            "retry": None,
            "core": None,
            "trials": None,
        }
        self.assertEqual(record_of(results)["carried_paths"], [expected_entry])
        copied = os.path.join(results, "previous", "evidence", "open b.txt")
        self.assertTrue(os.path.isfile(copied))
        self.assertEqual(scratch.read_text(copied), "evidence of open b\n")

    def test_rewritten_history_retests_everything(self):
        work = project(self)
        paths = [path_entry("open a", "A", "failed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        rewrite_feature(work)
        plan, _ = planned(self, work, previous, profile_file(self))
        self.assertTrue(plan["full"])
        self.assertEqual(plan["retest"], ["open a", "open b"])
        self.assertEqual(plan["carried"], [])

    def test_moved_core_retests_only_paths_its_changes_touch(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        commits = tips_of(work)
        commit_on(work, "main", {"a/x.txt": "core changed a\n"}, "move core on surface A")
        plan = planned_in_process(work, paths, commits)
        self.assertEqual(
            plan,
            {"full": False, "changed": ["a/x.txt"], "retest": ["open a"], "carried": ["open b"]},
        )

    def test_rewound_core_retests_in_full(self):
        work = project(self)
        commit_on(work, "main", {"a/x.txt": "core changed a\n"}, "move core on surface A")
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        commits = tips_of(work)
        scratch.run_git(work, "reset", "-q", "--hard", "HEAD~1")
        scratch.run_git(work, "push", "-q", "--force", "origin", "main")
        plan = planned_in_process(work, paths, commits)
        self.assertEqual(plan, {"full": True, "changed": [], "retest": ["open a", "open b"], "carried": []})

    def test_refuses_without_findings(self):
        work = project(self)
        previous = previous_folder(self, work, [path_entry("open b", "B", "passed")], with_findings=False)
        results = results_folder(self)
        code, stdout, _ = retest(self, work, previous, results, profile_file(self))
        self.assertEqual(code, 2)
        self.assertIn("findings.json", json.loads(stdout)["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "retest.json")))

    def test_refuses_without_commits(self):
        work = project(self)
        previous = previous_folder(self, work, [path_entry("open b", "B", "passed")], with_commits=False)
        results = results_folder(self)
        code, stdout, _ = retest(self, work, previous, results, profile_file(self))
        self.assertEqual(code, 2)
        self.assertIn("commits.json", json.loads(stdout)["error"])
        self.assertFalse(os.path.exists(os.path.join(results, "retest.json")))

    def test_refuses_the_same_folder(self):
        work = project(self)
        previous = previous_folder(self, work, [path_entry("open b", "B", "passed")])
        code, stdout, _ = retest(self, work, previous, previous, profile_file(self))
        self.assertEqual(code, 2)
        self.assertIn("must differ", json.loads(stdout)["error"])
        self.assertFalse(os.path.exists(os.path.join(previous, "retest.json")))

    def test_blocked_previous_retests_everything(self):
        work = project(self)
        previous = previous_folder(self, work, [path_entry("open b", "B", "passed")], build_result="blocked")
        commit_on(work, "feat/x", {"c/z.txt": "c changed\n"}, "change neither surface")
        plan, _ = planned(self, work, previous, profile_file(self))
        self.assertTrue(plan["full"])
        self.assertEqual(plan["carried"], [])

    def test_previous_with_no_paths_retests_everything(self):
        work = project(self)
        previous = previous_folder(self, work, [])
        commit_on(work, "feat/x", {"c/z.txt": "c changed\n"}, "change neither surface")
        plan, _ = planned(self, work, previous, profile_file(self))
        self.assertTrue(plan["full"])
        self.assertEqual(plan["retest"], [])

    def test_surface_path_spelling_is_normalised(self):
        work = project(self)
        previous = previous_folder(self, work, [path_entry("open a", "A", "passed")])
        commit_on(work, "feat/x", {"a/x.txt": "a changed\n"}, "change surface A")
        plan, _ = planned(self, work, previous, profile_file(self, surface_a_paths=("./a/",)))
        self.assertEqual(plan["retest"], ["open a"])


    def test_file_moved_out_of_surface_touches_it(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        move_on(work, "feat/x", "a/x.txt", "c/x.txt", "move a file out of surface A")
        plan, _ = planned(self, work, previous, profile_file(self))
        self.assertFalse(plan["full"])
        self.assertEqual(plan["changed"], ["a/x.txt", "c/x.txt"])
        self.assertEqual(plan["retest"], ["open a"])
        self.assertEqual(plan["carried"], ["open b"])

    def test_ignored_submodule_change_touches_its_surface(self):
        work = project(self)
        ignored = '[submodule "a/mod"]\n\tpath = a/mod\n\turl = ./mod\n\tignore = all\n'
        commit_on(work, "main", {".gitmodules": ignored}, "ignore the submodule")
        pin_submodule_on(work, "feat/x", scratch.run_git(work, "rev-parse", "main~1").strip(), "pin the submodule")
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        pin_submodule_on(work, "feat/x", scratch.run_git(work, "rev-parse", "main").strip(), "move the submodule")
        plan, _ = planned(self, work, previous, profile_file(self))
        self.assertFalse(plan["full"])
        self.assertEqual(plan["changed"], ["a/mod"])
        self.assertEqual(plan["retest"], ["open a"])
        self.assertEqual(plan["carried"], ["open b"])

    def test_refuses_a_carried_path_whose_evidence_is_missing(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        os.remove(os.path.join(previous, "evidence", "open b.txt"))
        commit_on(work, "feat/x", {"a/x.txt": "changed\n"}, "touch surface A")
        results = results_folder(self)
        code, stdout, _ = retest(self, work, previous, results, profile_file(self))
        self.assertEqual(code, 2)
        self.assertIn("evidence/open b.txt", json.loads(stdout)["error"])
        self.assertFalse(os.path.exists(results))

    def test_refuses_absolute_carried_evidence(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), path_entry("open b", "B", "passed")]
        previous = previous_folder(self, work, paths)
        absolute = os.path.realpath(os.path.join(previous, "evidence", "open b.txt"))
        write_json(previous, "findings.json", findings([paths[0], {**paths[1], "evidence": [absolute]}]))
        commit_on(work, "feat/x", {"a/x.txt": "changed\n"}, "touch surface A")
        results = results_folder(self)
        code, stdout, _ = retest(self, work, previous, results, profile_file(self))
        self.assertEqual(code, 2)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/paths/1/evidence/0")
        self.assertIn("h14-lighthouse-findings", printed["error"])
        self.assertFalse(os.path.exists(results))

    def test_refuses_previous_findings_that_break_h14(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed"), {**path_entry("open b", "B", "passed"), "note": "kept by 0.5.0"}]
        previous = previous_folder(self, work, paths)
        results = results_folder(self)

        code, stdout, _ = retest(self, work, previous, results, profile_file(self))

        self.assertEqual(code, 2)
        printed = json.loads(stdout)
        self.assertEqual(printed["key"], "#/paths/1/note")
        self.assertIn("the previous findings.json is unusable", printed["error"])
        self.assertIn("from the lighthouse:test child session fails h14-lighthouse-findings", printed["error"])
        self.assertFalse(os.path.exists(results))

    def test_refuses_previous_suite_entries_that_are_not_test_ids(self):
        work = project(self)
        paths = [path_entry("open a", "A", "passed")]
        previous = previous_folder(self, work, paths)
        broken = findings(paths)
        write_json(previous, "findings.json", {**broken, "suite": {**broken["suite"], "flaky": [{"id": "tests.T.test_a"}]}})
        results = results_folder(self)

        code, stdout, _ = retest(self, work, previous, results, profile_file(self))

        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["key"], "#/suite/flaky/0")
        self.assertFalse(os.path.exists(results))

if __name__ == "__main__":
    unittest.main()
