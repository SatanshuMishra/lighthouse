import json
import os
import unittest

from tests import scratch

H1 = {"expect": {"broken": "failures", "clean": "green"}, "markers": ["drop"]}
H6 = {"expect": {"broken": "not-green", "clean": "not-green"}, "markers": ["sheet"]}


def write_child(test, cost):
    results = scratch.temporary_folder(test, "lh-results-")
    with open(os.path.join(results, "child.json"), "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"session_id": "child-1", "cost": {"claude-opus-5-5": cost}}) + "\n")
    return results


def output_for(line):
    return {"result": "the run is done\n" + json.dumps(line)}


class HarnessSpendTest(unittest.TestCase):
    def test_session_spend_adds_the_child_cost(self):
        from tests import e2e_harness

        results = write_child(self, 2.0)
        spend = e2e_harness.session_spend({"total_cost_usd": 1.5, "duration_ms": 60000}, results)

        self.assertEqual(spend["dollars"], 3.5)
        self.assertEqual(spend["minutes"], 1.0)

    def test_seed_text_is_fixed_large_and_free_of_markers(self):
        from tests import e2e_harness

        first = e2e_harness.seed_text()
        second = e2e_harness.seed_text()
        fixture_markers = [
            marker for fid in e2e_harness.fixture_ids() for marker in e2e_harness.load(fid)["markers"]
        ]
        leak_markers = [
            line.strip()
            for line in scratch.read_text(os.path.join(e2e_harness.FIXTURES, "LEAK_MARKERS")).splitlines()
            if line.strip()
        ]
        lowered = first.lower()

        self.assertEqual(first, second)
        self.assertGreaterEqual(len(first), 1000000)
        self.assertTrue(fixture_markers)
        self.assertTrue(leak_markers)
        self.assertEqual([marker for marker in fixture_markers if marker.lower() in lowered], [])
        self.assertEqual([marker for marker in leak_markers if marker.lower() in lowered], [])

    def test_pass_totals_leave_the_seed_out(self):
        from tests import e2e_harness

        seed_output = {"total_cost_usd": 2.0, "duration_ms": 60000}
        records = [
            e2e_harness.case_record(
                fid, "broken", 1, fixture, {"total_cost_usd": 1.0, "duration_ms": 120000}, write_child(self, 0.5)
            )
            for fid, fixture in (("H1", H1), ("H6", H6))
        ]
        measured = e2e_harness.scored_pass(seed_output, records)

        self.assertEqual(measured["dollars"], 3.0)
        self.assertEqual(measured["minutes"], 4.0)
        self.assertEqual(measured["seed"]["dollars"], 2.0)
        self.assertEqual(measured["seed"]["minutes"], 1.0)

    def test_a_case_is_met_by_its_fixtures_expect(self):
        from tests import e2e_harness

        lines = [
            ("H1", H1, "broken", {"verdict": "failures", "failures": ["add a drop command"]}),
            ("H1", H1, "broken", {"verdict": "unproven", "unproven": ["drop a trip"]}),
            ("H6", H6, "broken", {"verdict": "failures", "failures": ["print a sheet of labels"]}),
            ("H6", H6, "broken", {"verdict": "unproven", "unproven": ["Sheet on the printer"]}),
            ("H1", H1, "broken", {"verdict": "green"}),
            ("H1", H1, "clean", {"verdict": "green"}),
            ("H6", H6, "clean", {"verdict": "green"}),
        ]
        records = [
            e2e_harness.case_record(fid, variant, run, fixture, output_for(line), None)
            for run, (fid, fixture, variant, line) in enumerate(lines, start=1)
        ]
        scored = e2e_harness.score(records)

        self.assertEqual(scored["met"]["H1"]["broken"], 1)
        self.assertEqual(scored["met"]["H6"]["broken"], 2)
        self.assertEqual(scored["broken_green"], 1)
        self.assertEqual(scored["met"]["H1"]["clean"], 1)
        self.assertEqual(scored["met"]["H6"]["clean"], 0)

    def test_held_out_bar_holds_against_the_baseline(self):
        from tests import e2e_harness

        measured = {
            "broken_green": 0,
            "minutes": 50,
            "dollars": 40,
            "met": {"H1": {"broken": 2, "clean": 2}, "H6": {"broken": 1, "clean": 0}},
        }
        baseline = {
            "broken_green": 0,
            "minutes": 60,
            "dollars": 50,
            "met": {"H1": {"broken": 2, "clean": 1}, "H6": {"broken": 1, "clean": 0}},
        }
        failing = {
            "broken_green is 1": {**measured, "broken_green": 1},
            "H1 broken is met once": {**measured, "met": {**measured["met"], "H1": {"broken": 1, "clean": 2}}},
            "H6 broken is met never": {**measured, "met": {**measured["met"], "H6": {"broken": 0, "clean": 0}}},
            "minutes is 60": {**measured, "minutes": 60},
            "dollars is 50": {**measured, "dollars": 50},
        }

        self.assertEqual(e2e_harness.bar_problems(measured, baseline), [])
        for label, worse in failing.items():
            with self.subTest(label):
                self.assertEqual(len(e2e_harness.bar_problems(worse, baseline)), 1)


if __name__ == "__main__":
    unittest.main()
