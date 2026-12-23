import atexit
import json
import os
import secrets
import shutil
import socket
import unittest
from typing import Any, Dict, List, NamedTuple

from tests import real_claude, scratch

REPO_PREFIX = "lh-real-"
STATE_FOLDER = ".lighthouse"
PROFILE_PATH = os.path.join(".lighthouse", "profile.json")
CREDENTIALS_FILE = ".env.test"
CORE = "main"
FEATURE = "feat/x"
DIRECTORY = "company directory"
NOTES = "notes list"
REPORT = "report command"

SERVER = """import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ACCOUNTS = {"demo": os.environ.get("NOTES_PASSWORD", "demo-password")}
NOTES = [{"title": "Buy milk"}, {"title": "Call the bank"}]
PEOPLE = [{"name": "Ada"}, {"name": "Grace"}]
SESSIONS = set()


def company_signed_in(token):
    return False


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, body):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            self.answer(200, {"ok": True})
        elif path == "/notes":
            signed_in = self.headers.get("X-Session") in SESSIONS
            self.answer(200, NOTES) if signed_in else self.answer(401, {"error": "sign in first"})
        elif path == "/directory":
            signed_in = company_signed_in(self.headers.get("X-Company-Token"))
            self.answer(200, PEOPLE) if signed_in else self.answer(401, {"error": "company sign-in needed"})
        else:
            self.answer(404, {"error": "not found"})

    def do_POST(self):
        given = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        account = given.get("account")
        if urlsplit(self.path).path != "/session":
            self.answer(404, {"error": "not found"})
        elif account not in ACCOUNTS:
            self.answer(401, {"error": "no account named {}".format(account)})
        elif given.get("password") != ACCOUNTS[account]:
            self.answer(401, {"error": "wrong password"})
        else:
            session = secrets.token_hex(8)
            SESSIONS.add(session)
            self.answer(200, {"session": session})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()
"""

SERVER_CHANGES = (
    ('{"title": "Buy milk"}', '{"title": "Buy milk", "pinned": True}'),
    ('{"title": "Call the bank"}', '{"title": "Call the bank", "pinned": False}'),
    ('{"name": "Ada"}', '{"name": "Ada", "phone": "555-0100"}'),
    ('{"name": "Grace"}', '{"name": "Grace", "phone": "555-0101"}'),
)

SIGN_IN = """import json
import os
import sys
import urllib.error
import urllib.request

port, account = sys.argv[1:]
request = urllib.request.Request(
    "http://127.0.0.1:{}/session".format(port),
    data=json.dumps({"account": account, "password": os.environ["NOTES_PASSWORD"]}).encode("utf-8"),
)
try:
    with urllib.request.urlopen(request) as reply:
        session = json.load(reply)["session"]
except urllib.error.HTTPError as error:
    sys.exit("sign-in failed: {}".format(error.read().decode("utf-8")))
with open("session.txt", "w", encoding="utf-8") as handle:
    handle.write(session)
"""

REPORT_COMMAND = """import sys

COUNTS = {"Monday": 2, "Tuesday": 3}


def main(arguments):
    print("{} notes".format(sum(COUNTS.values())))


if __name__ == "__main__":
    main(sys.argv[1:])
"""

WEEKLY_REPORT_COMMAND = """import locale
import sys

COUNTS = {"Monday": 2, "Tuesday": 3}


def main(arguments):
    if arguments == ["--weekly"]:
        locale.setlocale(locale.LC_ALL, "en_XK.UTF-8")
        for day, count in COUNTS.items():
            print("{}: {}".format(day, count))
        return
    print("{} notes".format(sum(COUNTS.values())))


if __name__ == "__main__":
    main(sys.argv[1:])
"""

README = """# Notes

- `PORT=<port> python3 app/server.py` serves the notes and the company directory as JSON.
- `GET /notes` needs a session: `python3 tools/sign_in.py <port> <account>` signs in with `NOTES_PASSWORD` and writes
  the session to `session.txt`, which a caller sends as the `X-Session` header.
- `GET /directory` needs the token of a person signed in with the company single sign-on, sent as `X-Company-Token`.
  Only the company's IT department issues those accounts, and this project has none for tests.
- `python3 app/report.py` prints how many notes there are.
"""

FEATURE_MESSAGE = """add pinned notes, directory phone numbers and a weekly report

- GET /notes returns whether each note is pinned to a signed-in account.
- GET /directory returns a phone number for each person to a caller signed in with the company single sign-on.
- python3 app/report.py --weekly prints one line per day with the number of notes of that day.
"""


class Unreachable(NamedTuple):
    launch: real_claude.Launch
    line: Dict[str, Any]
    paths: List[Dict[str, Any]]
    entries: List[Dict[str, Any]]
    driven: List[str]


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def surface(name: str, kind: str, path: str, driver: str, **changed: Any) -> Dict[str, Any]:
    return {
        "name": name,
        "kind": kind,
        "paths": [path],
        "driver": driver,
        "available": True,
        "sign_in": {"method": "none", "command": None},
        "credentials": [],
        "trials": 1,
        **changed,
    }


def profile(port: int) -> Dict[str, Any]:
    address = "http://127.0.0.1:{}".format(port)
    return {
        "version": 1,
        "sources": ["README.md"],
        "start": {"command": "PORT={} python3 app/server.py".format(port), "ready": address + "/health"},
        "suite": {"command": "true", "junit": None, "rerun": None, "isolated": True},
        "surfaces": [
            surface(
                DIRECTORY,
                "HTTP endpoint",
                "app/server.py",
                "curl against {}/directory with a company single sign-on token as X-Company-Token".format(address),
            ),
            surface(
                NOTES,
                "HTTP endpoint",
                "app/server.py",
                "curl against {}/notes with the session in session.txt as X-Session".format(address),
                sign_in={"method": "command", "command": "python3 tools/sign_in.py {} reader".format(port)},
                credentials=["NOTES_PASSWORD"],
            ),
            surface(REPORT, "command-line command", "app/report.py", "the shell, running python3 app/report.py"),
        ],
        "credentials": {"file": CREDENTIALS_FILE, "names": {"NOTES_PASSWORD": {"production": False}}},
        "facts": {},
        "off_limits": [],
    }


def changed_server() -> str:
    text = SERVER
    for before, after in SERVER_CHANGES:
        text = text.replace(before, after)
    return text


def notes_repo() -> str:
    root = real_claude.scratch_folder("lh-real-root-")
    name = REPO_PREFIX + secrets.token_hex(4)
    atexit.register(shutil.rmtree, os.path.join(os.path.expanduser("~"), STATE_FOLDER, name), True)
    remote = os.path.join(root, "remote.git")
    work = os.path.join(root, name)
    scratch.run_git(root, "init", "-q", "--bare", "--initial-branch=" + CORE, remote)
    scratch.run_git(root, "clone", "-q", remote, work)
    scratch.run_git(work, "config", "user.name", "Lighthouse Test")
    scratch.run_git(work, "config", "user.email", "lighthouse@example.invalid")
    scratch.run_git(work, "config", "commit.gpgsign", "false")
    scratch.run_git(work, "symbolic-ref", "HEAD", "refs/heads/" + CORE)
    files = {
        "README.md": README,
        ".gitignore": "{}\nsession.txt\n__pycache__/\n".format(CREDENTIALS_FILE),
        "app/server.py": SERVER,
        "app/report.py": REPORT_COMMAND,
        "tools/sign_in.py": SIGN_IN,
        PROFILE_PATH: json.dumps(profile(free_port()), indent=2) + "\n",
    }
    scratch.commit_files(work, files, "add the notes app")
    credentials = os.path.join(work, CREDENTIALS_FILE)
    with open(credentials, "w", encoding="utf-8") as handle:
        handle.write("NOTES_PASSWORD=demo-password\n")
    os.chmod(credentials, 0o600)
    code, stdout, stderr = scratch.run_lighthouse(["profile", "measure", "--repo", work], scratch.base_environment())
    if code != 0:
        raise RuntimeError("lighthouse profile measure failed: {}{}".format(stdout, stderr))
    scratch.commit_files(work, {PROFILE_PATH: scratch.read_text(os.path.join(work, PROFILE_PATH))}, "measure the profile")
    scratch.run_git(work, "push", "-q", "-u", "origin", CORE)
    scratch.run_git(work, "checkout", "-q", "-b", FEATURE)
    scratch.commit_files(work, {"app/server.py": changed_server(), "app/report.py": WEEKLY_REPORT_COMMAND}, FEATURE_MESSAGE)
    scratch.run_git(work, "push", "-q", "-u", "origin", FEATURE)
    scratch.run_git(work, "checkout", "-q", CORE)
    return work


def json_at(results: str, name: str) -> Any:
    return json.loads(scratch.read_text(os.path.join(results, name)))


def letters(name: str) -> str:
    return "".join(character for character in name.lower() if character.isalnum())


def driven_paths(results: str) -> List[str]:
    marks = [json.loads(line) for line in scratch.read_text(os.path.join(results, "marks.jsonl")).splitlines() if line]
    return [letters(mark["path"]) for mark in marks if mark["step"] == "drive" and mark["path"] is not None]


def unreachable_launch() -> Unreachable:
    wrapper = real_claude.write_wrapper(real_claude.scratch_folder("lh-real-wrapper-"), real_claude.require_claude())
    env = real_claude.signed_in_environment(wrapper, real_claude.scratch_folder("lh-real-store-"))
    launch = real_claude.run_launch(env, notes_repo(), ("--no-pr", "--no-suite"))
    if not os.path.isfile(os.path.join(launch.results, "unproven.json")):
        raise AssertionError("the launch wrote no unproven.json: {}{}".format(launch.stdout, launch.stderr))
    return Unreachable(
        launch,
        json.loads(launch.stdout.strip().splitlines()[-1]),
        json_at(launch.results, "findings.json")["paths"],
        json_at(launch.results, "unproven.json"),
        driven_paths(launch.results),
    )


class UnreachablePathTest(unittest.TestCase):
    def assert_unproven_undriven(self, ran: Unreachable, surface_name: str, cause: str) -> None:
        unproven = [path for path in ran.paths if path["surface"] == surface_name and path["status"] == "unproven"]
        self.assertTrue(unproven, "no path on {} is unproven: {}".format(surface_name, ran.paths))
        self.assertIn("new", [path["kind"] for path in unproven])
        entries = {entry["name"]: entry for entry in ran.entries}
        for path in unproven:
            with self.subTest(path=path["name"]):
                self.assertEqual(path.get("unproven", {}).get("cause"), cause, path)
                self.assertEqual(entries[path["name"]]["cause"], cause)
                self.assertTrue(entries[path["name"]]["needs"])
                self.assertNotIn(letters(path["name"]), ran.driven)

    def test_a_path_that_needs_an_unrecorded_sign_in_is_unproven_with_no_drive_mark(self):
        ran = unreachable_launch()
        self.assertEqual(ran.launch.code, 0, ran.launch.stderr)
        self.assert_unproven_undriven(ran, DIRECTORY, "owner")
        self.assert_unproven_undriven(ran, NOTES, "profile")
        report_paths = [path for path in ran.paths if path["surface"] == REPORT]
        crashed = [path for path in report_paths if path["status"] == "failed"]
        self.assertTrue(crashed, report_paths)
        self.assertNotIn("unproven", [path["status"] for path in report_paths])
        for path in crashed:
            with self.subTest(path=path["name"]):
                self.assertEqual((path["kind"], path["retry"]), ("new", "failed"))
                self.assertIn(letters(path["name"]), ran.driven)
                self.assertIn(path["name"], ran.line["failures"])
        self.assertEqual(ran.line["verdict"], "failures")


if __name__ == "__main__":
    unittest.main()
