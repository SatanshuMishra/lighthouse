import json
import os
import unittest

from lighthouse_tool import profile
from tests import scratch

FAULTY_SETUP = "python3 -m venv .venv && .venv/bin/pip install -e ."
UPGRADE = ".venv/bin/python -m pip install --upgrade pip"


def checked(test, **overrides):
    work, _ = scratch.make_repo(test)
    scratch.write_profile(work, scratch.sample_profile(**overrides))
    return work, profile.check_profile(work)


def of_kind(problems, kind):
    return [found for found in problems if found["kind"] == kind]


class ProfileEnvironmentTest(unittest.TestCase):
    def assert_one_pip_problem(self, problems, command):
        pip = of_kind(problems, "pip")
        self.assertEqual(len(pip), 1, problems)
        self.assertTrue(pip[0]["detail"].startswith(command + " installs into the virtual environment "), pip[0])
        return pip[0]

    def test_check_reports_a_setup_that_installs_with_the_bundled_pip(self):
        _, problems = checked(self, setup={"command": FAULTY_SETUP})

        pip = of_kind(problems, "pip")
        self.assertEqual(len(pip), 1, problems)
        self.assertIn(FAULTY_SETUP, pip[0]["detail"])
        self.assertIn(UPGRADE, pip[0]["detail"])

    def test_reports_the_environment_pip_form_and_accepts_it_after_an_upgrade(self):
        upgraded = "python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/pip install -e ."

        _, faulty = checked(self, setup={"command": FAULTY_SETUP})
        _, accepted = checked(self, setup={"command": upgraded})

        self.assert_one_pip_problem(faulty, FAULTY_SETUP)
        self.assertEqual(of_kind(accepted, "pip"), [], accepted)

    def test_reports_the_environment_python_form_and_accepts_upgrade_deps(self):
        python_form = "python3.9 -m venv .venv && .venv/bin/python -m pip install -e ."
        upgrade_deps = "python3 -m venv --upgrade-deps .venv && .venv/bin/python -m pip install -e ."

        _, faulty = checked(self, setup={"command": python_form})
        _, accepted = checked(self, setup={"command": upgrade_deps})

        self.assert_one_pip_problem(faulty, python_form)
        self.assertEqual(of_kind(accepted, "pip"), [], accepted)

    def test_reports_the_activated_form_and_accepts_it_after_an_upgrade(self):
        activated = "python3 -m venv .venv && . .venv/bin/activate && pip3 install -e ."
        upgraded = "python3 -m venv .venv && . .venv/bin/activate && pip install -U pip && pip install -e ."

        _, faulty = checked(self, setup={"command": activated})
        _, accepted = checked(self, setup={"command": upgraded})

        self.assert_one_pip_problem(faulty, activated)
        self.assertEqual(of_kind(accepted, "pip"), [], accepted)

    def test_reports_an_install_in_another_recorded_command_and_none_without_one(self):
        suite_install = ".venv/bin/pip install -e . && .venv/bin/python -m unittest discover"
        unparsed = "python3 -m venv .venv && .venv/bin/pip install 'unbalanced"

        _, in_suite = checked(self, setup={"command": "python3 -m venv .venv"}, suite={"command": suite_install, "junit": None})
        _, no_install = checked(
            self,
            setup={"command": "python3 -m venv .venv"},
            suite={"command": ".venv/bin/python -m unittest discover", "junit": None},
        )
        _, no_environment = checked(self, setup={"command": "git submodule update --init"})
        _, interpreter_pip = checked(self, setup={"command": "python3 -m pip install -e ."})
        _, virtualenv = checked(self, setup={"command": "virtualenv .venv && .venv/bin/pip install -e ."})
        _, unparseable = checked(self, setup={"command": unparsed})

        found = self.assert_one_pip_problem(in_suite, suite_install)
        self.assertIn(UPGRADE, found["detail"])
        for problems in (no_install, no_environment, interpreter_pip, virtualenv, unparseable):
            self.assertEqual(of_kind(problems, "pip"), [], problems)
        commands = of_kind(unparseable, "command")
        self.assertTrue(
            any(item["detail"].startswith(unparsed + " does not resolve: it cannot be parsed") for item in commands),
            unparseable,
        )

    def test_resolves_the_programs_of_the_environment_the_setup_creates(self):
        upgraded = "python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/pip install -e ."

        created, from_setup = checked(
            self, setup={"command": upgraded}, suite={"command": ".venv/bin/python -m unittest discover", "junit": None}
        )
        _, uncreated = checked(
            self,
            setup={"command": "git submodule update --init"},
            suite={"command": ".venv/bin/python -m unittest discover", "junit": None},
        )
        _, other_folder = checked(
            self,
            setup={"command": "python3 -m venv .venv"},
            suite={"command": ".env/bin/python -m unittest discover", "junit": None},
        )

        self.assertEqual(from_setup, [])
        self.assertFalse(os.path.exists(os.path.join(created, ".venv")))
        self.assertTrue(
            any("program .venv/bin/python " in item["detail"] for item in of_kind(uncreated, "command")), uncreated
        )
        self.assertTrue(
            any("program .env/bin/python " in item["detail"] for item in of_kind(other_folder, "command")), other_folder
        )

    def test_profile_check_command_exits_1_naming_the_pip_problem(self):
        work, _ = scratch.make_repo(self)
        scratch.write_profile(work, scratch.sample_profile(setup={"command": FAULTY_SETUP}))

        code, stdout, stderr = scratch.run_lighthouse(
            ["profile", "check", "--repo", work], scratch.environment(scratch.make_home(self))
        )

        self.assertEqual(code, 1, stderr)
        report = json.loads(stdout)
        self.assertIs(report["ok"], False)
        self.assertEqual([item["kind"] for item in report["problems"]], ["pip"], report)
        self.assertIn("lighthouse profile check: pip: " + report["problems"][0]["detail"], stderr.splitlines())


if __name__ == "__main__":
    unittest.main()
