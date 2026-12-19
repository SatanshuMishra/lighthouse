import fcntl
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import unittest
from typing import NamedTuple
from unittest import mock

from lighthouse_tool import process_tree, suite
from lighthouse_tool import profile as profile_tool
from tests import scratch

JUNIT_SUITE = """set -e
if [ -f reports/$LIGHTHOUSE_BUILD-rerun.xml ] && [ -f .first-run-done ]; then
  cp reports/$LIGHTHOUSE_BUILD-rerun.xml report.xml
else
  cp reports/$LIGHTHOUSE_BUILD.xml report.xml
fi
touch .first-run-done
"""


SERVE = """import http.server
import sys
import time


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *arguments):
        pass


server = http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
server.timeout = 0.5
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    server.handle_request()
"""

FETCH = """import sys
import time
import urllib.error
import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
url = "http://127.0.0.1:{}/feature.txt".format(sys.argv[1])
deadline = time.monotonic() + 10
while True:
    try:
        opener.open(url, timeout=2)
        sys.exit(0)
    except urllib.error.HTTPError:
        sys.exit(1)
    except OSError:
        if time.monotonic() > deadline:
            sys.exit(2)
        time.sleep(0.2)
"""


FAILING_PS = "#!/bin/sh\nexit 1\n"

PS_WITHOUT_LSTART = """#!/bin/sh
case "$*" in *lstart*) echo 'ps: bad -o argument' >&2; exit 1;; esac
exec /bin/ps "$@"
"""

def has_ended(pid):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def junit(outcomes):
    cases = "".join(
        '<testcase classname="tests.T" name="{}">{}</testcase>'.format(
            name, '<failure message="boom"/>' if outcome == "failed" else ""
        )
        for name, outcome in outcomes.items()
    )
    return '<?xml version="1.0"?><testsuite name="tests">{}</testsuite>\n'.format(cases)


def project_with(test, files, profile):
    work, _ = scratch.make_repo(test)
    scratch.write_profile(work, profile)
    scratch.commit_files(work, {**files, ".lighthouse/profile.json": read(work, ".lighthouse/profile.json")}, "add the project")
    scratch.run_git(work, "push", "-q", "origin", "main")
    scratch.run_git(work, "checkout", "-q", "-b", "feat/x")
    scratch.commit_files(work, {"feature.txt": "the feature\n"}, "add the feature")
    scratch.run_git(work, "push", "-q", "-u", "origin", "feat/x")
    scratch.run_git(work, "checkout", "-q", "main")
    return work


def junit_project(test, reports):
    files = {"suite.sh": JUNIT_SUITE}
    report_files = {"reports/{}.xml".format(name): junit(outcomes) for name, outcomes in reports.items()}
    profile = scratch.sample_profile(suite={"command": "sh suite.sh", "junit": "report.xml"})
    return project_with(test, {**files, **report_files}, profile)


def read(repo, relative_path):
    with open(os.path.join(repo, relative_path), encoding="utf-8") as handle:
        return handle.read()


def lighthouse(test, subcommand, work, results, *extra):
    env = scratch.environment(scratch.make_home(test))
    branches = ["--core", "main", "--feature", "feat/x"] if subcommand != "release" else []
    return scratch.run_lighthouse([subcommand, "--repo", work, *branches, "--results", results, *extra], env)


def started_server(test, results, build):
    pid_file = os.path.join(results, build + "-start.pid")
    exit_file = os.path.join(results, build + "-start.exit")
    script = "(python3 -c 'import time; time.sleep(600)') < /dev/null & echo $! > {}; wait $!; echo $? > {}".format(
        shlex.quote(pid_file), shlex.quote(exit_file)
    )
    shell = subprocess.Popen(
        ["/bin/sh", "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    test.addCleanup(ended_shell, shell)
    pid = condition_within(lambda: pid_in(pid_file), 30, build + "-start.pid")
    test.addCleanup(process_tree.send, pid, signal.SIGKILL)
    return shell, pid, exit_file


def ended_shell(shell):
    if shell.poll() is None:
        shell.kill()
    shell.wait(timeout=30)


def ended_session(process):
    process_tree.send_group(process.pid, signal.SIGKILL)
    process.wait(timeout=30)


def pid_in(path):
    if not os.path.exists(path):
        return None
    text = read(os.path.dirname(path), os.path.basename(path)).strip()
    return int(text) if text.isdigit() else None


def condition_within(found, seconds, what):
    deadline = time.monotonic() + seconds
    value = found()
    while value is None or value is False:
        if time.monotonic() > deadline:
            raise AssertionError("{} did not appear within {} seconds".format(what, seconds))
        time.sleep(0.1)
        value = found()
    return value


def stub_folder(test, scripts):
    folder = os.path.join(scratch.make_home(test), "stubs")
    os.makedirs(folder)
    for name, script in scripts.items():
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(script)
        os.chmod(path, 0o755)
    return folder


def results_folder(test):
    return os.path.join(scratch.make_home(test), "results")


def suite_of(test, work):
    results = results_folder(test)
    code, stdout, stderr = lighthouse(test, "suite", work, results)
    test.assertEqual(code, 0, stderr)
    return json.loads(stdout)


def head_of(worktree):
    return scratch.run_git(worktree, "rev-parse", "HEAD").strip()


def is_detached(worktree):
    return scratch.run_git(worktree, "rev-parse", "--abbrev-ref", "HEAD").strip() == "HEAD"


def listed_worktrees(work):
    porcelain = scratch.run_git(work, "worktree", "list", "--porcelain")
    return [os.path.realpath(line[len("worktree "):]) for line in porcelain.splitlines() if line.startswith("worktree ")]


def tips_of(work):
    return {
        "core": scratch.run_git(work, "rev-parse", "main").strip(),
        "feature": scratch.run_git(work, "rev-parse", "feat/x").strip(),
    }


def suite_in(test, work, home):
    results = os.path.join(scratch.temporary_folder(test, "lh-results-"), "results")
    code, stdout, stderr = scratch.run_lighthouse(
        ["suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results],
        scratch.environment(home),
    )
    test.assertEqual(code, 0, stderr)
    return json.loads(stdout)


def counting_suite(counter, then="true"):
    return 'echo "$LIGHTHOUSE_BUILD" >> {}; {}'.format(counter, then)


def runs_of(counter, build):
    if not os.path.exists(counter):
        return 0
    with open(counter, encoding="utf-8") as handle:
        return handle.read().split().count(build)


def change_feature_profile(work, profile):
    scratch.run_git(work, "checkout", "-q", "feat/x")
    scratch.commit_files(work, {".lighthouse/profile.json": json.dumps(profile, indent=2) + "\n"}, "change the profile")
    scratch.run_git(work, "push", "-q", "origin", "feat/x")
    scratch.run_git(work, "checkout", "-q", "main")


def stored_core_results(home):
    found = []
    for folder, _, names in os.walk(os.path.join(home, ".lighthouse")):
        if os.path.basename(folder) == "core-suites":
            found.extend(json.loads(read(folder, name)) for name in names if name.endswith(".json"))
    return found


def rerun_project(test, counter, reports, rerun, suite_script="cp reports/$LIGHTHOUSE_BUILD.xml report.xml"):
    report_files = {"reports/{}.xml".format(name): junit(outcomes) for name, outcomes in reports.items()}
    suite = {
        "command": counting_suite(counter, suite_script),
        "junit": "report.xml",
        "rerun": rerun,
    }
    return project_with(test, {"suite.sh": JUNIT_SUITE, **report_files}, scratch.sample_profile(suite=suite))


TWO_RUNNERS = "cp reports/$LIGHTHOUSE_BUILD-unit.xml unit.xml; cp reports/$LIGHTHOUSE_BUILD-api.xml api.xml"


def two_report_project(test, counter, reports, rerun):
    report_files = {"reports/{}.xml".format(name): junit(outcomes) for name, outcomes in reports.items()}
    suite = {"command": counting_suite(counter, TWO_RUNNERS), "junit": ["unit.xml", "api.xml"], "rerun": rerun}
    return project_with(test, report_files, scratch.sample_profile(suite=suite))


def schema_details(test, junit_value):
    work, _ = scratch.make_repo(test)
    path = scratch.write_profile(work, scratch.sample_profile(suite={"command": "true", "junit": junit_value}))
    return [found["detail"] for found in profile_tool.check_profile(work, path) if found["kind"] == "schema"]


def timed_suite(outside):
    stamp = 'python3 -c "import time; print(time.time())" > {}/$LIGHTHOUSE_BUILD.{}'
    return "{}; sleep 1; {}".format(stamp.format(outside, "start"), stamp.format(outside, "end"))


def interval_of(outside, build):
    return float(read(outside, build + ".start")), float(read(outside, build + ".end"))


FEATURE_FAILS = 'test "$LIGHTHOUSE_BUILD" = core'
CLEAN_REPORT = "cp reports/clean.xml report.xml"


TURN_IS_HELD = (
    "python3 -c \"import fcntl, os, sys; "
    "descriptor = os.open(os.path.join(os.environ['HOME'], '.mitosis', 'test-run.lock'), os.O_RDWR | os.O_CREAT, 0o644)\n"
    "try:\n    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
    "except BlockingIOError:\n    sys.exit(0)\n"
    "sys.exit(1)\""
)


def turn_is_free(lock):
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(descriptor)
    return True


def in_session(pid, session):
    try:
        return os.getsid(pid) == session
    except OSError:
        return False


def members_of(session):
    listing = subprocess.run(["ps", "-A", "-o", "pid=,stat="], capture_output=True, text=True, check=True).stdout
    rows = [line.split() for line in listing.splitlines() if line.strip()]
    return [int(row[0]) for row in rows if not row[1].startswith("Z") and in_session(int(row[0]), session)]


def session_is_gone(session):
    return not members_of(session)


def ended_members(session):
    for pid in members_of(session):
        process_tree.send(pid, signal.SIGKILL)


def killed_if_recorded(path):
    pid = pid_in(path)
    if pid is not None:
        process_tree.send(pid, signal.SIGKILL)


def signal_files(test):
    outside = scratch.temporary_folder(test, "lh-turn-")
    started, release = os.path.join(outside, "started"), os.path.join(outside, "release")
    os.mkfifo(release)
    return started, release


def python_step(code, *arguments):
    return " ".join(["python3", "-c", shlex.quote(code), *(shlex.quote(argument) for argument in arguments)])


class HeldSuite(NamedTuple):
    holder: "subprocess.Popen[bytes]"
    member: int
    session: int
    lock: str


LEAVER = """import os, sys
os.setpgid(0, 0)
open(sys.argv[1], "w").write(str(os.getpid()))
open(sys.argv[2]).read()
"""

FORKER = """import fcntl, os, sys
os.setpgid(0, 0)
turn = os.open(sys.argv[3], os.O_RDWR)
open(sys.argv[1], "w").write(str(os.getpid()))
while True:
    try:
        fcntl.flock(turn, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except BlockingIOError:
        pass
fcntl.flock(turn, fcntl.LOCK_UN)
for number in range(300):
    if os.fork() == 0:
        open(sys.argv[2]).read()
        os._exit(0)
open(sys.argv[2]).read()
"""

GROUP_SERVICE = """import os, sys
reader, writer = os.pipe()
if os.fork() == 0:
    os.setpgid(0, 0)
    quiet = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(quiet, stream)
    open(sys.argv[1], "w").write(str(os.getpid()))
    os.write(writer, b"ready")
    open(sys.argv[2]).read()
    os._exit(0)
os.read(reader, 5)
"""

ORPHANER = """import os, sys
reader, writer = os.pipe()
if os.fork() == 0:
    if os.fork() == 0:
        os.setpgid(0, 0)
        os.write(writer, str(os.getpid()).encode())
        open(sys.argv[2]).read()
    os._exit(0)
os.wait()
orphan = os.read(reader, 32).decode()
open(sys.argv[1], "w").write(orphan)
open(sys.argv[2]).read()
"""


DAEMON = """import os
import sys

if os.fork() == 0:
    os.setsid()
    with open(sys.argv[2], "w", encoding="utf-8") as recorded:
        recorded.write(str(os.getpid()))
    with open(sys.argv[1], encoding="utf-8") as release:
        release.read()
    os._exit(0)
"""


class SuiteTest(unittest.TestCase):
    def test_the_suite_runs_inside_the_shared_test_run_turn(self):
        profile = scratch.sample_profile(suite={"command": TURN_IS_HELD, "junit": None})
        result = suite_of(self, project_with(self, {}, profile))
        self.assertEqual(result["result"], "passed", result)

    def held_suite(self, command, started, home=None):
        work = project_with(self, {}, scratch.sample_profile(suite={"command": command, "junit": None}))
        home = home or scratch.make_home(self)
        arguments = ["suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results_folder(self)]
        holder = subprocess.Popen(
            [sys.executable, scratch.LIGHTHOUSE, *arguments],
            env=scratch.environment(home),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(ended_shell, holder)
        member = condition_within(lambda: pid_in(started), 60, "a process id from the FEATURE suite")
        session = os.getsid(member)
        self.addCleanup(ended_members, session)
        return HeldSuite(holder, member, session, os.path.join(home, ".mitosis", "test-run.lock"))

    def assert_ended_by(self, held, number):
        os.kill(held.holder.pid, number)
        held.holder.wait(timeout=30)
        condition_within(lambda: session_is_gone(held.session), 30, "the end of every process in the suite's session")
        self.assertTrue(turn_is_free(held.lock))

    def test_a_killed_holder_ends_its_suite(self):
        started, release = signal_files(self)
        held = self.held_suite("echo $$ > {}; cat {} > /dev/null".format(shlex.quote(started), shlex.quote(release)), started)
        self.assert_ended_by(held, signal.SIGKILL)

    def test_a_killed_holder_ends_a_suite_that_leaves_its_process_group(self):
        started, release = signal_files(self)
        held = self.held_suite(python_step(LEAVER, started, release), started)
        self.assertNotEqual(os.getpgid(held.member), held.session)
        self.assert_ended_by(held, signal.SIGKILL)

    def test_a_killed_holder_ends_a_suite_whose_member_forks_as_the_holder_dies(self):
        started, release = signal_files(self)
        home = scratch.make_home(self)
        held = self.held_suite(python_step(FORKER, started, release, os.path.join(home, ".mitosis", "test-run.lock")), started, home)
        self.assertNotEqual(os.getpgid(held.member), held.session)
        self.assert_ended_by(held, signal.SIGKILL)

    def test_a_terminated_holder_ends_an_orphan_its_suite_left(self):
        started, release = signal_files(self)
        held = self.held_suite(python_step(ORPHANER, started, release), started)
        self.assertNotEqual(os.getpgid(held.member), held.session)
        self.assert_ended_by(held, signal.SIGTERM)

    def test_a_daemon_left_by_setup_does_not_keep_the_turn(self):
        outside = scratch.temporary_folder(self, "lh-daemon-")
        release, recorded = os.path.join(outside, "release"), os.path.join(outside, "daemon.pid")
        os.mkfifo(release)
        profile = scratch.sample_profile(
            setup={"command": "python3 daemon.py {} {}".format(shlex.quote(release), shlex.quote(recorded))},
            suite={"command": "true", "junit": None},
        )
        work = project_with(self, {"daemon.py": DAEMON}, profile)
        home = scratch.make_home(self)
        self.addCleanup(killed_if_recorded, recorded)

        self.assertEqual(suite_in(self, work, home)["result"], "passed")

        daemon = condition_within(lambda: pid_in(recorded), 30, "the daemon's process id")
        self.assertTrue(turn_is_free(os.path.join(home, ".mitosis", "test-run.lock")))
        os.kill(daemon, 0)
        with open(release, "w", encoding="utf-8"):
            pass

    def test_a_service_setup_leaves_in_its_own_group_reaches_the_suite(self):
        outside = scratch.temporary_folder(self, "lh-service-")
        release, recorded = os.path.join(outside, "release"), os.path.join(outside, "service.pid")
        os.mkfifo(release)
        profile = scratch.sample_profile(
            setup={"command": python_step(GROUP_SERVICE, recorded, release)},
            suite={"command": 'kill -0 "$(cat {})"'.format(shlex.quote(recorded)), "junit": None},
        )
        self.addCleanup(killed_if_recorded, recorded)

        result = suite_in(self, project_with(self, {}, profile), scratch.make_home(self))

        self.assertEqual(result["result"], "passed", result)

    def test_no_suite_writes_a_skipped_result_and_runs_nothing(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter), "junit": None})
        work = project_with(self, {}, profile)
        results = results_folder(self)
        arguments = ["suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results, "--no-suite"]
        with mock.patch.dict(os.environ, {"HOME": scratch.make_home(self)}):
            code, _, stderr = suite.run(arguments)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(
            json.loads(read(results, "suite.json")),
            {
                "result": "skipped",
                "reason": "the caller runs the project's suite (--no-suite); lighthouse drove the product only",
                "failures": [],
                "pre_existing": [],
                "flaky": [],
                "core": None,
                "feature": None,
            },
        )
        self.assertEqual((runs_of(counter, "core"), runs_of(counter, "feature")), (0, 0))
        self.assertTrue(os.path.isfile(os.path.join(results, "commits.json")))

    def test_no_suite_prepares_the_feature_worktree(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(
            setup={"command": "touch prepared.flag"},
            build={"command": "test -f prepared.flag && touch built.flag"},
            suite={"command": counting_suite(counter), "junit": None},
        )
        results = results_folder(self)
        code, stdout, stderr = lighthouse(self, "suite", project_with(self, {}, profile), results, "--no-suite")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["result"], "skipped")
        self.assertTrue(os.path.isfile(os.path.join(results, "feature", "built.flag")))
        self.assertFalse(os.path.exists(os.path.join(results, "core", "prepared.flag")))
        self.assertEqual((runs_of(counter, "core"), runs_of(counter, "feature")), (0, 0))

    def test_no_suite_records_a_failed_prepare_as_feature_not_built(self):
        profile = scratch.sample_profile(setup={"command": "exit 3"}, suite={"command": "true", "junit": None})
        results = results_folder(self)
        code, stdout, stderr = lighthouse(self, "suite", project_with(self, {}, profile), results, "--no-suite")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(
            json.loads(read(results, "suite.json")),
            {
                "result": "blocked",
                "reason": "FEATURE did not build: setup exited 3",
                "failures": [],
                "pre_existing": [],
                "flaky": [],
                "core": None,
                "feature": None,
            },
        )
        self.assertEqual(json.loads(stdout), json.loads(read(results, "suite.json")))

    def test_counts_a_new_failure(self):
        work = junit_project(
            self,
            {
                "core": {"test_a": "passed", "test_b": "passed"},
                "feature": {"test_a": "passed", "test_b": "failed"},
            },
        )
        result = suite_of(self, work)
        self.assertEqual(result["result"], "failures")
        self.assertEqual(result["failures"], ["tests.T.test_b"])
        self.assertEqual(result["pre_existing"], [])
        self.assertEqual(result["flaky"], [])

    def test_pre_existing_failures_are_not_new(self):
        work = junit_project(
            self,
            {
                "core": {"test_a": "passed", "test_c": "failed"},
                "feature": {"test_a": "passed", "test_c": "failed"},
            },
        )
        result = suite_of(self, work)
        self.assertEqual(result["pre_existing"], ["tests.T.test_c"])
        self.assertNotIn("tests.T.test_c", result["failures"])
        self.assertEqual(result["result"], "passed")

    def test_compares_by_exit_status_without_a_report(self):
        profile = scratch.sample_profile(
            suite={"command": 'test "$LIGHTHOUSE_BUILD" = core', "junit": None}
        )
        work = project_with(self, {}, profile)
        result = suite_of(self, work)
        self.assertEqual(result["result"], "failures")
        self.assertEqual(result["failures"], ["suite"])
        self.assertEqual(result["core"]["exit"], 0)
        self.assertEqual(result["feature"]["exit"], 1)

    def test_an_exit_only_suite_failing_on_both_builds_is_unproven(self):
        profile = scratch.sample_profile(suite={"command": "false", "junit": None})
        result = suite_of(self, project_with(self, {}, profile))
        self.assertEqual(result["result"], "unproven")
        self.assertEqual(result["reason"], suite.UNPROVEN_EXIT_ONLY)
        self.assertEqual((result["failures"], result["pre_existing"], result["flaky"]), ([], [], []))
        self.assertEqual((result["core"]["exit"], result["feature"]["exit"]), (1, 1))

    def test_an_exit_only_suite_failing_on_feature_alone_is_a_failure(self):
        profile = scratch.sample_profile(suite={"command": FEATURE_FAILS, "junit": None})
        result = suite_of(self, project_with(self, {}, profile))
        self.assertEqual(result["result"], "failures")
        self.assertEqual((result["failures"], result["pre_existing"], result["flaky"]), (["suite"], [], []))

    def test_two_reports_give_per_test_failures_and_rerun_only_the_failing_tests(self):
        outside = scratch.temporary_folder(self, "lh-counter-")
        counter, chosen = os.path.join(outside, "runs"), os.path.join(outside, "chosen")
        rerun = "echo {{tests}} > {}; cp reports/rerun-unit.xml unit.xml; cp reports/rerun-api.xml api.xml".format(chosen)
        work = two_report_project(
            self,
            counter,
            {
                "core-unit": {"test_a": "passed", "test_b": "passed"},
                "core-api": {"test_c": "passed", "test_d": "passed"},
                "feature-unit": {"test_a": "failed", "test_b": "passed"},
                "feature-api": {"test_c": "passed", "test_d": "failed"},
                "rerun-unit": {"test_a": "failed"},
                "rerun-api": {"test_d": "failed"},
            },
            rerun,
        )
        result = suite_of(self, work)
        self.assertEqual(result["result"], "failures")
        self.assertEqual(result["failures"], ["tests.T.test_a", "tests.T.test_d"])
        self.assertEqual(result["feature"]["tests"]["passed"], ["tests.T.test_b", "tests.T.test_c"])
        self.assertEqual(read(outside, "chosen"), "tests.T.test_a tests.T.test_d\n")
        self.assertEqual(runs_of(counter, "feature"), 1)

    def test_a_report_folder_the_checkout_lacks_is_made_before_the_suite_runs(self):
        reports = {"reports/{}.xml".format(build): junit({"test_a": "passed"}) for build in ("core", "feature")}
        command = "cp reports/$LIGHTHOUSE_BUILD.xml .reports-out/unit.xml"
        profile = scratch.sample_profile(suite={"command": command, "junit": ".reports-out/unit.xml"})

        result = suite_of(self, project_with(self, reports, profile))

        self.assertEqual(result["result"], "passed", result)
        self.assertEqual(result["feature"]["tests"]["passed"], ["tests.T.test_a"])

    def test_a_missing_report_of_two_is_named_as_the_problem(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        work = two_report_project(
            self,
            counter,
            {
                "core-unit": {"test_a": "passed"},
                "feature-unit": {"test_a": "passed"},
            },
            None,
        )
        result = suite_of(self, work)
        self.assertEqual(result["result"], "blocked")
        self.assertIn("api.xml", result["reason"])
        self.assertNotIn("unit.xml", result["reason"])

    def test_the_profile_schema_accepts_a_list_of_reports(self):
        self.assertEqual(schema_details(self, ["unit.xml", "api.xml"]), [])

    def test_the_profile_schema_refuses_a_report_list_holding_a_number(self):
        details = schema_details(self, ["unit.xml", 3])
        self.assertEqual(len(details), 1)
        self.assertIn("suite.junit[1]", details[0])

    def test_blocked_when_the_suite_cannot_start(self):
        command = 'if [ "$LIGHTHOUSE_BUILD" = feature ]; then lighthouse-no-such-program; fi'
        profile = scratch.sample_profile(suite={"command": command, "junit": None})
        work = project_with(self, {}, profile)
        result = suite_of(self, work)
        self.assertEqual(result["result"], "blocked")
        self.assertEqual(result["failures"], [])

    def test_leaves_the_checkout_alone(self):
        work = junit_project(
            self,
            {
                "core": {"test_a": "passed"},
                "feature": {"test_a": "failed"},
            },
        )
        with open(os.path.join(work, "README.md"), "a", encoding="utf-8") as handle:
            handle.write("an uncommitted edit\n")

        def snapshot():
            return (
                scratch.run_git(work, "symbolic-ref", "HEAD").strip(),
                head_of(work),
                scratch.run_git(work, "status", "--porcelain"),
            )

        before = snapshot()
        results = results_folder(self)
        for subcommand in ("worktrees", "suite", "release"):
            code, _, stderr = lighthouse(self, subcommand, work, results)
            self.assertEqual(code, 0, stderr)
        self.assertEqual(snapshot(), before)
        self.assertEqual(before[0], "refs/heads/main")
        self.assertIn(" M README.md", before[2])

    def test_worktrees_use_the_remote_tips(self):
        work, _ = scratch.make_repo(self)
        scratch.run_git(work, "checkout", "-q", "-b", "feat/x")
        local_tip = scratch.commit_files(work, {"a.txt": "a\n"}, "add a")
        remote_tip = scratch.commit_files(work, {"b.txt": "b\n"}, "add b")
        scratch.run_git(work, "push", "-q", "origin", "feat/x")
        scratch.run_git(work, "checkout", "-q", "main")
        scratch.run_git(work, "branch", "-f", "feat/x", local_tip)
        results = results_folder(self)
        code, stdout, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        feature = os.path.join(os.path.realpath(results), "feature")
        self.assertEqual(head_of(feature), remote_tip)
        self.assertTrue(is_detached(feature))
        self.assertEqual(json.loads(stdout)["feature"], {"path": feature, "commit": remote_tip})

    def test_release_removes_both_worktrees(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        paths = [os.path.join(os.path.realpath(results), build) for build in ("core", "feature")]
        code, stdout, stderr = lighthouse(self, "release", work, results)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["removed"], paths)
        self.assertEqual(json.loads(stdout)["stopped"], [])
        for path in paths:
            self.assertFalse(os.path.exists(path))
            self.assertNotIn(path, listed_worktrees(work))

    def test_worktrees_move_to_a_new_tip(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        scratch.run_git(work, "checkout", "-q", "feat/x")
        new_tip = scratch.commit_files(work, {"later.txt": "later\n"}, "add a later change")
        scratch.run_git(work, "push", "-q", "origin", "feat/x")
        scratch.run_git(work, "checkout", "-q", "main")
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        feature = os.path.join(os.path.realpath(results), "feature")
        self.assertEqual(head_of(feature), new_tip)
        self.assertTrue(is_detached(feature))

    def test_runs_setup_and_build_before_the_suite(self):
        profile = scratch.sample_profile(
            setup={"command": "touch setup.done"},
            build={"command": "touch build.done"},
            suite={"command": "test -f setup.done && test -f build.done", "junit": None},
        )
        work = project_with(self, {}, profile)
        result = suite_of(self, work)
        self.assertEqual(result["result"], "passed")
        self.assertEqual(result["feature"]["exit"], 0)

    def test_blocked_when_feature_does_not_build(self):
        profile = scratch.sample_profile(build={"command": 'test "$LIGHTHOUSE_BUILD" = core'})
        work = project_with(self, {}, profile)
        result = suite_of(self, work)
        self.assertEqual(result["result"], "blocked")
        self.assertIn("build", result["reason"])

    def test_a_failure_that_passes_on_rerun_is_flaky(self):
        work = junit_project(
            self,
            {
                "core": {"test_d": "passed"},
                "feature": {"test_d": "failed"},
                "feature-rerun": {"test_d": "passed"},
            },
        )
        result = suite_of(self, work)
        self.assertEqual(result["flaky"], ["tests.T.test_d"])
        self.assertNotIn("tests.T.test_d", result["failures"])
        self.assertEqual(result["result"], "passed")

    def test_a_failing_exit_with_no_failed_test_is_a_failure(self):
        profile = scratch.sample_profile(
            suite={
                "command": "cp reports/clean.xml report.xml && test \"$LIGHTHOUSE_BUILD\" = core",
                "junit": "report.xml",
            }
        )
        work = project_with(self, {"reports/clean.xml": junit({"test_a": "passed"})}, profile)
        result = suite_of(self, work)
        self.assertEqual(result["result"], "failures")
        self.assertEqual(result["failures"], ["suite"])

    def test_refuses_a_results_folder_inside_the_repository(self):
        work = project_with(self, {}, scratch.sample_profile())
        for results in (os.path.join(work, "lh-results"), os.path.join(work, "docs", "lh-results")):
            for subcommand in ("worktrees", "suite"):
                code, _, stderr = lighthouse(self, subcommand, work, results)
                self.assertEqual(code, 2)
                self.assertIn("inside the repository", stderr)
            self.assertFalse(os.path.exists(results))
        self.assertEqual(listed_worktrees(work), [os.path.realpath(work)])

    def test_refuses_a_worktree_it_did_not_create(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        user_worktree = os.path.join(results, "feature")
        scratch.run_git(work, "worktree", "add", "-q", user_worktree, "feat/x")
        with open(os.path.join(user_worktree, "feature.txt"), "w", encoding="utf-8") as handle:
            handle.write("unsaved work\n")
        for subcommand in ("worktrees", "suite"):
            code, _, stderr = lighthouse(self, subcommand, work, results)
            self.assertEqual(code, 2)
            self.assertIn("did not create", stderr)
        code, stdout, stderr = lighthouse(self, "release", work, results)
        self.assertEqual(code, 0, stderr)
        self.assertNotIn(os.path.realpath(user_worktree), json.loads(stdout)["removed"])
        self.assertEqual(read(user_worktree, "feature.txt"), "unsaved work\n")
        self.assertFalse(is_detached(user_worktree))

    def test_recovers_after_the_results_folder_is_deleted(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        shutil.rmtree(results)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        self.assertTrue(is_detached(os.path.join(os.path.realpath(results), "feature")))

    def test_suite_logs_hide_credential_values(self):
        planted = "s3cret-value"
        profile = scratch.sample_profile(
            suite={"command": 'echo "signing in with $APP_PASSWORD"; ' + FEATURE_FAILS, "junit": None},
            credentials={"file": None, "names": {"APP_PASSWORD": {"production": False}}},
        )
        work = project_with(self, {}, profile)
        results = results_folder(self)
        env = {**scratch.environment(scratch.make_home(self)), "APP_PASSWORD": planted}
        code, _, stderr = scratch.run_lighthouse(
            ["suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results], env
        )
        self.assertEqual(code, 0, stderr)
        for build in ("core", "feature"):
            log = read(results, "suite-{}.log".format(build))
            self.assertIn("signing in with", log)
            self.assertNotIn(planted, log)

    def test_suite_logs_hide_filled_credentials_the_profile_does_not_name(self):
        planted = "t0ken-value"
        profile = scratch.sample_profile(
            suite={"command": 'echo "calling with $API_TOKEN"; ' + FEATURE_FAILS, "junit": None},
            credentials={"file": ".env.test", "names": {"APP_PASSWORD": {"production": False}}},
        )
        work = project_with(self, {}, profile)
        with open(os.path.join(work, ".env.test"), "w", encoding="utf-8") as entries:
            entries.write("API_TOKEN={}\n".format(planted))
        results = results_folder(self)
        env = {**scratch.environment(scratch.make_home(self)), "API_TOKEN": planted}
        code, _, stderr = scratch.run_lighthouse(
            ["suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results], env
        )
        self.assertEqual(code, 0, stderr)
        for build in ("core", "feature"):
            log = read(results, "suite-{}.log".format(build))
            self.assertIn("calling with", log)
            self.assertNotIn(planted, log)

    def test_suite_logs_hide_values_filled_from_the_checkout_profiles_file(self):
        planted = "ch3ckout-value"
        checkout_profile = scratch.sample_profile(
            suite={"command": 'echo "signing in with $APP_PASSWORD"; ' + FEATURE_FAILS, "junit": None},
            credentials={"file": ".env.test", "names": {"APP_PASSWORD": {"production": False}}},
        )
        feature_profile = {**checkout_profile, "credentials": {"file": None, "names": {}}}
        work, _ = scratch.make_repo(self)
        scratch.commit_files(
            work,
            {".gitignore": ".env.test\n", ".lighthouse/profile.json": json.dumps(checkout_profile, indent=2) + "\n"},
            "add the project",
        )
        scratch.run_git(work, "push", "-q", "origin", "main")
        scratch.run_git(work, "checkout", "-q", "-b", "feat/x")
        scratch.commit_files(work, {".lighthouse/profile.json": json.dumps(feature_profile, indent=2) + "\n"}, "drop the file")
        scratch.run_git(work, "push", "-q", "-u", "origin", "feat/x")
        scratch.run_git(work, "checkout", "-q", "main")
        entries_path = os.path.join(work, ".env.test")
        with open(entries_path, "w", encoding="utf-8") as entries:
            entries.write("APP_PASSWORD={}\n".format(planted))
        os.chmod(entries_path, 0o600)
        home = scratch.make_home(self)
        results = os.path.join(home, "results")
        suite = [sys.executable, scratch.LIGHTHOUSE, "suite", "--repo", work, "--core", "main", "--feature", "feat/x", "--results", results]
        code, _, stderr = scratch.run_lighthouse(["with-credentials", "--repo", work, "--", *suite], scratch.environment(home))
        self.assertEqual(code, 0, stderr)
        for build in ("core", "feature"):
            log = read(results, "suite-{}.log".format(build))
            self.assertIn("signing in with", log)
            self.assertNotIn(planted, log)

    def test_a_step_that_leaves_a_process_running_still_finishes(self):
        profile = scratch.sample_profile(
            setup={"command": "sleep 20 & echo $! > background.pid; echo service started"},
            suite={"command": FEATURE_FAILS, "junit": None},
        )
        work = project_with(self, {}, profile)
        started = time.monotonic()
        result = suite_of(self, work)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(result["result"], "failures")
        results = os.path.dirname(result["feature"]["log"])
        self.assertIn("service started", read(results, "suite-feature.log"))
        for build in ("core", "feature"):
            background = int(read(os.path.join(results, build), "background.pid"))
            self.assertTrue(has_ended(background), "the {} step's background process is still running".format(build))

    def test_a_server_core_leaves_running_never_answers_features_suite(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()
        profile = scratch.sample_profile(
            suite={
                "command": "python3 serve.py {0} & python3 fetch.py {0}; fetched=$?; {1}; exit $fetched".format(port, CLEAN_REPORT),
                "junit": "report.xml",
            }
        )
        work = project_with(self, {"serve.py": SERVE, "fetch.py": FETCH, "reports/clean.xml": junit({"test_a": "passed"})}, profile)
        result = suite_of(self, work)
        self.assertNotEqual(result["core"]["exit"], 0)
        self.assertEqual(result["feature"]["exit"], 0)
        self.assertEqual(result["pre_existing"], [])

    def test_worktrees_record_their_commits(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(read(results, "commits.json")), tips_of(work))
        self.assertTrue(read(results, "commits.json").endswith("}\n"))

    def test_suite_records_its_commits(self):
        profile = scratch.sample_profile(suite={"command": "true", "junit": None})
        work = project_with(self, {}, profile)
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "suite", work, results)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(read(results, "commits.json")), tips_of(work))

    def test_suite_records_each_phase_minutes(self):
        profile = scratch.sample_profile(
            setup={"command": "true"},
            build={"command": "true"},
            suite={"command": CLEAN_REPORT, "junit": "report.xml"},
        )
        work = project_with(self, {"reports/clean.xml": junit({"test_a": "passed"})}, profile)
        result = suite_of(self, work)
        for build in ("core", "feature"):
            for phase in ("prepare_minutes", "suite_minutes"):
                minutes = result[build][phase]
                self.assertTrue(isinstance(minutes, (int, float)) and not isinstance(minutes, bool), (build, phase))
        self.assertIsNone(result["feature"]["rerun_minutes"])


    def test_same_core_commit_reuses_core_suite(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        first = suite_in(self, work, home)
        second = suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 1)
        self.assertIs(second["core"]["reused"], True)
        self.assertEqual(second["core"]["exit"], first["core"]["exit"])

    def test_an_uncreatable_state_folder_runs_both_suites_without_storing_core(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        open(os.path.join(home, ".lighthouse"), "w").close()
        first = suite_in(self, work, home)
        suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 2)
        self.assertIs(first["core"]["reused"], False)

    def test_changed_suite_command_runs_core_again(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        suite_in(self, work, home)
        changed = {**profile, "suite": {**profile["suite"], "command": counting_suite(counter, "echo changed; " + FEATURE_FAILS)}}
        change_feature_profile(work, changed)
        suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 2)

    def test_moved_core_commit_runs_core_again(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        suite_in(self, work, home)
        scratch.commit_files(work, {"core.txt": "a new core commit\n"}, "move core")
        scratch.run_git(work, "push", "-q", "origin", "main")
        suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 2)

    def test_a_passing_feature_suite_with_no_report_runs_no_core_suite(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter), "junit": None})
        result = suite_of(self, project_with(self, {}, profile))
        self.assertEqual((result["result"], result["core"]), ("passed", None))
        self.assertEqual((runs_of(counter, "core"), runs_of(counter, "feature")), (0, 1))

    def test_feature_suite_always_runs(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        suite_in(self, work, home)
        suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "feature"), 2)

    def test_core_that_did_not_build_is_not_reused(self):
        scratch_folder = scratch.temporary_folder(self, "lh-counter-")
        counter = os.path.join(scratch_folder, "runs")
        ready = os.path.join(scratch_folder, "ready")
        profile = scratch.sample_profile(
            setup={"command": 'test "$LIGHTHOUSE_BUILD" = feature || test -f {}'.format(ready)},
            suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None},
        )
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        first = suite_in(self, work, home)
        self.assertIsNone(first["core"])
        self.assertEqual(runs_of(counter, "core"), 0)
        open(ready, "w", encoding="utf-8").close()
        second = suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 1)
        self.assertIs(second["core"]["reused"], False)

    def test_a_core_failure_seen_once_is_not_stored_as_failing(self):
        work = junit_project(
            self,
            {
                "core": {"steady": "passed", "flaky_one": "failed"},
                "core-rerun": {"steady": "passed", "flaky_one": "passed"},
                "feature": {"steady": "passed", "flaky_one": "failed"},
            },
        )
        home = scratch.make_home(self)
        suite_in(self, work, home)
        stored = stored_core_results(home)
        self.assertEqual(len(stored), 1)
        self.assertIs(stored[0]["tests"]["tests.T.flaky_one"], False)
        second = suite_in(self, work, home)
        self.assertIs(second["core"]["reused"], True)
        self.assertEqual(second["failures"], ["tests.T.flaky_one"])
        self.assertEqual(second["pre_existing"], [])

    def test_changed_junit_path_runs_core_again(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        reports = "cp reports/clean.xml report.xml && cp reports/clean.xml other.xml"
        profile = scratch.sample_profile(
            suite={"command": counting_suite(counter, reports), "junit": "report.xml"}
        )
        work = project_with(self, {"reports/clean.xml": junit({"test_a": "passed"})}, profile)
        home = scratch.make_home(self)
        suite_in(self, work, home)
        change_feature_profile(work, {**profile, "suite": {**profile["suite"], "junit": "other.xml"}})
        suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 2)


    def test_rerun_runs_only_failed_tests(self):
        outside = scratch.temporary_folder(self, "lh-counter-")
        counter, chosen = os.path.join(outside, "runs"), os.path.join(outside, "chosen")
        work = rerun_project(
            self,
            counter,
            {
                "core": {"test_a": "passed", "test_b": "passed", "test_c": "passed"},
                "feature": {"test_a": "passed", "test_b": "failed", "test_c": "passed"},
                "rerun": {"test_b": "failed"},
            },
            "echo {{tests}} > {}; cp reports/rerun.xml report.xml".format(chosen),
        )
        suite_of(self, work)
        self.assertEqual(read(outside, "chosen"), "tests.T.test_b\n")
        self.assertEqual(runs_of(counter, "feature"), 1)

    def test_rerun_falls_back_when_a_failed_test_is_missing(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        work = rerun_project(
            self,
            counter,
            {
                "core": {"test_a": "passed", "test_b": "passed"},
                "feature": {"test_a": "failed", "test_b": "failed"},
                "feature-rerun": {"test_a": "failed", "test_b": "passed"},
                "partial": {"test_a": "passed"},
            },
            "cp reports/partial.xml report.xml",
            suite_script="sh suite.sh",
        )
        result = suite_of(self, work)
        self.assertEqual(runs_of(counter, "feature"), 2)
        self.assertEqual(result["failures"], ["tests.T.test_a"])
        self.assertEqual(result["flaky"], ["tests.T.test_b"])

    def test_without_rerun_template_whole_suite_reruns(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        work = rerun_project(
            self,
            counter,
            {"core": {"test_a": "passed"}, "feature": {"test_a": "failed"}},
            None,
        )
        suite_of(self, work)
        self.assertEqual(runs_of(counter, "feature"), 2)

    def test_rerun_quotes_a_test_name_holding_shell_characters(self):
        outside = scratch.temporary_folder(self, "lh-counter-")
        counter, chosen = os.path.join(outside, "runs"), os.path.join(outside, "chosen")
        work = rerun_project(
            self,
            counter,
            {"core": {"it's;touch pwned": "passed"}, "feature": {"it's;touch pwned": "failed"}},
            "echo {{names}} > {}; cp reports/feature.xml report.xml".format(chosen),
        )
        result = suite_of(self, work)
        self.assertEqual(read(outside, "chosen"), "it's;touch pwned\n")
        feature = os.path.dirname(result["feature"]["log"])
        for folder in (work, os.path.join(feature, "feature"), os.path.join(feature, "core"), outside):
            self.assertFalse(os.path.exists(os.path.join(folder, "pwned")), folder)

    def test_rerun_with_a_quoted_placeholder_reruns_the_whole_suite(self):
        outside = scratch.temporary_folder(self, "lh-counter-")
        counter, chosen = os.path.join(outside, "runs"), os.path.join(outside, "chosen")
        work = rerun_project(
            self,
            counter,
            {"core": {"a;touch pwned": "passed"}, "feature": {"a;touch pwned": "failed"}},
            "echo '{{names}}' > {}; cp reports/feature.xml report.xml".format(chosen),
        )
        result = suite_of(self, work)
        self.assertEqual(runs_of(counter, "feature"), 2)
        feature = os.path.dirname(result["feature"]["log"])
        for folder in (work, os.path.join(feature, "feature"), os.path.join(feature, "core"), outside):
            self.assertFalse(os.path.exists(os.path.join(folder, "pwned")), folder)

    def test_rerun_that_writes_no_report_falls_back_to_the_whole_suite(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        work = rerun_project(
            self,
            counter,
            {"core": {"test_a": "passed"}, "feature": {"test_a": "failed"}},
            "true",
        )
        result = suite_of(self, work)
        self.assertEqual(runs_of(counter, "feature"), 2)
        self.assertNotEqual(result["result"], "blocked")

    def test_rerun_fills_the_name_regex(self):
        outside = scratch.temporary_folder(self, "lh-counter-")
        counter, chosen = os.path.join(outside, "runs"), os.path.join(outside, "chosen")
        work = rerun_project(
            self,
            counter,
            {
                "core": {"TestA": "passed", "TestB": "passed", "TestC": "passed"},
                "feature": {"TestA": "failed", "TestB": "failed", "TestC": "passed"},
            },
            "echo {{names_regex}} > {}; cp reports/feature.xml report.xml".format(chosen),
        )
        suite_of(self, work)
        self.assertEqual(read(outside, "chosen"), "^(TestA|TestB)$\n")


    def test_isolated_profile_runs_both_builds_together(self):
        outside = scratch.temporary_folder(self, "lh-times-")
        suite = {"command": timed_suite(outside), "junit": None, "isolated": True}
        work = project_with(self, {}, scratch.sample_profile(suite=suite))
        suite_of(self, work)
        core_start, core_end = interval_of(outside, "core")
        feature_start, feature_end = interval_of(outside, "feature")
        self.assertLess(core_start, feature_end)
        self.assertLess(feature_start, core_end)

    def test_unisolated_profile_runs_builds_one_after_another(self):
        outside = scratch.temporary_folder(self, "lh-times-")
        suite = {"command": timed_suite(outside) + "; " + CLEAN_REPORT, "junit": "report.xml"}
        work = project_with(self, {"reports/clean.xml": junit({"test_a": "passed"})}, scratch.sample_profile(suite=suite))
        suite_of(self, work)
        _, core_end = interval_of(outside, "core")
        feature_start, _ = interval_of(outside, "feature")
        self.assertLess(core_end, feature_start)

    def test_suite_records_each_builds_first_run_test_ids(self):
        work = junit_project(
            self,
            {
                "core": {"test_a": "passed", "test_b": "failed"},
                "feature": {"test_a": "failed", "test_b": "passed"},
                "feature-rerun": {"test_a": "passed", "test_b": "passed"},
            },
        )
        result = suite_of(self, work)
        self.assertEqual(result["feature"]["tests"], {"passed": ["tests.T.test_b"], "failed": ["tests.T.test_a"]})
        self.assertEqual(result["core"]["tests"], {"passed": ["tests.T.test_a"], "failed": ["tests.T.test_b"]})

    def test_suite_without_a_report_records_no_test_ids(self):
        profile = scratch.sample_profile(suite={"command": FEATURE_FAILS, "junit": None})
        work = project_with(self, {}, profile)
        result = suite_of(self, work)
        self.assertIsNone(result["core"]["tests"])
        self.assertIsNone(result["feature"]["tests"])

    def test_reused_core_keeps_its_first_run_test_ids(self):
        work = junit_project(
            self,
            {
                "core": {"steady": "passed", "flaky_one": "failed"},
                "core-rerun": {"steady": "passed", "flaky_one": "passed"},
                "feature": {"steady": "passed", "flaky_one": "passed"},
            },
        )
        home = scratch.make_home(self)
        suite_in(self, work, home)
        second = suite_in(self, work, home)
        self.assertIs(second["core"]["reused"], True)
        self.assertEqual(second["core"]["tests"], {"passed": ["tests.T.steady"], "failed": ["tests.T.flaky_one"]})

    def test_a_slow_step_runs_to_its_end_and_is_judged_by_its_exit(self):
        work = scratch.temporary_folder(self, "lh-work-")
        log_path = os.path.join(work, "step.log")
        retired = scratch.sample_profile(suite={"command": "true", "junit": None, "timeout_minutes": 0.01})
        build = suite.run_step("build", "sleep 2; exit 3", work, "feature", log_path, retired, ())
        reach = suite.run_step("reach", "sleep 2; echo reached", work, "feature", log_path, retired, ())
        self.assertEqual(build, suite.StepRun(3, None))
        self.assertEqual(reach, suite.StepRun(0, None))
        self.assertIn("reached", read(work, "step.log"))
        self.assertNotIn("timed out", read(work, "step.log"))

    def test_the_retired_time_limit_does_not_change_the_core_store_key(self):
        counter = os.path.join(scratch.temporary_folder(self, "lh-counter-"), "runs")
        profile = scratch.sample_profile(suite={"command": counting_suite(counter, FEATURE_FAILS), "junit": None})
        work = project_with(self, {}, profile)
        home = scratch.make_home(self)
        suite_in(self, work, home)
        change_feature_profile(work, {**profile, "suite": {**profile["suite"], "timeout_minutes": 15}})
        second = suite_in(self, work, home)
        self.assertEqual(runs_of(counter, "core"), 1)
        self.assertIs(second["core"]["reused"], True)


class ReleaseTest(unittest.TestCase):
    def test_release_stops_each_builds_started_process_before_removing_the_worktrees(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        started = {build: started_server(self, os.path.realpath(results), build) for build in ("core", "feature")}

        code, stdout, stderr = lighthouse(self, "release", work, results)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["stopped"], ["core-start.pid", "feature-start.pid"])
        for build, (shell, pid, exit_file) in started.items():
            with self.subTest(build=build):
                condition_within(lambda: not process_tree.runs_as_ours(pid), 30, "the end of the started process")
                condition_within(lambda: os.path.exists(exit_file), 30, build + "-start.exit")
                self.assertIsNotNone(shell.wait(timeout=30))

    def test_release_skips_a_started_process_that_has_already_exited(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        ended = subprocess.Popen(["true"], stdin=subprocess.DEVNULL)
        ended.wait(timeout=30)
        with open(os.path.join(results, "core-start.pid"), "w", encoding="utf-8") as handle:
            handle.write("{}\n".format(ended.pid))
        shell, pid, exit_file = started_server(self, os.path.realpath(results), "feature")
        with open(exit_file, "w", encoding="utf-8") as handle:
            handle.write("0\n")

        code, stdout, stderr = lighthouse(self, "release", work, results)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["stopped"], [])
        self.assertTrue(process_tree.runs_as_ours(pid))

    def test_release_refuses_a_pid_file_that_holds_no_process_id(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        with open(os.path.join(results, "feature-start.pid"), "w", encoding="utf-8") as handle:
            handle.write("not a pid\n")

        code, stdout, stderr = lighthouse(self, "release", work, results)

        self.assertEqual(code, 2, stderr)
        self.assertIn("feature-start.pid", json.loads(stdout)["error"])
        self.assertTrue(os.path.isdir(os.path.join(results, "feature")))


    def test_release_leaves_a_process_that_started_after_its_pid_file_was_written(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        unrelated = subprocess.Popen(
            ["/bin/sh", "-c", "sleep 600 & wait"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(ended_session, unrelated)
        pid_file = os.path.join(results, "feature-start.pid")
        with open(pid_file, "w", encoding="utf-8") as handle:
            handle.write("{}\n".format(unrelated.pid))
        written_before_it_started = time.time() - 60
        os.utime(pid_file, (written_before_it_started, written_before_it_started))

        code, stdout, stderr = lighthouse(self, "release", work, results)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["stopped"], [])
        self.assertIsNone(unrelated.poll())
        self.assertTrue(process_tree.runs_as_ours(unrelated.pid))

    def test_release_leaves_an_ancestor_named_by_a_pid_file(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        marker = os.path.join(scratch.make_home(self), "survived")
        printed = os.path.join(scratch.make_home(self), "release.json")
        script = "echo $$ > {pid}; {python} {lighthouse} release --repo {work} --results {results} > {printed}; echo yes > {marker}".format(
            pid=shlex.quote(os.path.join(results, "feature-start.pid")),
            python=shlex.quote(sys.executable),
            lighthouse=shlex.quote(scratch.LIGHTHOUSE),
            work=shlex.quote(work),
            results=shlex.quote(results),
            printed=shlex.quote(printed),
            marker=shlex.quote(marker),
        )

        caller = subprocess.run(
            ["/bin/sh", "-c", script],
            env=scratch.environment(scratch.make_home(self)),
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )

        self.assertEqual(caller.returncode, 0)
        self.assertTrue(os.path.exists(marker))
        self.assertEqual(json.loads(read(os.path.dirname(printed), "release.json"))["stopped"], [])

    def test_release_stops_a_live_process_despite_an_exit_file_older_than_its_pid_file(self):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        stale_exit = os.path.join(os.path.realpath(results), "feature-start.exit")
        with open(stale_exit, "w", encoding="utf-8") as handle:
            handle.write("0\n")
        an_earlier_run = time.time() - 60
        os.utime(stale_exit, (an_earlier_run, an_earlier_run))
        shell, pid, exit_file = started_server(self, os.path.realpath(results), "feature")

        code, stdout, stderr = lighthouse(self, "release", work, results)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["stopped"], ["feature-start.pid"])
        condition_within(lambda: not process_tree.runs_as_ours(pid), 30, "the end of the started process")
        self.assertIsNotNone(shell.wait(timeout=30))

    def test_release_never_silently_leaves_a_started_process_when_ps_fails(self):
        self.assert_release_stops_or_names_the_started_process(FAILING_PS)

    def test_release_never_silently_leaves_a_started_process_when_ps_lists_no_start_time(self):
        self.assert_release_stops_or_names_the_started_process(PS_WITHOUT_LSTART)

    def assert_release_stops_or_names_the_started_process(self, ps_script):
        work = project_with(self, {}, scratch.sample_profile())
        results = results_folder(self)
        code, _, stderr = lighthouse(self, "worktrees", work, results)
        self.assertEqual(code, 0, stderr)
        shell, pid, exit_file = started_server(self, os.path.realpath(results), "feature")
        stubs = stub_folder(self, {"ps": ps_script})

        code, stdout, stderr = scratch.run_lighthouse(
            ["release", "--repo", work, "--results", results], scratch.environment(scratch.make_home(self), stubs)
        )

        if process_tree.reads_proc():
            self.assertEqual(code, 0, stderr)
            self.assertEqual(json.loads(stdout)["stopped"], ["feature-start.pid"])
            condition_within(lambda: not process_tree.runs_as_ours(pid), 30, "the end of the started process")
        else:
            self.assertEqual(code, 2, stdout + stderr)
            self.assertIn("feature-start.pid", json.loads(stdout)["error"])
            self.assertIn(str(pid), json.loads(stdout)["error"])
            self.assertTrue(os.path.isdir(os.path.join(results, "feature")))
            self.assertTrue(process_tree.runs_as_ours(pid))


if __name__ == "__main__":
    unittest.main()
