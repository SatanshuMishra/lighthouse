import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from lighthouse_tool import credentials, suite, test_bounds, turn, wait
from lighthouse_tool import profile as profiles
from lighthouse_tool import repo as repository
from lighthouse_tool.repo import Parser, Refusal, require_root

Outcome = Tuple[int, Optional[str], Optional[str]]
Item = Dict[str, Optional[str]]

UNREADABLE_PROFILE_KINDS = ("missing", "malformed")
UNFILLED_CREDENTIAL_KINDS = ("missing", "empty")
TEST_BOUND_KIND = "test-bound"
SIGN_IN_KIND = "sign-in"
NO_SIGN_IN = "none"
SIGN_IN_FIX = (
    "fix the sign_in command so it signs in against the product started from HEAD, saves the signed-in state"
    " where the project's tests read it, and exits 0 only once signed in"
)
Signing = Tuple[int, str, Optional[str]]
SignedIn = Optional[Tuple[int, str]]
READINESS_BOUND_SECONDS = 600
HOLDER_PREFIX = "lighthouse-readiness-"
HOLDER_NAME = re.compile(re.escape(HOLDER_PREFIX) + r"([0-9]+)-[^-]+")
HOLDER_MODE = stat.S_IRWXU
HEAD_FOLDER = "head"
WORKTREE_LINE = "worktree "


def readiness_parser() -> Parser:
    arguments = Parser(prog="lighthouse readiness", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--profile")
    return arguments


def answer_parser() -> Parser:
    arguments = Parser(prog="lighthouse answer", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--set", action="append", required=True, dest="settings")
    arguments.add_argument("--profile")
    return arguments


def run(argv: List[str]) -> Outcome:
    subcommand = argv[0] if argv else "readiness"
    try:
        if subcommand == "answer":
            return answer(argv[1:])
        return readiness(argv[1:])
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse {}: {}".format(subcommand, refusal)


def profile_path_option(path: Optional[str]) -> Optional[str]:
    return os.path.abspath(path) if path else None


def readable_profile(root: str, path: Optional[str]) -> Optional[Dict[str, Any]]:
    problems = profiles.check_profile(root, path)
    if any(found["kind"] in UNREADABLE_PROFILE_KINDS for found in problems):
        return None
    loaded = repository.load_profile(root, path)
    return loaded if isinstance(loaded, dict) else None


def item(kind: str, name: Optional[str], question: str, file: Optional[str] = None) -> Item:
    return {"kind": kind, "name": name, "question": question, "file": file}


def fact_items(profile: Dict[str, Any], answers: Dict[str, Any]) -> List[Item]:
    facts = profile.get("facts")
    entries = facts if isinstance(facts, dict) else {}
    return [
        item("fact", name, "What is {}? {}".format(name, recheck_of(fact)).strip())
        for name, fact in entries.items()
        if isinstance(fact, dict) and fact.get("confirmed") is not True and name not in answers
    ]


def recheck_of(fact: Dict[str, Any]) -> str:
    recheck = fact.get("recheck")
    return recheck if isinstance(recheck, str) else ""


def credential_items(root: str, profile: Dict[str, Any]) -> List[Item]:
    path = credentials.credentials_path(root, profile)
    unfilled = [
        found["name"]
        for found in credentials.file_problems(root, profile)
        if found["kind"] in UNFILLED_CREDENTIAL_KINDS and found["name"]
    ]
    return [item("credential", name, "Fill {} in {}".format(name, path), path) for name in unfilled]


def test_bound_items(root: str, profile: Dict[str, Any], answers: Dict[str, Any]) -> List[Item]:
    suite = profile.get("suite")
    command = suite.get("command") if isinstance(suite, dict) else None
    if not isinstance(command, str):
        return []
    named = [
        ("{}:{}".format(TEST_BOUND_KIND, found.runner), found)
        for found in test_bounds.bound_findings(root, command)
    ]
    return [item(TEST_BOUND_KIND, name, found.question, found.file) for name, found in named if name not in answers]


def open_items(root: str, path: Optional[str]) -> List[Item]:
    profile = readable_profile(root, path)
    if profile is None:
        return [item("profile", None, "Run lighthouse:init to write the profile.")]
    answers = repository.read_answers(root)
    open_credentials = credential_items(root, profile)
    return [
        *fact_items(profile, answers),
        *open_credentials,
        *test_bound_items(root, profile, answers),
        *([] if open_credentials else sign_in_items(root, profile)),
    ]


def signing_surfaces(profile: Dict[str, Any]) -> List[Signing]:
    listed = profile.get("surfaces")
    return [
        (index, surface_name(index, surface), sign_in_text(surface))
        for index, surface in enumerate(listed if isinstance(listed, list) else [])
        if isinstance(surface, dict)
        and surface.get("available") is not False
        and isinstance(sign_in_method(surface), str)
        and sign_in_method(surface) != NO_SIGN_IN
    ]


def sign_in_method(surface: Dict[str, Any]) -> Any:
    return profiles.section(surface, "sign_in").get("method")


def sign_in_text(surface: Dict[str, Any]) -> Optional[str]:
    command = profiles.section(surface, "sign_in").get("command")
    return command if isinstance(command, str) and command.strip() else None


def surface_name(index: int, surface: Dict[str, Any]) -> str:
    name = surface.get("name")
    return name if isinstance(name, str) and name else "surface {}".format(index)


def commandless_item(name: str) -> Item:
    question = "Surface {} records a sign_in method but no sign_in command; record a command that signs in: {}.".format(
        name, SIGN_IN_FIX
    )
    return item(SIGN_IN_KIND, name, question)


def sign_in_items(root: str, profile: Dict[str, Any]) -> List[Item]:
    signing = signing_surfaces(profile)
    commanded = [entry for entry in signing if entry[2] is not None]
    commandless = [commandless_item(name) for _, name, command in signing if command is None]
    if not commanded:
        return commandless
    reclaim_stale_holders(root)
    holder = tempfile.mkdtemp(prefix="{}{}-".format(HOLDER_PREFIX, os.getpid()))
    worktree = os.path.join(holder, HEAD_FOLDER)
    try:
        added, _, error = repository.git(root, ["worktree", "add", "--quiet", "--detach", worktree, "HEAD"])
        if added != 0:
            unadded = "a worktree of HEAD could not be added: {}".format(error.strip())
            return [*commandless, product_item(commanded, unadded)]
        return [*commandless, *signed_in_items(root, worktree, holder, profile, commanded)]
    finally:
        repository.git(root, ["worktree", "remove", "--force", worktree])
        repository.git(root, ["worktree", "prune"])
        shutil.rmtree(holder, ignore_errors=True)


def owner_of(holder: str) -> Optional[int]:
    named = HOLDER_NAME.fullmatch(os.path.basename(holder))
    return int(named.group(1)) if named else None


def is_own_private_folder(path: str) -> bool:
    try:
        found = os.lstat(path)
    except OSError:
        return False
    return (
        stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and stat.S_IMODE(found.st_mode) == HOLDER_MODE
    )


def is_stale(holder: str) -> bool:
    if not is_own_private_folder(holder):
        return False
    owner = owner_of(holder)
    return owner is not None and not turn.running(owner)


def registered_holders(root: str) -> List[str]:
    code, porcelain, _ = repository.git(root, ["worktree", "list", "--porcelain"])
    listed = [line[len(WORKTREE_LINE):] for line in porcelain.splitlines() if line.startswith(WORKTREE_LINE)]
    return [os.path.dirname(path) for path in listed if os.path.basename(path) == HEAD_FOLDER] if code == 0 else []


def temporary_holders() -> List[str]:
    folder = tempfile.gettempdir()
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, name) for name in names if name.startswith(HOLDER_PREFIX)]


def reclaim_stale_holders(root: str) -> None:
    for holder in dict.fromkeys(registered_holders(root)):
        if is_stale(holder):
            repository.git(root, ["worktree", "remove", "--force", os.path.join(holder, HEAD_FOLDER)])
            shutil.rmtree(holder, ignore_errors=True)
    for holder in dict.fromkeys(temporary_holders()):
        if is_stale(holder):
            shutil.rmtree(holder, ignore_errors=True)
    repository.git(root, ["worktree", "prune"])


def product_item(commanded: List[Signing], problem: str) -> Item:
    names = ", ".join(name for _, name, _ in commanded)
    question = "Sign-in was not tried because {}; fix that so readiness can sign in.".format(problem)
    return item(SIGN_IN_KIND, names, question)


def with_detail(text: str, detail: str) -> str:
    return "{}: {}".format(text, detail) if detail else text


def last_logged_line(path: str, hidden: credentials.Secrets) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as log:
            text = log.read()
    except OSError:
        return ""
    return credentials.last_line(credentials.redacted(text, hidden))


def answered_before_start(worktree: str, profile: Dict[str, Any], start_log: str) -> Optional[str]:
    ready = profiles.section(profile, "start").get("ready")
    if suite.step_command(profile, "start") is None or not isinstance(ready, str):
        return None
    deadline = wait.deadline_after(READINESS_BOUND_SECONDS)
    return ready if profiles.ready_check(worktree, ready, start_log, deadline)() else None


def signed_in_items(
    root: str, worktree: str, holder: str, profile: Dict[str, Any], commanded: List[Signing]
) -> List[Item]:
    start_log = os.path.join(holder, "start.log")
    taken = answered_before_start(worktree, profile, start_log)
    if taken is not None:
        early = "the ready check {} answers before the product starts, so its port is taken".format(taken)
        return [product_item(commanded, early)]
    hidden = suite.hidden_values(root, profile)
    prepare_log = os.path.join(holder, "prepare.log")
    unprepared = suite.prepare(profile, hidden, worktree, "feature", prepare_log)
    if unprepared is not None:
        failed = "{} in a worktree of HEAD".format(unprepared)
        return [product_item(commanded, with_detail(failed, last_logged_line(prepare_log, hidden)))]
    distinct = {command: index for index, _, command in reversed(commanded)}
    deadline = wait.deadline_after(READINESS_BOUND_SECONDS)
    _, _, results = profiles.while_started(
        worktree,
        profile,
        start_log,
        lambda: signed_in_by_command(root, profile, worktree, distinct),
        deadline,
    )
    if results is None:
        return [product_item(commanded, with_detail(unready_reason(deadline), last_logged_line(start_log, hidden)))]
    outcomes = [(name, results[command]) for _, name, command in commanded if command is not None]
    return [unsigned_item(name, outcome, hidden) for name, outcome in outcomes if outcome is None or outcome[0] != 0]


def unsigned_item(name: str, outcome: SignedIn, hidden: credentials.Secrets) -> Item:
    if outcome is None:
        return unfinished_item(name)
    code, line = outcome
    return failed_item(name, code, credentials.redacted(line, hidden))


def unready_reason(deadline: Optional[float]) -> str:
    if wait.has_passed(deadline):
        return "the product started from HEAD did not answer its ready check within {} seconds".format(
            READINESS_BOUND_SECONDS
        )
    return "the product started from HEAD never answered its ready check"


def signed_in_by_command(
    root: str, profile: Dict[str, Any], worktree: str, distinct: Dict[Optional[str], int]
) -> Dict[Optional[str], SignedIn]:
    return {command: bounded_sign_in(root, profile, worktree, index) for command, index in distinct.items()}


def bounded_sign_in(root: str, profile: Dict[str, Any], worktree: str, index: int) -> SignedIn:
    try:
        return credentials.signed_in(root, profile, index, worktree, {}, READINESS_BOUND_SECONDS)
    except subprocess.TimeoutExpired:
        return None


def unfinished_item(name: str) -> Item:
    unfinished = "Signing in to {} did not finish within {} seconds".format(name, READINESS_BOUND_SECONDS)
    return item(SIGN_IN_KIND, name, "{}; {}.".format(unfinished, SIGN_IN_FIX))


def failed_item(name: str, code: int, line: str) -> Item:
    exited = "Signing in to {} exited {}".format(name, code)
    question = "{}; {}.".format(with_detail(exited, line) if line else exited + " with no output", SIGN_IN_FIX)
    return item(SIGN_IN_KIND, name, question)


def readiness(arguments: List[str]) -> Outcome:
    options = readiness_parser().parse_args(arguments)
    root = require_root(options.repo)
    found = open_items(root, profile_path_option(options.profile))
    report = json.dumps({"ready": not found, "open": found})
    reasons = "\n".join("lighthouse readiness: open: {}".format(entry["question"]) for entry in found)
    return 0, report, reasons or None


def parsed_setting(setting: str) -> Tuple[str, str]:
    if "=" not in setting:
        raise Refusal("--set {} is not <fact>=<value>".format(setting))
    name, value = setting.split("=", 1)
    if not name:
        raise Refusal("--set {} names no fact".format(setting))
    return name, value


def parsed_value(text: str) -> Any:
    try:
        return json.loads(text, parse_float=exact_number)
    except ValueError:
        return text


def exact_number(text: str) -> float:
    number = float(text)
    if repr(number) != text:
        raise ValueError("{} would not survive as a number".format(text))
    return number


def needed_credential_names(root: str, path: Optional[str]) -> List[str]:
    profile = repository.load_profile(root, path)
    return credentials.credential_names(profile) if isinstance(profile, dict) else []


def credential_refusal(root: str, profile: Dict[str, Any], name: str) -> str:
    where = credentials.credentials_path(root, profile) or "the credentials file"
    return "{} is a credential name; credentials go in {}, never in an answer".format(name, where)


def answer(arguments: List[str]) -> Outcome:
    options = answer_parser().parse_args(arguments)
    root = require_root(options.repo)
    path = profile_path_option(options.profile)
    settings = [parsed_setting(setting) for setting in options.settings]
    secret_names = set(needed_credential_names(root, path))
    refused = next((name for name, _ in settings if name in secret_names), None)
    if refused is not None:
        raise Refusal(credential_refusal(root, repository.load_profile(root, path), refused))
    folder = repository.ensure_state_dir(root)
    if folder is None:
        raise Refusal("cannot create the state folder for {}".format(root))
    new_answers = {name: parsed_value(value) for name, value in settings}
    repository.write_answers(folder, {**repository.read_answers(root), **new_answers})
    return 0, json.dumps({"stored": list(new_answers)}), None

