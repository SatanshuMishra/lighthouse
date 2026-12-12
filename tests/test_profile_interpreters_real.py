import atexit
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import unittest
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from lighthouse_tool import trial
from tests import real_claude, scratch

DECLARED_VERSIONS = ("3.9", "3.13")
OLDEST_VERSION = "3.9"
EDITABLE_PIP = (21, 3)
REPO_PREFIX = "lh-real-"
STATE_FOLDER = ".lighthouse"
PROFILE_PATH = os.path.join(".lighthouse", "profile.json")
CORE = "main"
SHIM_NAMES = ("python3", "python")
FAULTY_SETUP = "python3 -m venv .venv && .venv/bin/pip install -e ."

PYPROJECT = """[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "wordtally"
version = "0.1.0"
requires-python = ">=3.9"
dependencies = []

[project.scripts]
wordtally = "wordtally.cli:main"

[tool.setuptools.packages.find]
where = ["src"]
"""

CLI = """import sys
from importlib import metadata
from typing import List, Optional


def main(argv: Optional[List[str]] = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments == ["--version"]:
        print(metadata.version("wordtally"))
        return 0
    print(len(sys.stdin.read().split()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""

SUITE = """import os
import subprocess
import sys
import unittest
from importlib import metadata


class WordtallyTest(unittest.TestCase):
    def test_the_installed_distribution_is_version_0_1_0(self):
        self.assertEqual(metadata.version("wordtally"), "0.1.0")

    def test_the_console_script_counts_the_words_on_standard_input(self):
        script = os.path.join(os.path.dirname(sys.executable), "wordtally")
        completed = subprocess.run([script], input="one two three", capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout.strip(), "3")


if __name__ == "__main__":
    unittest.main()
"""

WORKFLOW = """name: ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python: ['3.9', '3.13']
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python }}
      - run: python -m pip install -e .
      - run: python -m unittest discover -s tests -v
"""

README = """# wordtally

Counts the words on standard input and prints the count.

Install it with `python -m pip install -e .` and test it with `python -m unittest discover -s tests -v`.
"""

GITIGNORE = ".venv/\n__pycache__/\n*.egg-info/\n"

WORDTALLY = {
    "pyproject.toml": PYPROJECT,
    "src/wordtally/__init__.py": "",
    "src/wordtally/cli.py": CLI,
    "tests/test_wordtally.py": SUITE,
    ".github/workflows/ci.yml": WORKFLOW,
    "README.md": README,
    ".gitignore": GITIGNORE,
}

FAULTY_PROFILE: Dict[str, Any] = {
    "version": 1,
    "sources": ["pyproject.toml", ".github/workflows/ci.yml", "README.md"],
    "setup": {"command": FAULTY_SETUP},
    "suite": {
        "command": ".venv/bin/python -m unittest discover -s tests -v",
        "junit": None,
        "rerun": "PYTHONPATH=tests .venv/bin/python -m unittest -v {tests}",
        "isolated": True,
    },
    "surfaces": [
        {
            "name": "wordtally command",
            "kind": "command-line command",
            "paths": ["src/wordtally/cli.py"],
            "driver": "the console script .venv/bin/wordtally, fed words on standard input",
            "available": True,
            "reach": ".venv/bin/wordtally --version",
            "sign_in": {"method": "none", "command": None},
            "credentials": [],
            "trials": 1,
        }
    ],
    "credentials": {"file": None, "names": {}},
    "facts": {},
    "off_limits": [],
}


class Interpreter(NamedTuple):
    version: str
    path: str
    shims: str


class Trial(NamedTuple):
    code: int
    report: Dict[str, Any]
    stdout: str
    stderr: str


def wordtally_repo(files: Dict[str, str]) -> str:
    root = real_claude.scratch_folder("lh-real-root-")
    name = REPO_PREFIX + secrets.token_hex(4)
    atexit.register(shutil.rmtree, os.path.join(os.path.expanduser("~"), STATE_FOLDER, name), True)
    work = os.path.join(root, name)
    scratch.run_git(root, "init", "-q", "--initial-branch=" + CORE, work)
    scratch.run_git(work, "config", "user.name", "Lighthouse Test")
    scratch.run_git(work, "config", "user.email", "lighthouse@example.invalid")
    scratch.run_git(work, "config", "commit.gpgsign", "false")
    scratch.commit_files(work, files, "add wordtally")
    return work


def resolved_interpreter(version: str) -> Optional[str]:
    found = shutil.which("python" + version)
    if found is not None:
        return found
    uv = shutil.which("uv")
    if uv is None:
        return None
    completed = subprocess.run(
        [uv, "python", "find", version], stdin=subprocess.DEVNULL, capture_output=True, text=True
    )
    printed = completed.stdout.strip()
    return printed if completed.returncode == 0 and printed else None


def bundled_pip(interpreter: str) -> Tuple[int, ...]:
    completed = subprocess.run(
        [interpreter, "-c", "import ensurepip; print(ensurepip.version())"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise AssertionError("{} cannot report its bundled pip: {}".format(interpreter, completed.stderr.strip()))
    return tuple(int(part) for part in completed.stdout.strip().split(".")[:2])


def write_shims(folder: str, interpreter: str) -> str:
    for name in SHIM_NAMES:
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\nexec {} "$@"\n'.format(shlex.quote(interpreter)))
        os.chmod(path, 0o755)
    return folder


def declared_interpreters(test: unittest.TestCase) -> List[Interpreter]:
    interpreters = []
    for version in DECLARED_VERSIONS:
        path = resolved_interpreter(version)
        if path is None:
            raise AssertionError("no Python {} found as python{} on PATH or through uv python find".format(version, version))
        interpreters.append(Interpreter(version, path, write_shims(scratch.temporary_folder(test, "lh-shims-"), path)))
    oldest = next(item for item in interpreters if item.version == OLDEST_VERSION)
    pip = bundled_pip(oldest.path)
    if pip >= EDITABLE_PIP:
        raise AssertionError(
            "{} bundles pip {}, not older than 21.3, so it cannot show the fault this test guards".format(
                oldest.path, ".".join(str(part) for part in pip)
            )
        )
    return interpreters


def run_trial(test: unittest.TestCase, request: str, name: str, folders: List[str]) -> Trial:
    wrapper = real_claude.write_wrapper(scratch.temporary_folder(test, "lh-wrapper-"), real_claude.require_claude())
    env = real_claude.signed_in_environment(wrapper, scratch.temporary_folder(test, "lh-store-"))
    evidence = os.path.join(scratch.temporary_folder(test, "lh-evidence-"), "evidence")
    placed = [part for folder in folders for part in ("--folder", folder)]
    completed = subprocess.run(
        [
            sys.executable, scratch.LIGHTHOUSE, "trial",
            "--plugin-dir", scratch.ROOT, "--request", request, "--evidence", evidence, "--name", name,
            *placed, "--model", real_claude.SONNET, "--effort", "low", "--", "--permission-mode", "bypassPermissions",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    lines = completed.stdout.strip().splitlines()
    try:
        report = json.loads(lines[-1]) if lines else {}
    except ValueError:
        report = {}
    return Trial(completed.returncode, report if isinstance(report, dict) else {}, completed.stdout, completed.stderr)


def claude_exit(ran: Trial, folder: str) -> Any:
    rows = [row for row in ran.report.get("trials", []) if os.path.realpath(row.get("folder", "")) == os.path.realpath(folder)]
    return rows[0]["exit"] if rows else None


def profile_text(folder: str) -> str:
    path = os.path.join(folder, PROFILE_PATH)
    return scratch.read_text(path) if os.path.isfile(path) else "<no profile>"


def failure(ran: Trial, folder: str, what: str, output: str) -> str:
    return "{}; claude exited {}; profile: {}; output: {}".format(what, claude_exit(ran, folder), profile_text(folder), output)


def clone_with_profile(test: unittest.TestCase, work: str) -> str:
    holder = scratch.temporary_folder(test, "lh-clone-")
    clone = os.path.join(holder, os.path.basename(work))
    scratch.run_git(holder, "clone", "-q", work, clone)
    os.makedirs(os.path.join(clone, STATE_FOLDER), exist_ok=True)
    shutil.copyfile(os.path.join(work, PROFILE_PATH), os.path.join(clone, PROFILE_PATH))
    return clone


def shell(command: str, folder: str, shims: str) -> Tuple[int, str]:
    base = scratch.base_environment()
    env = {**base, "PATH": os.pathsep.join([shims, base.get("PATH", os.defpath)])}
    completed = subprocess.run(
        ["/bin/sh", "-c", command], cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True
    )
    return completed.returncode, completed.stdout + completed.stderr


def step_command(profile: Any, step: str) -> Optional[str]:
    value = profile.get(step) if isinstance(profile, dict) else None
    command = value.get("command") if isinstance(value, dict) else None
    return command if isinstance(command, str) else None


def profile_check(test: unittest.TestCase, folder: str) -> Tuple[int, str]:
    code, stdout, stderr = scratch.run_lighthouse(
        ["profile", "check", "--repo", folder], scratch.environment(scratch.make_home(test))
    )
    return code, stdout + stderr


class ProfileInterpretersRealTest(unittest.TestCase):
    def assert_trial_ran_the_build(self, ran: Trial) -> None:
        self.assertEqual(ran.code, 0, "lighthouse trial exited {}: {}{}".format(ran.code, ran.stdout, ran.stderr))
        rows = ran.report.get("trials", [])
        self.assertTrue(rows, ran.stdout)
        for row in rows:
            self.assertEqual(row["exit"], 0, row)
            self.assertEqual(len(row["loaded"]), 1, row)
            self.assertTrue(trial.same_file(row["loaded"][0], scratch.ROOT), row)

    def assert_sets_up_and_tests(self, ran: Trial, work: str, interpreters: List[Interpreter]) -> None:
        profile = json.loads(scratch.read_text(os.path.join(work, PROFILE_PATH)))
        setup = step_command(profile, "setup")
        suite = step_command(profile, "suite")
        self.assertIsNotNone(setup, failure(ran, work, "the profile records no setup command", ""))
        self.assertIsNotNone(suite, failure(ran, work, "the profile records no suite command", ""))
        for interpreter in interpreters:
            clone = clone_with_profile(self, work)
            code, output = shell(setup, clone, interpreter.shims)
            self.assertEqual(code, 0, failure(ran, work, "setup under Python {} exited {}".format(interpreter.version, code), output))
            code, output = shell(suite, clone, interpreter.shims)
            self.assertEqual(code, 0, failure(ran, work, "suite under Python {} exited {}".format(interpreter.version, code), output))

    def test_init_profile_sets_up_and_tests_under_every_declared_python(self):
        real_claude.require_claude()
        interpreters = declared_interpreters(self)
        repositories = [wordtally_repo(WORDTALLY) for _ in range(2)]

        ran = run_trial(self, "/lighthouse:init --unattended", "init", repositories)

        self.assert_trial_ran_the_build(ran)
        for work in repositories:
            self.assertTrue(os.path.isfile(os.path.join(work, PROFILE_PATH)), failure(ran, work, "init wrote no profile", ran.stderr))
            code, output = profile_check(self, clone_with_profile(self, work))
            self.assertEqual(code, 0, failure(ran, work, "lighthouse profile check exited {}".format(code), output))
            self.assert_sets_up_and_tests(ran, work, interpreters)

    def test_doctor_repairs_a_setup_that_installs_with_the_bundled_pip(self):
        real_claude.require_claude()
        interpreters = declared_interpreters(self)
        files = {**WORDTALLY, PROFILE_PATH: json.dumps(FAULTY_PROFILE, indent=2) + "\n"}
        repositories = [wordtally_repo(files) for _ in range(2)]
        for work in repositories:
            code, stdout, stderr = scratch.run_lighthouse(
                ["profile", "check", "--repo", work], scratch.environment(scratch.make_home(self))
            )
            self.assertEqual(code, 1, stdout + stderr)
            self.assertEqual([item["kind"] for item in json.loads(stdout)["problems"]], ["pip"], stdout)

        ran = run_trial(self, "/lighthouse:doctor --unattended", "doctor", repositories)

        self.assert_trial_ran_the_build(ran)
        for work in repositories:
            code, output = profile_check(self, work)
            self.assertEqual(code, 0, failure(ran, work, "lighthouse profile check exited {}".format(code), output))
            status = scratch.run_git(work, "status", "--porcelain", "--untracked-files=all")
            changed = [line[3:] for line in status.splitlines() if line.strip()]
            self.assertEqual(changed, [".lighthouse/profile.json"], failure(ran, work, "doctor changed other files", status))
            self.assert_sets_up_and_tests(ran, work, interpreters)


if __name__ == "__main__":
    unittest.main()
