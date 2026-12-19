import http.client
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from lighthouse_tool import noninteractive, process_tree, suite
from lighthouse_tool.ports import port_map, port_pair, url_with_build_ports, with_build_ports
from lighthouse_tool.repo import Parser, Refusal, read_json_or_refuse

DEFAULT_EVERY_SECONDS = 5.0
EXIT_GRACE_SECONDS = 5.0
STATE_LISTING_SECONDS = 30
ZOMBIE_STATE = "Z"
ATTEMPT_SECONDS = 60
READY_KINDS = ("url", "line", "command")
URL_SCHEMES = ("http", "https")
FIRST_FAILING_STATUS = 400
LAST_CONTROL_CHARACTER = 0x20
DELETE_CHARACTER = 0x7F
EXIT_STATUS = re.compile(r"-?[0-9]{1,10}")
UNREQUESTABLE_URL = "start.ready is not an http or https URL lighthouse can request; fix it in the profile, or wait with --ready line or --ready command"

Check = Callable[[], bool]


def parser() -> Parser:
    arguments = Parser(prog="lighthouse wait", add_help=False)
    arguments.add_argument("--until")
    arguments.add_argument("--ready", choices=READY_KINDS)
    arguments.add_argument("--profile")
    arguments.add_argument("--log")
    arguments.add_argument("--port", type=port_pair, action="append")
    arguments.add_argument("--every", type=float, default=DEFAULT_EVERY_SECONDS)
    arguments.add_argument("--exit-file", required=True)
    arguments.add_argument("--pid-file", required=True)
    return arguments


def checked_options(options: Any) -> Any:
    if not options.exit_file.strip():
        raise Refusal("--exit-file names the file the awaited process writes its exit status to; give a path")
    if not options.pid_file.strip():
        raise Refusal("--pid-file names the file the awaited process's start wrote its process id to; give a path")
    if (options.until is None) == (options.ready is None):
        raise Refusal("give either --until <check> or --ready url|line|command with --profile <file>")
    if options.ready is not None and options.profile is None:
        raise Refusal("--ready reads start.ready from the profile; give --profile <file>")
    if options.ready is None and options.port:
        raise Refusal("--port rewrites the profile's start.ready; give it with --ready")
    if options.ready == "line" and options.log is None:
        raise Refusal("--ready line searches the start log; give --log <file>")
    if not options.every > 0:
        raise Refusal("--every must be a positive number of seconds")
    return options


def ready_text(profile_path: str) -> str:
    profile = read_json_or_refuse(profile_path)
    start = profile.get("start") if isinstance(profile, dict) else None
    ready = start.get("ready") if isinstance(start, dict) else None
    if not isinstance(ready, str) or not ready.strip():
        raise Refusal("{} has no start.ready to wait for".format(profile_path))
    return ready


def is_control(character: str) -> bool:
    return ord(character) <= LAST_CONTROL_CHARACTER or ord(character) == DELETE_CHARACTER


def requestable(url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
        return (
            parts.scheme in URL_SCHEMES
            and bool(parts.hostname)
            and parts.port != 0
            and bool(parts.hostname.encode("idna"))
        )
    except (ValueError, UnicodeError):
        return False


def checked_url(ready: str) -> str:
    url = ready.strip()
    if any(is_control(character) for character in url) or not requestable(url):
        raise Refusal(UNREQUESTABLE_URL)
    return urllib.parse.urlsplit(url).geturl()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *arguments: Any) -> None:
        return None


def url_answers(url: str) -> bool:
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(url, timeout=ATTEMPT_SECONDS) as response:
            return response.status < FIRST_FAILING_STATUS
    except urllib.error.HTTPError as answer:
        return answer.code < FIRST_FAILING_STATUS
    except http.client.InvalidURL:
        raise Refusal(UNREQUESTABLE_URL)
    except (OSError, ValueError, http.client.HTTPException):
        return False


def log_holds(log: str, line: str) -> bool:
    try:
        with open(log, encoding="utf-8", errors="replace") as handle:
            return line in handle.read()
    except OSError:
        return False


def ready_check(options: Any) -> Check:
    if options.ready is None:
        return lambda: check_passes(options.until)
    ready = ready_text(options.profile)
    ports = port_map(options.port)
    if options.ready == "url":
        url = checked_url(url_with_build_ports(checked_url(ready), ports))
        return lambda: url_answers(url)
    build_ready = with_build_ports(ready, ports)
    if options.ready == "line":
        return lambda: log_holds(options.log, build_ready)
    return lambda: check_passes(build_ready)


def check_passes(check: str, seconds: Optional[float] = None) -> bool:
    with process_tree.started(
        ["/bin/sh", "-c", check],
        0.0,
        env=noninteractive.environment(os.environ),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            return process.wait(timeout=seconds) == 0
        except subprocess.TimeoutExpired:
            return False


def deadline_after(seconds: Optional[float]) -> Optional[float]:
    return None if seconds is None else time.monotonic() + seconds


def seconds_left(deadline: Optional[float]) -> Optional[float]:
    return None if deadline is None else max(0.0, deadline - time.monotonic())


def has_passed(deadline: Optional[float]) -> bool:
    return deadline is not None and time.monotonic() >= deadline


def wait_until(check: Check, every: float, ended: Callable[[], bool]) -> Tuple[bool, float]:
    started = time.monotonic()
    while True:
        if ended():
            return False, time.monotonic() - started
        if check():
            return True, time.monotonic() - started
        time.sleep(every)


def exit_status(path: str) -> Optional[int]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read().strip()
    except OSError:
        return None
    return int(text) if EXIT_STATUS.fullmatch(text) else None


class Awaited(NamedTuple):
    pid: int
    recorded: float
    pid_file: str
    exit_file: str


def awaited_process(options: Any) -> Awaited:
    if not os.path.exists(options.pid_file):
        raise Refusal(
            "the awaited process has not recorded its process id in {pid_file}, so nothing will write {exit_file}: "
            "start that process first and run the wait in a later message, once the call that started it has returned".format(
                pid_file=options.pid_file, exit_file=options.exit_file
            )
        )
    pid, recorded = suite.started_pid(options.pid_file)
    return Awaited(pid, recorded, options.pid_file, options.exit_file)


def modified(path: str) -> Optional[float]:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def exit_written(awaited: Awaited) -> bool:
    written = modified(awaited.exit_file)
    return written is not None and written >= awaited.recorded


def exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def process_state(pid: int) -> str:
    if process_tree.reads_proc():
        fields = process_tree.proc_fields(process_tree.PROC_ROOT, pid)
        return fields[0] if fields else ""
    try:
        listed = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            env={**noninteractive.environment(os.environ), "LC_ALL": "C"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=STATE_LISTING_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return listed.stdout.decode("utf-8", errors="replace").strip()


def lives(awaited: Awaited) -> bool:
    if not exists(awaited.pid) or process_state(awaited.pid).startswith(ZOMBIE_STATE):
        return False
    started = process_tree.started_at(awaited.pid)
    earliest = awaited.recorded - suite.START_LEAD_SECONDS
    latest = awaited.recorded + suite.CLOCK_SLACK_SECONDS
    return started is None or earliest <= started <= latest


def ended_by(check: Check, awaited: Awaited) -> Optional[Dict[str, Any]]:
    if exit_written(awaited):
        return {"ready": False, "exited": True, "status": exit_status(awaited.exit_file)}
    if check():
        return {"ready": True, "exited": False}
    return None


def timed(outcome: Dict[str, Any], started: float) -> Dict[str, Any]:
    return {**outcome, "seconds": round(time.monotonic() - started, 3)}


def ended_without_exit_file(awaited: Awaited) -> Dict[str, Any]:
    return {
        "ready": False,
        "exited": True,
        "status": None,
        "reason": "process {} named in {} ended without writing {}".format(awaited.pid, awaited.pid_file, awaited.exit_file),
    }


def waited(check: Check, every: float, awaited: Awaited) -> Dict[str, Any]:
    started = time.monotonic()
    while True:
        outcome = ended_by(check, awaited)
        if outcome is not None:
            return timed(outcome, started)
        if not lives(awaited):
            break
        time.sleep(every)
    grace_ends = time.monotonic() + EXIT_GRACE_SECONDS
    while True:
        time.sleep(min(every, max(grace_ends - time.monotonic(), 0.0)))
        outcome = ended_by(check, awaited)
        if outcome is not None:
            return timed(outcome, started)
        if time.monotonic() >= grace_ends:
            return timed(ended_without_exit_file(awaited), started)


def run(argv: List[str]) -> Tuple[int, Optional[str], Optional[str]]:
    try:
        options = checked_options(parser().parse_args(argv[1:]))
        awaited = awaited_process(options)
        check = ready_check(options)
        result = waited(check, options.every, awaited)
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse wait: {}".format(refusal)
    return 0, json.dumps(result), None
