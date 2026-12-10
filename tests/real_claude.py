import atexit
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from lighthouse_tool import trial
from tests import scratch

SONNET = "claude-sonnet-5-5"
_PROGRAM = "claude"
_CALLS = "calls.jsonl"
_CI_VARIABLE = "CI"
_E2E_VARIABLE = "LIGHTHOUSE_E2E"
_MODEL_VARIABLES = ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL")
_CREDENTIAL_VARIABLES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR")
_STORE_VARIABLE = "PLUGIN_METRICS_DIR"
_SESSION_VARIABLE = "CLAUDE_CODE_SESSION_ID"
_CORE = "main"
_FEATURE = "feat/x"
_REPO_PREFIX = "lh-real-"
_STATE_FOLDER = ".lighthouse"
_PROFILE = os.path.join(".lighthouse", "profile.json")
_POLL_SECONDS = 0.1
_CALLER_REQUEST = "Reply only OK."
_CAFFEINATE_IGNORES_THE_CHILD = "caffeinate-ignores-the-child"
_RESTORED_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT)
_VERDICT_PROFILE: Dict[str, Any] = {
    "version": 1,
    "sources": [],
    "suite": {"command": "true", "junit": None, "rerun": None, "isolated": True},
    "surfaces": [
        {
            "name": "cli",
            "kind": "command line",
            "paths": ["README.md"],
            "driver": "the shell",
            "available": False,
            "sign_in": {"method": "none", "command": None},
            "credentials": [],
            "trials": 1,
        }
    ],
    "credentials": {"file": None, "names": {}},
    "facts": {},
    "off_limits": [],
}

_WRAPPER = """#!{python}
import fcntl
import json
import os
import sys

FOLDER = {folder!r}
TARGET = {target!r}


def null_input():
    try:
        given = os.fstat(0)
    except OSError:
        return False
    null = os.stat(os.devnull)
    return (given.st_dev, given.st_ino) == (null.st_dev, null.st_ino)


working = os.getcwd()
record = {{
    "argv": sys.argv[1:],
    "cwd": working,
    "pid": os.getpid(),
    "env": dict(os.environ),
    "stdin_null": null_input(),
    "siblings": sorted(os.listdir(os.path.dirname(working))),
}}
line = (json.dumps(record) + "\\n").encode("utf-8")
descriptor = os.open(os.path.join(FOLDER, {calls!r}), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
try:
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    os.write(descriptor, line)
finally:
    os.close(descriptor)
os.execv(TARGET, [TARGET, *sys.argv[1:]])
"""

_memo: Dict[str, Any] = {}


class RecordedEnvironment(Dict[str, str]):
    def __repr__(self) -> str:
        return "<recorded environment of {} variables>".format(len(self))


def _with_recorded_environment(record: Dict[str, Any]) -> Dict[str, Any]:
    return {**record, "env": RecordedEnvironment(record["env"])}


class Launch(NamedTuple):
    code: int
    stdout: str
    stderr: str
    repo: str
    results: str
    store: str
    wrapper: str


class Blocked(NamedTuple):
    launch: Launch
    stand_ins: str


def installed_claude(environ: Mapping[str, str]) -> Optional[str]:
    path = trial.search_path(environ.get("PATH", os.defpath), trial.config_folder(environ))
    return shutil.which(_PROGRAM, path=path)


def require_claude(environ: Mapping[str, str] = os.environ) -> str:
    if environ.get(_CI_VARIABLE):
        raise unittest.SkipTest("CI is set: real-Claude tests run on the owner's Mac before each release")
    found = installed_claude(environ)
    if found is None:
        raise AssertionError("claude, the Claude Code CLI, is not installed on PATH; real-Claude tests need it")
    return found


def scratch_folder(prefix: str) -> str:
    folder = os.path.realpath(tempfile.mkdtemp(prefix=prefix))
    atexit.register(shutil.rmtree, folder, True)
    return folder


def write_wrapper(folder: str, target: str) -> str:
    path = os.path.join(folder, _PROGRAM)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(_WRAPPER.format(python=sys.executable, folder=folder, target=target, calls=_CALLS))
    os.chmod(path, 0o755)
    return folder


def calls(folder: str) -> List[Dict[str, Any]]:
    path = os.path.join(folder, _CALLS)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    return [_with_recorded_environment(json.loads(line)) for line in text.split("\n")[:-1] if line.strip()]


def _real_home() -> str:
    return os.path.expanduser("~")


def signed_in_environment(wrapper: str, store: str) -> Dict[str, str]:
    base = scratch.base_environment()
    path = trial.search_path(base.get("PATH", os.defpath), trial.config_folder(base))
    kept = {name: value for name, value in base.items() if name != _E2E_VARIABLE}
    return {
        **kept,
        "HOME": _real_home(),
        "PATH": os.pathsep.join([wrapper, path]),
        **{name: SONNET for name in _MODEL_VARIABLES},
        _STORE_VARIABLE: store,
    }


def signed_out_environment(wrapper: str, store: str, home: str) -> Dict[str, str]:
    signed_in = signed_in_environment(wrapper, store)
    kept = {name: value for name, value in signed_in.items() if name not in _CREDENTIAL_VARIABLES}
    return {**kept, "HOME": home}


def _cloned() -> str:
    root = scratch_folder("lh-real-root-")
    name = _REPO_PREFIX + secrets.token_hex(4)
    atexit.register(shutil.rmtree, os.path.join(_real_home(), _STATE_FOLDER, name), True)
    remote = os.path.join(root, "remote.git")
    work = os.path.join(root, name)
    scratch.run_git(root, "init", "-q", "--bare", "--initial-branch=" + _CORE, remote)
    scratch.run_git(root, "clone", "-q", remote, work)
    scratch.run_git(work, "config", "user.name", "Lighthouse Test")
    scratch.run_git(work, "config", "user.email", "lighthouse@example.invalid")
    scratch.run_git(work, "config", "commit.gpgsign", "false")
    scratch.run_git(work, "symbolic-ref", "HEAD", "refs/heads/" + _CORE)
    scratch.commit_files(work, {"README.md": "# scratch\n"}, "add the readme")
    scratch.run_git(work, "push", "-q", "-u", "origin", _CORE)
    return work


def _cut_feature(work: str) -> None:
    scratch.run_git(work, "checkout", "-q", "-b", _FEATURE)
    scratch.commit_files(work, {"feature.txt": "only on the feature branch\n"}, "add the feature")
    scratch.run_git(work, "push", "-q", "-u", "origin", _FEATURE)
    scratch.run_git(work, "checkout", "-q", _CORE)


def feature_repo(missing_feature: bool = False) -> str:
    work = _cloned()
    if not missing_feature:
        _cut_feature(work)
    return work


def _measured_profile(work: str) -> str:
    completed = subprocess.run(
        [sys.executable, scratch.LIGHTHOUSE, "profile", "measure", "--repo", work],
        env=scratch.base_environment(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError("lighthouse profile measure failed in {}: {}".format(work, completed.stdout + completed.stderr))
    return scratch.read_text(os.path.join(work, _PROFILE))


def verdict_repo() -> str:
    work = _cloned()
    scratch.commit_files(work, {_PROFILE: json.dumps(_VERDICT_PROFILE, indent=2) + "\n"}, "record the profile")
    scratch.commit_files(work, {_PROFILE: _measured_profile(work)}, "measure the profile")
    scratch.run_git(work, "push", "-q", "origin", _CORE)
    _cut_feature(work)
    return work


def _launch_command(repo: str, results: str, flags: Sequence[str]) -> List[str]:
    return [
        sys.executable, scratch.LIGHTHOUSE, "launch",
        "--repo", repo, "--core", _CORE, "--feature", _FEATURE, "--results", results,
        *flags,
    ]


def _fresh_results() -> str:
    return os.path.join(scratch_folder("lh-real-results-"), "results")


def _first_on_path(env: Mapping[str, str]) -> str:
    return env.get("PATH", "").split(os.pathsep)[0]


def run_launch(env: Dict[str, str], repo: str, flags: Sequence[str] = (), prefix: Sequence[str] = ()) -> Launch:
    results = _fresh_results()
    completed = subprocess.run(
        [*prefix, *_launch_command(repo, results, flags)],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    return Launch(
        completed.returncode, completed.stdout, completed.stderr, repo, results, env.get(_STORE_VARIABLE, ""), _first_on_path(env)
    )


def _launch_signals(ignore_sighup: bool) -> Callable[[], None]:
    def reset() -> None:
        for number in _RESTORED_SIGNALS:
            signal.signal(number, signal.SIG_DFL)
        signal.signal(signal.SIGHUP, signal.SIG_IGN if ignore_sighup else signal.SIG_DFL)

    return reset


def start_launch(
    env: Dict[str, str], repo: str, flags: Sequence[str] = (), ignore_sighup: bool = False
) -> Tuple["subprocess.Popen[str]", str]:
    results = _fresh_results()
    process = subprocess.Popen(
        _launch_command(repo, results, flags),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        preexec_fn=_launch_signals(ignore_sighup),
    )
    return process, results


def wait_for_call(wrapper: str, count: int = 1, seconds: float = 60) -> List[Dict[str, Any]]:
    deadline = time.monotonic() + seconds
    found = calls(wrapper)
    while len(found) < count:
        if time.monotonic() >= deadline:
            raise AssertionError("gave up after {:g} seconds waiting for {} claude calls; {} recorded".format(seconds, count, len(found)))
        time.sleep(_POLL_SECONDS)
        found = calls(wrapper)
    return found


def call(args: Sequence[str], env: Mapping[str, str], cwd: str) -> Tuple[int, str, str]:
    program = shutil.which(_PROGRAM, path=env.get("PATH", os.defpath))
    if program is None:
        raise FileNotFoundError("claude is not on the PATH the call was given")
    completed = subprocess.run(
        [program, *args], env=dict(env), cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def shared(key: str, make: Callable[[], Any]) -> Any:
    if key not in _memo:
        _memo[key] = make()
    return _memo[key]


def _signed_in_wrapper_and_store() -> Tuple[str, Dict[str, str]]:
    wrapper = write_wrapper(scratch_folder("lh-real-wrapper-"), require_claude())
    return wrapper, signed_in_environment(wrapper, scratch_folder("lh-real-store-"))


def _made_caller_session() -> str:
    _, env = _signed_in_wrapper_and_store()
    code, stdout, stderr = call(
        ["-p", _CALLER_REQUEST, "--model", "sonnet", "--effort", "low", "--output-format", "json"],
        env,
        scratch_folder("lh-real-caller-"),
    )
    try:
        reply = json.loads(stdout)
    except ValueError:
        reply = None
    session = reply.get("session_id") if isinstance(reply, dict) else None
    if not isinstance(session, str) or not session:
        raise RuntimeError("the caller call exited {} with no session_id: {}".format(code, stderr.strip()))
    return session


def caller_session() -> str:
    return shared("caller_session", _made_caller_session)


def _caffeinate_ignoring_the_child() -> str:
    from tests.test_launch import write_awake_stand_ins

    stand_ins = write_awake_stand_ins(scratch_folder("lh-real-awake-"))
    open(os.path.join(stand_ins, _CAFFEINATE_IGNORES_THE_CHILD), "w").close()
    return stand_ins


def _made_blocked_launch() -> Blocked:
    wrapper, env = _signed_in_wrapper_and_store()
    stand_ins = _caffeinate_ignoring_the_child()
    path = os.pathsep.join([wrapper, stand_ins, env["PATH"].split(os.pathsep, 1)[1]])
    return Blocked(run_launch({**env, "PATH": path}, feature_repo(missing_feature=True)), stand_ins)


def blocked_launch() -> Blocked:
    return shared("blocked_launch", _made_blocked_launch)


def _made_verdict_launch() -> Launch:
    _, env = _signed_in_wrapper_and_store()
    return run_launch({**env, _SESSION_VARIABLE: caller_session()}, verdict_repo(), ("--no-pr",))


def verdict_launch() -> Launch:
    return shared("verdict_launch", _made_verdict_launch)
