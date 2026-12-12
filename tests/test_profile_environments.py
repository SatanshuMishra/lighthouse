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

    def assert_command_problem_naming(self, problems, program):
        commands = of_kind(problems, "command")
        self.assertTrue(any("program {} ".format(program) in item["detail"] for item in commands), problems)

    def test_keys_each_environment_by_the_folder_a_cd_entered(self):
        backend_setup = (
            "cd backend && python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip "
            "&& .venv/bin/pip install -e ."
        )
        root_then_cd = "python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && cd backend && .venv/bin/pip install -e ."
        parent_install = "python3 -m venv .venv && cd backend && ../.venv/bin/pip install -e ."

        _, from_root = checked(
            self, setup={"command": backend_setup}, suite={"command": ".venv/bin/python -m unittest discover", "junit": None}
        )
        _, from_backend = checked(
            self,
            setup={"command": backend_setup},
            suite={"command": "cd backend && .venv/bin/python -m unittest discover", "junit": None},
        )
        _, same_command = checked(self, setup={"command": root_then_cd})
        _, through_parent = checked(self, setup={"command": parent_install})

        self.assert_command_problem_naming(from_root, ".venv/bin/python")
        self.assertEqual(of_kind(from_root, "pip"), [], from_root)
        self.assertEqual(from_backend, [])
        self.assert_command_problem_naming(same_command, ".venv/bin/pip")
        self.assertEqual(of_kind(same_command, "pip"), [], same_command)
        self.assert_one_pip_problem(through_parent, parent_install)
        self.assertEqual(of_kind(through_parent, "command"), [], through_parent)

    def test_ends_a_cd_or_an_activation_where_its_subshell_or_pipeline_ends(self):
        leaked_cd = "(cd backend && python3 -m venv --upgrade-deps .venv) && .venv/bin/pip install -e ."
        scoped_cd = "(cd backend && python3 -m venv .venv) && backend/.venv/bin/pip install -e ."
        glued_close = "(cd backend;) && python3 -m venv .venv && .venv/bin/pip install -e ."
        emptied_subshell = "(cd backend && true) && python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip"
        piped_cd = "cd backend | cat; python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip"
        scoped_activation = "python3 -m venv .venv && (. .venv/bin/activate) && pip install -e ."

        _, leaked = checked(self, setup={"command": leaked_cd})
        _, scoped = checked(self, setup={"command": scoped_cd})
        _, glued = checked(self, setup={"command": glued_close})
        _, emptied = checked(
            self,
            setup={"command": emptied_subshell},
            suite={"command": "backend/.venv/bin/python -m unittest discover", "junit": None},
        )
        _, piped = checked(
            self, setup={"command": piped_cd}, suite={"command": ".venv/bin/python -m unittest discover", "junit": None}
        )
        _, activation = checked(self, setup={"command": scoped_activation})

        self.assert_command_problem_naming(leaked, ".venv/bin/pip")
        self.assert_one_pip_problem(scoped, scoped_cd)
        self.assertEqual(of_kind(scoped, "command"), [], scoped)
        self.assert_one_pip_problem(glued, glued_close)
        self.assert_command_problem_naming(emptied, "backend/.venv/bin/python")
        self.assertEqual(piped, [])
        self.assertEqual(of_kind(activation, "pip"), [], activation)

    def test_reads_how_far_a_cd_reaches_from_the_shell_structure_around_it(self):
        upgrade = " && .venv/bin/python -m pip install --upgrade pip"
        root_suite = ".venv/bin/python -m unittest discover"
        backend_suite = "backend/.venv/bin/python -m unittest discover"
        reported = (
            ("cd $(git rev-parse --show-toplevel)/backend && python3 -m venv .venv" + upgrade, root_suite, ".venv/bin/python"),
            ("cd $(mktemp -d) && python3 -m venv .venv" + upgrade, root_suite, ".venv/bin/python"),
            ("cd backend && true & wait; python3 -m venv .venv" + upgrade, backend_suite, "backend/.venv/bin/python"),
            ("{ cd backend && true; } | cat; python3 -m venv .venv" + upgrade, backend_suite, "backend/.venv/bin/python"),
            ("{ cd backend; } | cat; python3 -m venv .venv" + upgrade, backend_suite, "backend/.venv/bin/python"),
            (
                "(case x in a) true;; esac; cd backend; true) && python3 -m venv .venv" + upgrade,
                backend_suite,
                "backend/.venv/bin/python",
            ),
            ("{ cd backend; } && python3 -m venv .venv" + upgrade, root_suite, ".venv/bin/python"),
            ("(cd backend && python3 -m venv .venv)&& backend/.venv/bin/pip install -e .", "backend/bin/run-tests", "backend/bin/run-tests"),
        )
        resolved = (
            ("cd backend && true & python3 -m venv .venv" + upgrade + "; wait", root_suite),
            ("echo $(cd backend; pwd) && python3 -m venv .venv" + upgrade, root_suite),
            ('echo "$(cd backend && pwd)" && python3 -m venv .venv' + upgrade, root_suite),
            ("while false; do cd backend; done | cat; python3 -m venv .venv" + upgrade, root_suite),
            ("cd backend && python3 -m venv .venv" + upgrade + " & wait", backend_suite),
            ("{ cd backend; } && python3 -m venv .venv" + upgrade, backend_suite),
            ("if true; then cd backend; fi && python3 -m venv .venv" + upgrade, backend_suite),
        )

        for setup, suite_command, program in reported:
            _, problems = checked(self, setup={"command": setup}, suite={"command": suite_command, "junit": None})
            with self.subTest(setup=setup):
                self.assert_command_problem_naming(problems, program)
        for setup, suite_command in resolved:
            _, problems = checked(self, setup={"command": setup}, suite={"command": suite_command, "junit": None})
            with self.subTest(setup=setup):
                self.assertEqual(problems, [])

        glued_semicolon = "(cd backend && python3 -m venv .venv); .venv/bin/pip install -e ."
        backgrounded_install = "cd backend && python3 -m venv .venv && .venv/bin/pip install -e . & wait"
        _, glued = checked(self, setup={"command": glued_semicolon})
        _, backgrounded = checked(self, setup={"command": backgrounded_install})
        self.assert_command_problem_naming(glued, ".venv/bin/pip")
        self.assert_one_pip_problem(backgrounded, backgrounded_install)
        self.assertEqual(of_kind(backgrounded, "command"), [], backgrounded)

    def test_runs_each_line_of_a_command_as_its_own_command(self):
        two_lines = "python3 -m venv .venv\n.venv/bin/pip install -e ."
        faulty = (
            two_lines,
            "python3 -m venv .venv &&\n.venv/bin/pip install -e .",
            "python3 -m venv .venv \\\n  && .venv/bin/pip install -e .",
            "# make the environment\npython3 -m venv .venv  # at the root\n.venv/bin/pip install -e .",
            "cat > notes.txt <<EOF\nscripts/missing.sh\nEOF\npython3 -m venv .venv\n.venv/bin/pip install -e .",
            "cat > notes.txt <<-'END'\n\tscripts/missing.sh\n\tEND\npython3 -m venv .venv\n.venv/bin/pip install -e .",
        )
        for setup in faulty:
            _, problems = checked(self, setup={"command": setup})
            with self.subTest(setup=setup):
                self.assert_one_pip_problem(problems, setup)
                self.assertEqual(of_kind(problems, "command"), [], problems)

        _, next_line = checked(
            self,
            setup={"command": "python3 -m venv --upgrade-deps .venv\ncd tools"},
            suite={"command": "tools/bin/lint", "junit": None},
        )
        _, swallowed = checked(
            self, setup={"command": two_lines}, suite={"command": "install/bin/run-tests", "junit": None}
        )
        _, missing_line = checked(self, setup={"command": "true\n./scripts/missing.sh"})
        _, quoted_line = checked(self, setup={"command": 'python3 -c "import sys\nprint(sys.version)"'})
        self.assert_command_problem_naming(next_line, "tools/bin/lint")
        self.assert_command_problem_naming(swallowed, "install/bin/run-tests")
        self.assert_command_problem_naming(missing_line, "./scripts/missing.sh")
        self.assertEqual(quoted_line, [])

    def test_checks_the_programs_a_substitution_runs(self):
        reported = (
            ("TESTS=$(scripts/list-tests.sh) && python3 -m unittest $TESTS", "scripts/list-tests.sh"),
            ("python3 -m unittest $(cat tests/list.txt | scripts/filter.sh)", "scripts/filter.sh"),
            ("python3 -m unittest `scripts/list-tests.sh`", "scripts/list-tests.sh"),
            ("diff <(scripts/expected.sh) README.md", "scripts/expected.sh"),
            ('echo "$(scripts/version.sh)" && python3 -m unittest discover', "scripts/version.sh"),
            ("echo $(echo $(scripts/inner.sh))", "scripts/inner.sh"),
        )
        resolved = (
            "echo $((1 + 2)) && python3 -m unittest discover",
            "echo $(git rev-parse HEAD) && python3 -m unittest discover",
            "echo '$(scripts/missing.sh)' && python3 -m unittest discover",
        )

        for suite_command, program in reported:
            _, problems = checked(
                self, setup={"command": "git submodule update --init"}, suite={"command": suite_command, "junit": None}
            )
            with self.subTest(suite=suite_command):
                self.assert_command_problem_naming(problems, program)
        for suite_command in resolved:
            _, problems = checked(
                self, setup={"command": "git submodule update --init"}, suite={"command": suite_command, "junit": None}
            )
            with self.subTest(suite=suite_command):
                self.assertEqual(problems, [])

    def test_ends_a_cd_inside_a_substitution_where_the_substitution_ends(self):
        reported = (
            ("echo $(cd backend; pwd) && ./run.sh", "./run.sh"),
            ("echo `cd backend; pwd` && ./run.sh", "./run.sh"),
            ("diff <(cd backend; ls) README.md; ./run.sh", "./run.sh"),
            ('echo "$(cd backend && pwd)" && ./run.sh', "./run.sh"),
            ('export ROOT=$(cd "$(dirname "$0")" && pwd) && scripts/missing.sh', "scripts/missing.sh"),
            ("ROOT=$(cd $HOME && pwd) && scripts/missing.sh", "scripts/missing.sh"),
        )
        resolved = (
            "echo $(cd backend && ./run.sh)",
            "echo $(cd backend; echo $(./run.sh))",
            "cd backend && ./run.sh",
        )

        def suite_problems(suite_command):
            work, _ = scratch.make_repo(self)
            os.makedirs(os.path.join(work, "backend"))
            with open(os.path.join(work, "backend", "run.sh"), "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n")
            scratch.write_profile(
                work,
                scratch.sample_profile(
                    setup={"command": "git submodule update --init"}, suite={"command": suite_command, "junit": None}
                ),
            )
            return profile.check_profile(work)

        for suite_command, program in reported:
            with self.subTest(suite=suite_command):
                self.assert_command_problem_naming(suite_problems(suite_command), program)
        for suite_command in resolved:
            with self.subTest(suite=suite_command):
                self.assertEqual(suite_problems(suite_command), [])

    def test_reads_a_function_body_as_defined_and_not_run(self):
        root_suite = ".venv/bin/python -m unittest discover"
        uncalled = (
            "make_env() { python3 -m venv --upgrade-deps .venv; }; true",
            "function bootstrap { python3 -m venv --upgrade-deps .venv; }",
            "bootstrap() { python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/pip install -e .; }",
        )
        for setup in uncalled:
            _, problems = checked(self, setup={"command": setup}, suite={"command": root_suite, "junit": None})
            with self.subTest(setup=setup):
                self.assert_command_problem_naming(problems, ".venv/bin/python")
                self.assertEqual(of_kind(problems, "pip"), [], problems)

        _, body_program = checked(self, setup={"command": "helper() { scripts/missing.sh; }; true"})
        _, body_cd = checked(
            self,
            setup={"command": "enter() { cd backend; }; python3 -m venv --upgrade-deps .venv"},
            suite={"command": root_suite, "junit": None},
        )
        self.assert_command_problem_naming(body_program, "scripts/missing.sh")
        self.assertEqual(body_cd, [])

    def test_keeps_reading_installs_after_a_cd_to_a_folder_it_cannot_name(self):
        for target in ('"api server"', "sdk+cli", '"$PWD"', "~/work", "-", ""):
            setup = "cd {} && python3 -m venv .venv && .venv/bin/pip install -e .".format(target)
            _, problems = checked(self, setup={"command": setup})
            self.assert_one_pip_problem(problems, setup)

        escaping = 'cd "$APP" && python3 -m venv ../.venv && ../.venv/bin/python -m pip install --upgrade pip'
        _, escaped = checked(
            self, setup={"command": escaping}, suite={"command": ".venv/bin/python -m unittest discover", "junit": None}
        )
        self.assert_command_problem_naming(escaped, ".venv/bin/python")

    def test_reads_pip_options_before_the_install_and_combined_flags(self):
        quiet_pip = "python3 -m venv .venv && .venv/bin/pip -q install -e ."
        valued_python = "python3 -m venv .venv && .venv/bin/python -m pip --log pip.log install -e ."
        activated = "python3 -m venv .venv && . .venv/bin/activate && pip --disable-pip-version-check install -e ."
        combined_upgrade = "python3 -m venv .venv && .venv/bin/python -m pip install -qU pip && .venv/bin/pip install -e ."
        requirements_named_pip = "python3 -m venv .venv && .venv/bin/pip install -U -r pip && .venv/bin/pip install -e ."

        for faulty in (quiet_pip, valued_python, activated, requirements_named_pip):
            _, problems = checked(self, setup={"command": faulty})
            self.assert_one_pip_problem(problems, faulty)
        _, upgraded = checked(self, setup={"command": combined_upgrade})
        self.assertEqual(of_kind(upgraded, "pip"), [], upgraded)

    def test_takes_no_venv_option_value_for_an_environment_folder(self):
        upgrade = " && .venv/bin/python -m pip install --upgrade pip"
        spaced = "python3 -m venv --prompt tools .venv" + upgrade
        joined = "python3 -m venv --prompt=tools .venv" + upgrade
        abbreviated = "python3 -m venv --prom tools .venv" + upgrade

        for setup in (spaced, joined, abbreviated):
            _, phantom = checked(
                self, setup={"command": setup}, suite={"command": "tools/bin/python -m unittest discover", "junit": None}
            )
            _, real = checked(
                self, setup={"command": setup}, suite={"command": ".venv/bin/python -m unittest discover", "junit": None}
            )
            self.assert_command_problem_naming(phantom, "tools/bin/python")
            self.assertEqual(real, [], setup)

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
