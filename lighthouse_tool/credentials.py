import base64
import json
import os
import re
import shlex
import stat
import subprocess
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lighthouse_tool import noninteractive, process_tree
from lighthouse_tool import repo as repository
from lighthouse_tool.ports import port_map, port_pair, with_build_ports
from lighthouse_tool.repo import Parser, Refusal, require_root

Outcome = Tuple[int, Optional[str], Optional[str]]
Problem = Dict[str, Optional[str]]
Secrets = Tuple[Tuple[str, str], ...]

FILE_NAME = "credentials.env"
FILLED_VARIABLE = "LIGHTHOUSE_FILLED"
SHARED_MODE_BITS = stat.S_IRGRP | stat.S_IWGRP | stat.S_IROTH | stat.S_IWOTH
REFUSING_KINDS = ("missing-file", "mode", "not-ignored", "production")
QUOTES = ("'", '"')
EXPORT_PREFIX = re.compile(r"^export\s+")
VARIABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PERCENT_ESCAPE = re.compile(r"%[0-9A-F]{2}")


def credentials_parser() -> Parser:
    arguments = Parser(prog="lighthouse credentials", add_help=False)
    arguments.add_argument("action", choices=["init", "check"])
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--profile")
    return arguments


def with_credentials_parser() -> Parser:
    arguments = Parser(prog="lighthouse with-credentials", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--profile")
    arguments.add_argument("--cwd")
    arguments.add_argument("--sign-in", type=int)
    arguments.add_argument("--port", type=port_pair, action="append")
    return arguments


def run(argv: List[str]) -> Outcome:
    subcommand = argv[0] if argv else "credentials"
    try:
        if subcommand == "with-credentials":
            return with_credentials(argv[1:])
        return credentials(argv[1:])
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse {}: {}".format(subcommand, refusal)


def credentials(arguments: List[str]) -> Outcome:
    options = credentials_parser().parse_args(arguments)
    root, profile = located(options.repo, options.profile)
    if options.action == "init":
        return init(root, profile)
    return check(root, profile)


def located(repo: str, profile_path: Optional[str]) -> Tuple[str, Dict[str, Any]]:
    root = require_root(repo)
    profile = repository.load_profile(root, profile_path)
    if not isinstance(profile, dict):
        raise Refusal("no readable profile; run lighthouse:init to write .lighthouse/profile.json")
    if credentials_path(root, profile) is None:
        raise Refusal("cannot locate the credentials file for {}".format(repo))
    return root, profile


def credentials_section(profile: Dict[str, Any]) -> Dict[str, Any]:
    section = profile.get("credentials")
    return section if isinstance(section, dict) else {}


def project_file(profile: Dict[str, Any]) -> Optional[str]:
    named = credentials_section(profile).get("file")
    return named if isinstance(named, str) and named else None


def credentials_path(repo: str, profile: Dict[str, Any]) -> Optional[str]:
    named = project_file(profile)
    if named is not None:
        root = repository.toplevel(repo)
        return os.path.join(root, named) if root else None
    folder = repository.state_dir(repo)
    return os.path.join(folder, FILE_NAME) if folder else None


def production_names(profile: Dict[str, Any]) -> List[str]:
    names = credentials_section(profile).get("names")
    entries = names if isinstance(names, dict) else {}
    return [name for name, entry in entries.items() if isinstance(entry, dict) and entry.get("production") is True]


def needed_names(profile: Dict[str, Any]) -> List[str]:
    live = set(production_names(profile))
    return [name for name in credential_names(profile) if name not in live]


def credential_names(profile: Dict[str, Any]) -> List[str]:
    names = credentials_section(profile).get("names")
    declared = list(names) if isinstance(names, dict) else []
    surfaces = profile.get("surfaces")
    surface_names = [
        name
        for surface in (surfaces if isinstance(surfaces, list) else [])
        if isinstance(surface, dict) and isinstance(surface.get("credentials"), list)
        for name in surface["credentials"]
        if isinstance(name, str)
    ]
    return list(dict.fromkeys([*declared, *surface_names]))


def unquoted(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in QUOTES:
        return value[1:-1]
    return value


def parsed_line(line: str) -> Optional[Tuple[str, str]]:
    text = line.strip()
    if not text or text.startswith("#") or "=" not in text:
        return None
    name, value = text.split("=", 1)
    variable = EXPORT_PREFIX.sub("", name.strip())
    return (variable, unquoted(value.strip())) if VARIABLE_NAME.match(variable) else None


def read_entries(path: str) -> Dict[str, str]:
    try:
        with open(path, encoding="utf-8") as credentials_file:
            lines = credentials_file.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    pairs = [pair for pair in (parsed_line(line) for line in lines) if pair is not None]
    return dict(pairs)


def file_mode(path: str) -> Optional[int]:
    try:
        return stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        return None


def is_ignored(root: str, path: str) -> bool:
    code, _, _ = repository.git(root, ["check-ignore", "-q", "--", path])
    return code == 0


def file_problems(repo: str, profile: Dict[str, Any]) -> List[Problem]:
    path = credentials_path(repo, profile)
    if path is None:
        return [{"kind": "missing-file", "name": None}]
    mode = file_mode(path)
    root = repository.toplevel(repo) or repo
    file_level = [
        *([{"kind": "missing-file", "name": None}] if mode is None else []),
        *([{"kind": "mode", "name": None}] if mode is not None and mode & SHARED_MODE_BITS else []),
        *([{"kind": "not-ignored", "name": None}] if project_file(profile) and not is_ignored(root, path) else []),
    ]
    entries = read_entries(path) if mode is not None else {}
    name_level = [
        {"kind": "missing" if name not in entries else "empty", "name": name}
        for name in needed_names(profile)
        if not entries.get(name)
    ]
    production = [{"kind": "production", "name": name} for name in production_names(profile) if entries.get(name)]
    return [*file_level, *name_level, *production]


def reason(problem: Problem, path: str) -> str:
    kind, name = problem["kind"], problem["name"]
    if kind == "missing-file":
        return "{} does not exist; run lighthouse credentials init".format(path)
    if kind == "mode":
        return "{} has mode {:04o}, so group or others can read or write it; run chmod 600 on it".format(
            path, file_mode(path) or 0
        )
    if kind == "not-ignored":
        return "{} is not ignored by git, so it could be committed".format(path)
    if kind == "missing":
        return "{} is absent from {}".format(name, path)
    if kind == "empty":
        return "{} has an empty value in {}".format(name, path)
    return "{} is marked production in the profile and has a value in {}".format(name, path)


def init(root: str, profile: Dict[str, Any]) -> Outcome:
    if project_file(profile) is not None:
        path = credentials_path(root, profile)
        return 0, json.dumps({"file": path, "created": False, "added": [], "project_file": True}), None
    folder = repository.ensure_state_dir(root)
    if folder is None:
        raise Refusal("cannot create the state folder for {}".format(root))
    path = os.path.join(folder, FILE_NAME)
    created = not os.path.exists(path)
    if created:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        os.chmod(path, 0o600)
    present = read_entries(path)
    added = [name for name in needed_names(profile) if name not in present]
    if added:
        append_names(path, added)
    return 0, json.dumps({"file": path, "created": created, "added": added, "project_file": False}), None


def append_names(path: str, names: List[str]) -> None:
    with open(path, encoding="utf-8") as credentials_file:
        existing = credentials_file.read()
    separator = "\n" if existing and not existing.endswith("\n") else ""
    with open(path, "a", encoding="utf-8") as credentials_file:
        credentials_file.write(separator + "".join("{}=\n".format(name) for name in names))


def check(root: str, profile: Dict[str, Any]) -> Outcome:
    path = credentials_path(root, profile) or ""
    problems = file_problems(root, profile)
    report = json.dumps({"file": path, "ok": not problems, "problems": problems})
    if not problems:
        return 0, report, None
    reasons = "\n".join("lighthouse credentials check: {}".format(reason(problem, path)) for problem in problems)
    return 1, report, reasons


WITH_CREDENTIALS_USAGE = (
    "usage: lighthouse with-credentials --repo <repo> [--profile <path>] [--cwd <dir>]"
    " (--sign-in <surface index> [--port <profile port>=<build port>]... | -- <command...>)"
)


def split_command(arguments: List[str]) -> Tuple[List[str], List[str]]:
    if "--" not in arguments:
        return arguments, []
    boundary = arguments.index("--")
    return arguments[:boundary], arguments[boundary + 1 :]


def sign_in_command(profile: Dict[str, Any], index: int, ports: Dict[int, int]) -> List[str]:
    surfaces = profile.get("surfaces")
    listed = surfaces if isinstance(surfaces, list) else []
    if not 0 <= index < len(listed) or not isinstance(listed[index], dict):
        raise Refusal("the profile has no surface {}; surfaces are numbered from 0".format(index))
    sign_in = listed[index].get("sign_in")
    command = sign_in.get("command") if isinstance(sign_in, dict) else None
    if not isinstance(command, str) or not command.strip():
        raise Refusal("surface {} records no sign_in command".format(index))
    return ["/bin/sh", "-c", with_build_ports(command, ports)]


def encodings(value: str) -> List[str]:
    raw = value.encode("utf-8")
    percent = [urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)]
    return [
        value,
        json.dumps(value)[1:-1],
        json.dumps(value, ensure_ascii=False)[1:-1],
        *percent,
        *[PERCENT_ESCAPE.sub(lambda escape: escape.group(0).lower(), form) for form in percent],
        base64.b64encode(raw).decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(raw).decode("ascii").rstrip("="),
        shlex.quote(value),
    ]


def is_within(folder: str, path: str) -> bool:
    return os.path.realpath(path).startswith(os.path.realpath(folder) + os.sep)


def is_regular_file(path: str) -> bool:
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except OSError:
        return False


def reachable_files(root: str, profiles: Iterable[Any]) -> List[str]:
    top = repository.toplevel(root)
    named = [project_file(profile) for profile in profiles if isinstance(profile, dict)]
    inside = [os.path.join(top, name) for name in named if top and name and is_within(top, os.path.join(top, name))]
    folder = repository.state_dir(root)
    state_file = [os.path.join(folder, FILE_NAME)] if folder else []
    return [path for path in dict.fromkeys([*inside, *state_file]) if is_regular_file(path)]


def filled_names() -> List[str]:
    return [name for name in os.environ.get(FILLED_VARIABLE, "").split(",") if name]


def reachable_secrets(root: str, profiles: Iterable[Any]) -> Secrets:
    readable = [profile for profile in profiles if isinstance(profile, dict)]
    from_files = [
        (name, value) for path in reachable_files(root, readable) for name, value in read_entries(path).items() if value
    ]
    declared = [name for profile in readable for name in credential_names(profile)]
    names = dict.fromkeys([*filled_names(), *declared, *(name for name, _ in from_files)])
    from_environment = [(name, os.environ[name]) for name in names if os.environ.get(name)]
    return tuple(dict.fromkeys([*from_files, *from_environment]))


def redacted(text: str, filled: Iterable[Tuple[str, str]]) -> str:
    forms = {form: name for name, value in filled for form in encodings(value) if form}
    result = text
    for form in sorted(forms, key=len, reverse=True):
        result = result.replace(form, "[redacted:{}]".format(forms[form]))
    return result


def passed_on(text: str, filled: Dict[str, str]) -> Optional[str]:
    clean = redacted(text, filled.items())
    trimmed = clean[:-1] if clean.endswith("\n") else clean
    return trimmed if clean else None


def with_credentials(arguments: List[str]) -> Outcome:
    flags, given = split_command(arguments)
    options = with_credentials_parser().parse_args(flags)
    if (options.sign_in is None) == (not given) or (options.sign_in is None and options.port):
        raise Refusal(WITH_CREDENTIALS_USAGE)
    root, profile = located(options.repo, options.profile)
    if options.sign_in is None:
        return credentialed(root, profile, given, options.cwd or root)
    return signed_in_outcome(root, profile, options.sign_in, options.cwd or root, port_map(options.port))


def signed_in(
    root: str, profile: Dict[str, Any], index: int, cwd: str, ports: Dict[int, int], seconds: Optional[float] = None
) -> Tuple[int, str]:
    code, stdout, stderr = signed_in_outcome(root, profile, index, cwd, ports, seconds)
    return code, last_line("\n".join(text for text in (stdout, stderr) if text))


def signed_in_outcome(
    root: str, profile: Dict[str, Any], index: int, cwd: str, ports: Dict[int, int], seconds: Optional[float] = None
) -> Outcome:
    return credentialed(root, profile, sign_in_command(profile, index, ports), cwd, seconds)


def last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def completed_run(
    command: List[str], cwd: str, env: Dict[str, str], seconds: Optional[float]
) -> "subprocess.CompletedProcess[str]":
    if seconds is None:
        return subprocess.run(
            command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace"
        )
    with process_tree.started(
        command,
        0.0,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    ) as process:
        stdout, stderr = process.communicate(timeout=seconds)
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def credentialed(
    root: str, profile: Dict[str, Any], command: List[str], cwd: str, seconds: Optional[float] = None
) -> Outcome:
    path = credentials_path(root, profile) or ""
    refusing = [problem for problem in file_problems(root, profile) if problem["kind"] in REFUSING_KINDS]
    if refusing:
        reasons = [reason(problem, path) for problem in refusing]
        return (
            2,
            json.dumps({"error": "refused, running nothing", "file": path, "problems": refusing}),
            "\n".join("lighthouse with-credentials: refused, running nothing: {}".format(text) for text in reasons),
        )
    entries = read_entries(path)
    filled = {name: value for name, value in entries.items() if value}
    env = {
        **noninteractive.environment(os.environ),
        **filled,
        FILLED_VARIABLE: ",".join(dict.fromkeys([*filled_names(), *filled])),
    }
    try:
        completed = completed_run(command, cwd, env, seconds)
    except OSError as error:
        message = redacted("cannot run {}: {}".format(command[0], error.strerror or error), filled.items())
        return 2, json.dumps({"error": message}), "lighthouse with-credentials: {}".format(message)
    code = completed.returncode if completed.returncode >= 0 else 128 - completed.returncode
    return code, passed_on(completed.stdout, filled), passed_on(completed.stderr, filled)
