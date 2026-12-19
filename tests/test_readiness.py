import json
import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from typing import NamedTuple
from unittest import mock

from lighthouse_tool import readiness as readiness_module
from tests import scratch

PLANTED = "planted-user-value"
BOUNDED_SUITE_COMMAND = "go test ./..."


def bounded_profile(**overrides):
    base = scratch.sample_profile()
    return scratch.sample_profile(suite={**base["suite"], "command": BOUNDED_SUITE_COMMAND}, **overrides)


def unconfirmed(recheck):
    return {"value": None, "confirmed": False, "recheck": recheck}


def setting(test, profile=None):
    work, _ = scratch.make_repo(test)
    if profile is not None:
        scratch.write_profile(work, profile)
    home = scratch.make_home(test)
    return work, home, scratch.environment(home)


def state_folder(home, work):
    return os.path.join(home, ".lighthouse", os.path.basename(work))


SIGNED_IN_USER = "rightful-user-value"
WRONG_USER = "wrong-user-value"

SERVE = """import http.server
import os
import sys
import urllib.parse

port, marker = int(sys.argv[1]), sys.argv[2]


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        users = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("user")
        allowed = users is None or users == [{user!r}]
        self.send_response(200 if allowed else 403)
        self.end_headers()

    def log_message(self, *arguments):
        pass


server = http.server.HTTPServer(("127.0.0.1", port), Answer)
with open(marker, "w", encoding="utf-8") as started:
    started.write(str(os.getpid()))
server.serve_forever()
""".format(user=SIGNED_IN_USER)

SIGN_IN = """import os
import sys
import urllib.error
import urllib.parse
import urllib.request

user = os.environ.get("APP_USER", "")
url = "http://127.0.0.1:{}/?user={}".format(sys.argv[1], urllib.parse.quote(user))
try:
    urllib.request.urlopen(url, timeout=5)
except urllib.error.URLError:
    print("could not sign in as {}".format(user))
    sys.exit(1)
print("signed in as {}".format(user))
"""


BLOCK = """import os
import select
import sys

with open(sys.argv[2], "w", encoding="utf-8") as started:
    started.write(str(os.getpid()))
select.select([], [], [])
"""

BOUND_SECONDS = 3
RETURN_LIMIT_SECONDS = 60
GONE_SECONDS = 10
POLL_SECONDS = 0.05


class Product(NamedTuple):
    port: int
    marker: str
    start: str
    sign_in: str

    @property
    def signing(self):
        return self.marker + "-sign-in"

    def profile(self, **overrides):
        surface = {
            **scratch.sample_profile()["surfaces"][0],
            "name": "web",
            "sign_in": {"method": "command", "command": "python3 {} {} {}".format(self.sign_in, self.port, self.signing)},
            "credentials": ["APP_USER"],
        }
        start = {
            "command": "python3 {} {} {}".format(self.start, self.port, self.marker),
            "ready": "http://127.0.0.1:{}/".format(self.port),
        }
        return bounded_profile(start=start, surfaces=[surface], **overrides)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def product_of(test, start="serve.py", sign_in="sign_in.py"):
    return Product(free_port(), os.path.join(scratch.make_home(test), "started"), start, sign_in)


def signing_in_setting(test, user, product=None, **overrides):
    chosen = product or product_of(test)
    work, home, _ = setting(test, chosen.profile(**overrides))
    files = {"serve.py": SERVE, "sign_in.py": SIGN_IN, "block.py": BLOCK}
    scratch.commit_files(work, files, "add the product and its sign-in")
    folder = state_folder(home, work)
    os.makedirs(folder, mode=0o700)
    path = os.path.join(folder, "credentials.env")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("APP_USER={}\n".format(user))
    os.chmod(path, 0o600)
    return work, home, chosen.marker


def open_items_at_home(work, home):
    with mock.patch.dict(os.environ, {"HOME": home}):
        return readiness_module.open_items(work, None)


def within(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(POLL_SECONDS)
    return condition()


def pid_in(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


def is_gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def ended_pid():
    process = subprocess.Popen([sys.executable, "-c", ""], stdin=subprocess.DEVNULL)
    process.wait()
    return process.pid


def stopped(pid):
    if pid is not None and not is_gone(pid):
        os.kill(pid, signal.SIGKILL)


def worktree_paths(work):
    porcelain = scratch.run_git(work, "worktree", "list", "--porcelain")
    return [os.path.realpath(line[len("worktree "):]) for line in porcelain.splitlines() if line.startswith("worktree ")]


def holder_folders(temporary):
    return [name for name in os.listdir(temporary) if name.startswith("lighthouse-readiness-")]


def assert_left_nothing(test, work, temporary, *markers):
    test.assertEqual(worktree_paths(work), [os.path.realpath(work)])
    test.assertEqual(holder_folders(temporary), [])
    for marker in markers:
        pid = pid_in(marker)
        test.assertIsNotNone(pid, "{} holds no process id".format(marker))
        test.assertTrue(within(lambda: is_gone(pid), GONE_SECONDS), "process {} is still running".format(pid))


def stopped_at_cleanup(test, *markers):
    for marker in markers:
        test.addCleanup(lambda path=marker: stopped(pid_in(path)))


def readiness_in(test, work, home, temporary=None):
    folder = temporary or scratch.temporary_folder(test, "lh-temporary-")
    found = []
    worker = threading.Thread(target=lambda: found.append(open_items_at_home(work, home)), daemon=True)
    with mock.patch.object(tempfile, "tempdir", folder):
        worker.start()
        worker.join(RETURN_LIMIT_SECONDS)
    test.assertFalse(worker.is_alive(), "readiness did not return within {} seconds".format(RETURN_LIMIT_SECONDS))
    return found[0], folder


def readiness(test, work, env):
    code, stdout, stderr = scratch.run_lighthouse(["readiness", "--repo", work], env)
    test.assertEqual(code, 0, stderr)
    return json.loads(stdout), stdout, stderr


class ReadinessTest(unittest.TestCase):
    def test_lists_a_missing_profile(self):
        work, _, env = setting(self)

        report, _, _ = readiness(self, work, env)

        self.assertFalse(report["ready"])
        self.assertEqual([entry["kind"] for entry in report["open"]], ["profile"])

    def test_a_repository_without_a_profile_lists_only_the_profile_item(self):
        work, _, env = setting(self)
        scratch.commit_files(
            work, {"package.json": json.dumps({"scripts": {"test": "node --test"}})}, "add an unbounded script"
        )

        report, _, _ = readiness(self, work, env)

        self.assertFalse(report["ready"])
        self.assertEqual(
            report["open"],
            [{"kind": "profile", "name": None, "question": "Run lighthouse:init to write the profile.", "file": None}],
        )

    def test_an_unreadable_profile_lists_only_the_profile_item(self):
        work, _, env = setting(self)
        folder = os.path.join(work, ".lighthouse")
        os.makedirs(folder)
        with open(os.path.join(folder, "profile.json"), "w", encoding="utf-8") as handle:
            handle.write('{"suite": {"command": "python3 -m unittest"')

        report, _, _ = readiness(self, work, env)

        self.assertFalse(report["ready"])
        self.assertEqual([entry["kind"] for entry in report["open"]], ["profile"])

    def test_lists_unconfirmed_facts(self):
        facts = {
            "start_port": unconfirmed("Read the port the dev server prints."),
            "admin_path": unconfirmed("Open the router and find the admin route."),
            "api_base": {"value": "/api", "confirmed": True, "recheck": "Read the router."},
        }
        work, _, env = setting(self, bounded_profile(facts=facts))

        report, _, _ = readiness(self, work, env)

        self.assertFalse(report["ready"])
        self.assertEqual([entry["kind"] for entry in report["open"]], ["fact", "fact"])
        self.assertEqual(sorted(entry["name"] for entry in report["open"]), ["admin_path", "start_port"])
        self.assertIn("What is start_port?", " ".join(entry["question"] for entry in report["open"]))

    def test_lists_missing_credentials(self):
        profile = bounded_profile(
            credentials={"file": None, "names": {"APP_USER": {"production": False}, "APP_PASSWORD": {"production": False}}}
        )
        work, home, env = setting(self, profile)
        folder = state_folder(home, work)
        os.makedirs(folder, mode=0o700)
        path = os.path.join(folder, "credentials.env")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("APP_USER={}\n".format(PLANTED))
        os.chmod(path, 0o600)

        report, stdout, stderr = readiness(self, work, env)

        self.assertEqual(len(report["open"]), 1)
        entry = report["open"][0]
        self.assertEqual((entry["kind"], entry["name"], entry["file"]), ("credential", "APP_PASSWORD", path))
        self.assertIn(path, entry["question"])
        self.assertNotIn(PLANTED, stdout)
        self.assertNotIn(PLANTED, stderr)

    def test_answer_closes_an_item(self):
        facts = {"start_port": unconfirmed("Read the port the dev server prints.")}
        work, home, env = setting(self, bounded_profile(facts=facts))
        before, _, _ = readiness(self, work, env)
        self.assertEqual([entry["name"] for entry in before["open"]], ["start_port"])

        code, stdout, stderr = scratch.run_lighthouse(["answer", "--repo", work, "--set", "start_port=8080"], env)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout), {"stored": ["start_port"]})
        answers_path = os.path.join(state_folder(home, work), "answers.json")
        with open(answers_path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"start_port": 8080})
        self.assertEqual(stat.S_IMODE(os.stat(answers_path).st_mode), 0o600)
        after, _, _ = readiness(self, work, env)
        self.assertTrue(after["ready"])
        self.assertEqual(after["open"], [])


    def test_a_sign_in_that_fails_against_the_started_product_is_open(self):
        work, home, marker = signing_in_setting(self, WRONG_USER)
        stopped_at_cleanup(self, marker)

        found, temporary = readiness_in(self, work, home)

        self.assertEqual([(entry["kind"], entry["name"]) for entry in found], [("sign-in", "web")])
        self.assertNotIn(WRONG_USER, json.dumps(found))
        assert_left_nothing(self, work, temporary, marker)

    def test_a_sign_in_that_succeeds_against_the_started_product_leaves_nothing_open(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        stopped_at_cleanup(self, marker)

        found, temporary = readiness_in(self, work, home)

        self.assertEqual(found, [])
        assert_left_nothing(self, work, temporary, marker)

    def test_a_failed_setup_is_open_and_leaves_nothing_behind(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER, setup={"command": "echo setup broke; exit 7"})

        found, temporary = readiness_in(self, work, home)

        failed = "setup exited 7 in a worktree of HEAD: setup broke"
        question = "Sign-in was not tried because {}; fix that so readiness can sign in.".format(failed)
        self.assertEqual(found, [{"kind": "sign-in", "name": "web", "question": question, "file": None}])
        self.assertFalse(os.path.exists(marker))
        assert_left_nothing(self, work, temporary)

    def test_sign_in_removes_its_worktree_and_stops_the_product(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        stopped_at_cleanup(self, marker)

        code, stdout, stderr = scratch.run_lighthouse(
            ["readiness", "--repo", work], {**scratch.environment(home), "TMPDIR": temporary}
        )

        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout), {"ready": True, "open": []})
        assert_left_nothing(self, work, temporary, marker)

    def test_a_never_ready_product_is_an_open_item_within_the_bound(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER, product_of(self, start="block.py"))
        stopped_at_cleanup(self, marker)

        with mock.patch.object(readiness_module, "READINESS_BOUND_SECONDS", BOUND_SECONDS):
            found, temporary = readiness_in(self, work, home)

        unready = "the product started from HEAD did not answer its ready check within {} seconds".format(BOUND_SECONDS)
        question = "Sign-in was not tried because {}; fix that so readiness can sign in.".format(unready)
        self.assertEqual(found, [{"kind": "sign-in", "name": "web", "question": question, "file": None}])
        assert_left_nothing(self, work, temporary, marker)

    def test_a_sign_in_that_never_ends_is_an_open_item_within_the_bound(self):
        product = product_of(self, sign_in="block.py")
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER, product)
        stopped_at_cleanup(self, marker, product.signing)

        with mock.patch.object(readiness_module, "READINESS_BOUND_SECONDS", BOUND_SECONDS):
            found, temporary = readiness_in(self, work, home)

        question = "Signing in to web did not finish within {} seconds; {}.".format(
            BOUND_SECONDS, readiness_module.SIGN_IN_FIX
        )
        self.assertEqual(found, [{"kind": "sign-in", "name": "web", "question": question, "file": None}])
        assert_left_nothing(self, work, temporary, marker, product.signing)

    def test_a_later_readiness_reclaims_what_a_killed_one_left(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        never_ready = product_of(self, start="block.py")
        never_ready_profile = scratch.write_profile(scratch.make_home(self), never_ready.profile())
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        stopped_at_cleanup(self, marker, never_ready.marker)
        killed = subprocess.Popen(
            [sys.executable, scratch.LIGHTHOUSE, "readiness", "--repo", work, "--profile", never_ready_profile],
            env={**scratch.environment(home), "TMPDIR": temporary},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(killed.wait)
        self.addCleanup(killed.kill)
        self.assertTrue(within(lambda: pid_in(never_ready.marker) is not None, RETURN_LIMIT_SECONDS))
        killed.kill()
        killed.wait()
        stopped(pid_in(never_ready.marker))
        self.assertEqual((len(worktree_paths(work)), len(holder_folders(temporary))), (2, 1))

        found, _ = readiness_in(self, work, home, temporary)

        self.assertEqual(found, [])
        assert_left_nothing(self, work, temporary, marker)

    def test_reclaim_skips_a_holder_name_that_is_a_symlink(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        stopped_at_cleanup(self, marker)
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        target = scratch.temporary_folder(self, "lh-target-")
        kept = os.path.join(target, "kept.txt")
        with open(kept, "w", encoding="utf-8") as handle:
            handle.write("must survive\n")
        planted = os.path.join(temporary, "lighthouse-readiness-{}-planted".format(ended_pid()))
        os.symlink(target, planted)

        found, _ = readiness_in(self, work, home, temporary)

        self.assertEqual(found, [])
        self.assertTrue(os.path.islink(planted))
        self.assertEqual(scratch.read_text(kept), "must survive\n")

    def test_reclaim_keeps_a_holder_whose_owner_cannot_be_signalled(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        stopped_at_cleanup(self, marker)
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        foreign = os.path.join(temporary, "lighthouse-readiness-1-foreign")
        os.mkdir(foreign, 0o700)

        found, _ = readiness_in(self, work, home, temporary)

        self.assertEqual(found, [])
        self.assertTrue(os.path.isdir(foreign))

    def test_reclaim_survives_an_owner_pid_out_of_range(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        stopped_at_cleanup(self, marker)
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        unreachable = os.path.join(temporary, "lighthouse-readiness-99999999999-x")
        os.mkdir(unreachable)
        os.chmod(unreachable, 0o700)

        found, _ = readiness_in(self, work, home, temporary)

        self.assertEqual(found, [])
        self.assertTrue(os.path.isdir(unreachable))

    def test_reclaim_keeps_a_holder_that_is_not_private(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)
        stopped_at_cleanup(self, marker)
        temporary = scratch.temporary_folder(self, "lh-temporary-")
        shared = os.path.join(temporary, "lighthouse-readiness-{}-x".format(ended_pid()))
        os.mkdir(shared)
        os.chmod(shared, 0o755)
        kept = os.path.join(shared, "kept.txt")
        with open(kept, "w", encoding="utf-8") as handle:
            handle.write("must survive\n")

        found, _ = readiness_in(self, work, home, temporary)

        self.assertEqual(found, [])
        self.assertEqual(scratch.read_text(kept), "must survive\n")

    def test_answer_keeps_text_that_only_looks_like_a_number(self):
        work, home, env = setting(self, scratch.sample_profile())

        code, _, stderr = scratch.run_lighthouse(
            [
                "answer", "--repo", work,
                "--set", "python_version=3.10",
                "--set", "port=8080",
                "--set", 'browsers=["chromium","firefox"]',
            ],
            env,
        )

        self.assertEqual(code, 0, stderr)
        with open(os.path.join(state_folder(home, work), "answers.json"), encoding="utf-8") as handle:
            self.assertEqual(
                json.load(handle), {"python_version": "3.10", "port": 8080, "browsers": ["chromium", "firefox"]}
            )

if __name__ == "__main__":
    unittest.main()
