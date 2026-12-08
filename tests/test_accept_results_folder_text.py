import os
import unittest

from tests import accept_support as support

TEST_SKILL = os.path.join(support.ROOT, "skills", "test", "SKILL.md")
README = os.path.join(support.ROOT, "README.md")
RESULTS_INPUT = (
    "- `--results <dir>`: the results folder this run writes into, new or empty: "
    "`lighthouse launch` refuses a folder that holds anything, so every run gets its own."
)
REFUSED = (
    "Once the notice arrives, read `<results>/launch.json`, unless the command exited 2: then it refused the run, "
    "so take the reason from the refusal line it printed, never from `<results>/launch.json`, "
    "give any next launch a new results folder, and stop as Stopping early says."
)
OTHER_EXIT = (
    "When `lighthouse launch` exited with another code and wrote no `<results>/launch.json`, "
    "such as when it was killed, stop as Stopping early says, with the last line it printed as the reason."
)
REPLACED = "When `lighthouse launch` ended without writing `<results>/launch.json`"
README_PHRASES = (
    "refuses a results folder inside the checkout or one that is not empty",
    "A launch stopped by SIGINT, SIGTERM, SIGHUP or SIGQUIT records its run as blocked with `interrupted` "
    "naming the signal, and the next launch in the repository closes a run whose launch process ended "
    "without a run end, with `interrupted` set to `gone`.",
)


class ResultsFolderTextTest(unittest.TestCase):
    def test_the_test_skill_asks_for_a_new_or_empty_results_folder(self):
        inputs = support.section(support.plain_text(TEST_SKILL), "Inputs")

        self.assertIn(RESULTS_INPUT, inputs.splitlines())

    def test_the_test_skill_takes_a_refusal_from_the_printed_line(self):
        launching = support.section(support.plain_text(TEST_SKILL), "Launch")
        second_step = launching[launching.index("\n2. ") : launching.index("\n3. ")]

        self.assertIn(REFUSED, second_step)
        self.assertIn(OTHER_EXIT, launching)
        self.assertNotIn(REPLACED, launching)

    def test_the_readme_says_launch_refuses_a_used_folder_and_ends_interrupted_runs(self):
        readme = support.plain_text(README)

        for phrase in README_PHRASES:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, readme)
