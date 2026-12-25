import json
import os
import unittest

from lighthouse_tool import walk
from tests import scratch


def criterion(number, seen=True, path="snow on the menu", why=None):
    return {"number": number, "seen": seen, "path": path, "why": why}


def variant(name, path="snow on the menu", why=None):
    return {"name": name, "path": path, "why": why}


def written(folder, name, value):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle)
    return path


class WalkProblemsTest(unittest.TestCase):
    def test_a_walk_that_places_every_criterion_and_variant_has_no_problem(self):
        plan = {
            "criteria": [criterion("5.1"), criterion("5.2", seen=False, path=None, why="a library call with nothing on screen")],
            "variants": [variant("Ana Edition"), variant("dark theme", path="words over snow")],
        }

        self.assertEqual(walk.problems_of(plan, ("5.1", "5.2"), ("snow on the menu", "words over snow")), ())

    def test_a_criterion_of_the_record_with_no_entry_is_a_problem(self):
        plan = {"criteria": [criterion("5.1")], "variants": []}

        self.assertEqual(walk.problems_of(plan, ("5.1", "5.2"), None), ("criterion 5.2 of the record has no entry",))

    def test_an_entry_for_a_criterion_the_record_lacks_is_a_problem(self):
        plan = {"criteria": [criterion("5.1"), criterion("9.9")], "variants": []}

        self.assertEqual(walk.problems_of(plan, ("5.1",), None), ("criterion 9.9 is not in the record",))

    def test_a_criterion_listed_twice_is_a_problem(self):
        plan = {"criteria": [criterion("5.1"), criterion("5.1")], "variants": []}

        self.assertEqual(walk.problems_of(plan, ("5.1",), None), ("criterion 5.1 has more than one entry",))

    def test_a_seen_criterion_names_a_path_even_when_only_the_owner_can_show_it(self):
        plan = {
            "criteria": [criterion("5.1", path=None), criterion("5.2", path="  "), criterion("5.3", path=None, why="needs the owner's own computer")],
            "variants": [],
        }

        self.assertEqual(walk.problems_of(plan, None, None), tuple(
            "criterion {} is seen in the product and names no path: plan one, unproven with its cause when nothing here can walk it".format(number)
            for number in ("5.1", "5.2", "5.3")
        ))

    def test_a_criterion_not_seen_in_the_product_says_why(self):
        plan = {"criteria": [criterion("5.1", seen=False, path=None)], "variants": []}

        self.assertEqual(walk.problems_of(plan, None, None), ("criterion 5.1 is not seen in the product and does not say why",))

    def test_a_variant_names_a_path_even_when_nothing_here_can_visit_it(self):
        plan = {"criteria": [], "variants": [variant("Ana Edition", path=None), variant("Windows", path=None, why="no machine")]}

        self.assertEqual(walk.problems_of(plan, None, None), tuple(
            "variant {} names no path: plan one there, unproven with its cause when nothing here can visit it".format(name)
            for name in ("Ana Edition", "Windows")
        ))

    def test_an_entry_that_leaves_out_its_empty_keys_is_read_as_empty(self):
        plan = {"criteria": [{"number": "5.1", "seen": True}, {"number": "5.2", "seen": False}], "variants": [{"name": "Ana Edition"}]}

        self.assertEqual(walk.problems_of(plan, None, None), (
            "criterion 5.1 is seen in the product and names no path: plan one, unproven with its cause when nothing here can walk it",
            "criterion 5.2 is not seen in the product and does not say why",
            "variant Ana Edition names no path: plan one there, unproven with its cause when nothing here can visit it",
        ))

    def test_a_path_the_findings_do_not_hold_is_a_problem(self):
        plan = {"criteria": [criterion("5.1", path="the hint shows once")], "variants": [variant("dark theme", path="words over snow")]}

        self.assertEqual(walk.problems_of(plan, None, ("snow on the menu",)), (
            "criterion 5.1 names the path 'the hint shows once', which the findings do not hold",
            "variant dark theme names the path 'words over snow', which the findings do not hold",
        ))

    def test_without_findings_a_named_path_is_taken_as_planned(self):
        plan = {"criteria": [criterion("5.1", path="the hint shows once")], "variants": []}

        self.assertEqual(walk.problems_of(plan, None, None), ())


class WalkVerbTest(unittest.TestCase):
    def lighthouse(self, *arguments):
        return scratch.run_lighthouse(list(arguments), scratch.environment(scratch.make_home(self)))

    def test_the_verb_passes_a_walk_that_covers_the_record_and_the_findings(self):
        results = scratch.temporary_folder(self, "lh-results-")
        written(results, "walk.json", {"criteria": [criterion("5.1")], "variants": [variant("Ana Edition")]})
        record = written(results, "record.json", {"criteria": [{"number": "5.1"}]})
        findings = written(results, "findings.draft.json", {"paths": [{"name": "snow on the menu"}]})

        code, stdout, stderr = self.lighthouse("walk", "--results", results, "--record", record, "--findings", findings)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout.strip().splitlines()[-1]), {"ok": True, "problems": [], "walked": ["5.1"], "not_walked": []})

    def test_the_verb_exits_1_naming_each_problem(self):
        results = scratch.temporary_folder(self, "lh-results-")
        written(results, "walk.json", {"criteria": [criterion("5.1"), {"number": "5.3", "seen": True}], "variants": []})
        record = written(results, "record.json", {"criteria": [{"number": "5.1"}, {"number": "5.2"}, {"number": "5.3"}]})

        code, stdout, _ = self.lighthouse("walk", "--results", results, "--record", record)

        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.strip().splitlines()[-1]), {
            "ok": False,
            "problems": [
                "criterion 5.2 of the record has no entry",
                "criterion 5.3 is seen in the product and names no path: plan one, unproven with its cause when nothing here can walk it",
            ],
            "walked": ["5.1"],
            "not_walked": ["5.3"],
        })

    def test_the_verb_reads_the_record_the_results_folder_holds_when_none_is_named(self):
        results = scratch.temporary_folder(self, "lh-results-")
        written(results, "walk.json", {"criteria": [criterion("5.1")], "variants": []})
        written(results, "record.json", {"criteria": [{"number": "5.1"}, {"number": "5.2"}]})

        code, stdout, _ = self.lighthouse("walk", "--results", results)

        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.strip().splitlines()[-1])["problems"], ["criterion 5.2 of the record has no entry"])

    def test_the_verb_refuses_a_results_folder_with_no_walk(self):
        results = scratch.temporary_folder(self, "lh-results-")

        code, _, stderr = self.lighthouse("walk", "--results", results)

        self.assertEqual(code, 2)
        self.assertIn("walk.json", stderr)

    def test_the_verb_refuses_a_walk_of_another_shape(self):
        results = scratch.temporary_folder(self, "lh-results-")
        written(results, "walk.json", {"criteria": [{"number": "5.1"}], "variants": []})

        code, _, stderr = self.lighthouse("walk", "--results", results)

        self.assertEqual(code, 2)
        self.assertIn("seen", stderr)


if __name__ == "__main__":
    unittest.main()
