import json
import os
import socket
import stat
import unittest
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
    started.write("started")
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


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def signing_in_setting(test, user):
    port = free_port()
    marker = os.path.join(scratch.make_home(test), "started")
    surface = {
        **scratch.sample_profile()["surfaces"][0],
        "name": "web",
        "sign_in": {"method": "command", "command": "python3 sign_in.py {}".format(port)},
        "credentials": ["APP_USER"],
    }
    profile = bounded_profile(
        start={"command": "python3 serve.py {} {}".format(port, marker), "ready": "http://127.0.0.1:{}/".format(port)},
        surfaces=[surface],
    )
    work, home, _ = setting(test, profile)
    scratch.commit_files(work, {"serve.py": SERVE, "sign_in.py": SIGN_IN}, "add the product and its sign-in")
    folder = state_folder(home, work)
    os.makedirs(folder, mode=0o700)
    path = os.path.join(folder, "credentials.env")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("APP_USER={}\n".format(user))
    os.chmod(path, 0o600)
    return work, home, marker


def open_items_at_home(work, home):
    with mock.patch.dict(os.environ, {"HOME": home}):
        return readiness_module.open_items(work, None)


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
        work, home, _ = signing_in_setting(self, WRONG_USER)

        found = open_items_at_home(work, home)

        self.assertEqual([(entry["kind"], entry["name"]) for entry in found], [("sign-in", "web")])
        self.assertNotIn(WRONG_USER, json.dumps(found))

    def test_a_sign_in_that_succeeds_against_the_started_product_leaves_nothing_open(self):
        work, home, marker = signing_in_setting(self, SIGNED_IN_USER)

        found = open_items_at_home(work, home)

        self.assertEqual(found, [])
        self.assertTrue(os.path.exists(marker))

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
