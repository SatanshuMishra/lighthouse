import fnmatch
import json
import os
import posixpath
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Tuple, TypeVar, Union

from lighthouse_tool import credentials, noninteractive, process_tree, suite, wait
from lighthouse_tool import repo as repository
from lighthouse_tool.records import is_number, utc_now, write_atomically
from lighthouse_tool.repo import Parser, Refusal, checked_git, require_root

Outcome = Tuple[int, Optional[str], Optional[str]]
Problem = Dict[str, str]

PROFILE_PATH = ".lighthouse/profile.json"
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "profile_schema.json")
PUBLISH_MESSAGE = "chore(lighthouse): record the test profile"
UPGRADED_SUITE_KEYS = ("rerun", "isolated")
MEASURED_STEPS = ("setup", "build")
READY_POLL_SECONDS = 0.5
STOP_GRACE_SECONDS = 5
MEASURED_DIGITS = 3
RETIRED_SUITE_KEY = "timeout_minutes"
RETIRED_DETAIL = (
    "suite.timeout_minutes is retired because lighthouse puts no time limit on any step; "
    "remove the key (lighthouse:doctor removes it)"
)

UNREPORTED_RERUN_DETAIL = (
    "suite.rerun is set but suite.junit names no JUnit report, so lighthouse reruns the whole suite instead of "
    "the failing tests; lighthouse:doctor writes the report or clears suite.rerun"
)

SOURCE_NAMES = (
    "package.json",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements*.txt",
    "Pipfile",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Package.swift",
    "pubspec.yaml",
    "Makefile",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    "tox.ini",
    "pytest.ini",
    "noxfile.py",
    "playwright.config.*",
    "jest.config.*",
    "vitest.config.*",
    "cypress.config.*",
    "*.csproj",
    ".gitlab-ci.yml",
)
SOURCE_PATHS = (".claude-plugin/plugin.json",)
WORKFLOW_FOLDER = ".github/workflows"
WORKFLOW_SUFFIXES = (".yml", ".yaml")

SEGMENT_SEPARATORS = frozenset(["&&", "||", ";", ";;", "|", "|&", "&"])
GROUPING_TOKENS = frozenset(["(", ")", "((", "))"])
PIPELINE_SEPARATORS = frozenset(["|", "|&"])
AND_OR_OPERATORS = frozenset(["&&", "||"])
CASE_TERMINATORS = frozenset([";;", ";&", ";;&"])
CASE_ITEM_CLOSERS = frozenset([*CASE_TERMINATORS, "esac"])
LIST_SEPARATORS = frozenset([";", "&", *CASE_TERMINATORS])
CONTROL_OPERATORS = frozenset([*LIST_SEPARATORS, *AND_OR_OPERATORS, *PIPELINE_SEPARATORS, "(", ")"])
SHELL_OPERATORS = (
    ";;&", "&>>", "<<<", "<<-", "&&", "||", ";;", ";&", "|&", "&>", ">>", "<<", "<&", ">&", "<>", ">|",
    "(", ")", ";", "&", "|", "<", ">",
)
COMMAND_PREFIXES = frozenset(["!", "time", "then", "else", "elif", "do"])
GROUP_CLOSERS = {"{": "}", "if": "fi", "while": "done", "until": "done"}
LOOP_KEYWORDS = frozenset(["for", "select"])
PROCESS_SUBSTITUTIONS = ("<(", ">(")
ARITHMETIC_OPENER = "$(("
ARITHMETIC_CLOSER = "))"
BACKTICK_ESCAPES = re.compile(r"\\([`$\\])")
HERE_DOCUMENT_OPERATORS = ("<<<", "<<-", "<<")
HERE_STRING_OPERATOR = "<<<"
TAB_STRIPPING_OPERATOR = "<<-"
DELIMITER_QUOTING = re.compile(r"[\"'\\]")
LINE_CONTINUING_OPERATORS = ("&&", "||", "|&", "|")
UNQUOTED_BLANKS = " \t"
SUBSTITUTION_MARK = "\0{}\0"
SUBSTITUTION_PATTERN = re.compile("\0([0-9]+)\0")
SCOPE_OPENS = "scope opens"
SUBSTITUTION_OPENS = "substitution opens"
SCOPE_OPENERS = (SCOPE_OPENS, SUBSTITUTION_OPENS)
SCOPE_CLOSES = "scope closes"
PUNCTUATION = frozenset("();<>|&")
SHELL_BUILTINS = frozenset(
    [
        ":", ".", "[", "alias", "bg", "break", "cd", "command", "continue", "declare", "echo", "eval", "exec", "exit",
        "export", "false", "fc", "fg", "getopts", "hash", "jobs", "kill", "local", "newgrp", "printf", "pwd", "read",
        "readonly", "return", "set", "shift", "source", "test", "times", "trap", "true", "type", "typeset", "ulimit",
        "umask", "unalias", "unset", "wait",
    ]
)
LEADING_KEYWORDS = frozenset(["{", "!", "if", "then", "else", "elif", "while", "until", "do", "time"])
PROGRAMLESS_KEYWORDS = frozenset(["}", "fi", "done", "esac", "for", "case", "select", "function"])
LITERAL_DIRECTORY = re.compile(r"^[A-Za-z0-9_./-]+$")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
GLOB_MARKERS = ("*", "?", "[", "...")
SCRIPT_SUFFIXES = (".sh", ".py", ".js", ".mjs", ".ts", ".rb", ".pl")

InterpreterOptions = Tuple[frozenset, frozenset]


class ProfileRefusal(Refusal):
    def __init__(self, message: str, problems: List[Problem]) -> None:
        super().__init__(message)
        self.problems = problems

PYTHON_OPTIONS = (frozenset(["-W", "-X", "--check-hash-based-pycs"]), frozenset(["-m", "-c"]))
SHELL_OPTIONS = (frozenset(["-o", "-O", "--rcfile", "--init-file"]), frozenset(["-c"]))
NODE_OPTIONS = (
    frozenset(["-r", "--require", "--import", "--loader", "--experimental-loader", "--input-type", "-C", "--conditions", "--env-file"]),
    frozenset(["-e", "--eval", "-p", "--print"]),
)
RUBY_OPTIONS = (frozenset(["-r", "-I", "-E", "-C"]), frozenset(["-e"]))
PERL_OPTIONS = (frozenset(["-I", "-M", "-m"]), frozenset(["-e", "-E"]))

INTERPRETERS: Dict[str, InterpreterOptions] = {
    "sh": SHELL_OPTIONS,
    "bash": SHELL_OPTIONS,
    "zsh": SHELL_OPTIONS,
    "python": PYTHON_OPTIONS,
    "python3": PYTHON_OPTIONS,
    "node": NODE_OPTIONS,
    "ruby": RUBY_OPTIONS,
    "perl": PERL_OPTIONS,
}

PYTHON_PROGRAM = re.compile(r"^python(?:\d+(?:\.\d+)?)?$")
ENVIRONMENT_PYTHON = re.compile(r"^python(?:3(?:\.\d+)?)?$")
ENVIRONMENT_PIP = re.compile(r"^pip(?:3(?:\.\d+)?)?$")
PIP_REQUIREMENT = re.compile(r"^pip\s*(?:[<>=!~].*)?$", re.IGNORECASE)
BARE_PYTHONS = frozenset(["python", "python3"])
ACTIVATE_PROGRAMS = frozenset([".", "source"])
PIP_UPGRADE_LONG = "--upgrade"
PIP_UPGRADE_SHORT = "U"
PIP_GENERAL_VALUE_OPTIONS = frozenset(
    [
        "--python",
        "--log",
        "--log-file",
        "--local-log",
        "--keyring-provider",
        "--proxy",
        "--retries",
        "--resume-retries",
        "--timeout",
        "--exists-action",
        "--trusted-host",
        "--cert",
        "--client-cert",
        "--cache-dir",
        "--use-feature",
        "--use-deprecated",
    ]
)
PIP_INSTALL_VALUE_OPTIONS = PIP_GENERAL_VALUE_OPTIONS | frozenset(
    [
        "--requirement",
        "--constraint",
        "--editable",
        "--target",
        "--platform",
        "--python-version",
        "--implementation",
        "--abi",
        "--root",
        "--prefix",
        "--src",
        "--upgrade-strategy",
        "--config-settings",
        "--global-option",
        "--no-binary",
        "--only-binary",
        "--progress-bar",
        "--report",
        "--index-url",
        "--extra-index-url",
        "--find-links",
        "--group",
    ]
)
PIP_INSTALL_SHORT_VALUES = frozenset("rcetifC")
UPGRADE_DEPS_OPTION = "--upgrade-deps"
VENV_PROMPT_OPTION = "--prompt"
VENV_HELP_OPTIONS = frozenset(["-h", "--help"])
VENV_LONG_OPTIONS = (
    "--help",
    "--system-site-packages",
    "--symlinks",
    "--copies",
    "--clear",
    "--upgrade",
    "--without-pip",
    VENV_PROMPT_OPTION,
    UPGRADE_DEPS_OPTION,
    "--without-scm-ignore-files",
)
REPOSITORY_ROOT = "."
UNNAMED_FOLDER = "\0cd{}"
PREVIOUS_FOLDER = "-"
ENVIRONMENT_PROGRAMS = "bin"
ACTIVATE_SCRIPT = re.compile(r"^activate$")
PIP_DETAIL = (
    "{command} installs into the virtual environment {folder} with the pip its interpreter bundled, which can be too "
    "old to install the project under a Python version the project supports, such as pip 21.2.4 in Python 3.9.6, "
    "which refuses an editable install of a project with only pyproject.toml; upgrade pip in {folder} before the "
    "first install, such as {folder}/bin/python -m pip install --upgrade pip (lighthouse:doctor rewrites it)"
)

Environments = Mapping[str, bool]


class Folder(NamedTuple):
    anchor: str
    path: str


ROOT_FOLDER = Folder("", REPOSITORY_ROOT)


class Place(NamedTuple):
    environments: FrozenSet[str]
    folder: Folder


class Segment(NamedTuple):
    words: List[str]
    opens: Tuple[str, ...]
    closes: int
    runs: bool


class Command(NamedTuple):
    words: Tuple[str, ...]
    runs: bool


class Hidden(NamedTuple):
    text: str
    inner: Optional[str]


class HereDocument(NamedTuple):
    delimiter: str
    strips_tabs: bool


Events = Tuple[Union[str, Command], ...]


class EnvironmentWalk(NamedTuple):
    environments: Dict[str, bool]
    bundled: Tuple[str, ...]
    known: Tuple[Place, ...]


class PipInstall(NamedTuple):
    folder: str
    spelled: str
    arguments: List[str]


def check_parser() -> Parser:
    arguments = Parser(prog="lighthouse profile check", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--profile")
    return arguments


def publish_parser() -> Parser:
    arguments = Parser(prog="lighthouse profile publish", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--feature", required=True)
    arguments.add_argument("--profile")
    return arguments


def measure_parser() -> Parser:
    arguments = Parser(prog="lighthouse profile measure", add_help=False)
    arguments.add_argument("--repo", required=True)
    arguments.add_argument("--profile")
    return arguments


def run(argv: List[str]) -> Outcome:
    action = argv[1] if len(argv) > 1 else None
    handlers: Dict[str, Callable[[List[str]], Outcome]] = {
        "check": check_command,
        "publish": publish_command,
        "measure": measure_command,
    }
    if action not in handlers:
        reason = "no action given" if action is None else "unknown action {}".format(action)
        return (
            2,
            json.dumps({"error": reason, "actions": sorted(handlers)}),
            "lighthouse profile: {}; usage: lighthouse profile check|publish|measure --repo <repo>".format(reason),
        )
    try:
        return handlers[action](argv[2:])
    except ProfileRefusal as refusal:
        printed = {"error": str(refusal), "problems": refusal.problems}
        return 2, json.dumps(printed), "lighthouse profile {}: {}".format(action, refusal)
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse profile {}: {}".format(action, refusal)


def check_command(args: List[str]) -> Outcome:
    options = check_parser().parse_args(args)
    root = require_root(options.repo)
    profile_path = os.path.abspath(options.profile) if options.profile else None
    problems = check_profile(root, profile_path)
    upgrades = check_upgrades(root, profile_path)
    if not problems:
        return 0, json.dumps({"ok": True, "problems": [], "upgrades": upgrades}), None
    reasons = ["lighthouse profile check: {}: {}".format(item["kind"], item["detail"]) for item in problems]
    return 1, json.dumps({"ok": False, "problems": problems, "upgrades": upgrades}), "\n".join(reasons)


def problem(kind: str, detail: str) -> Problem:
    return {"kind": kind, "detail": detail}


def upgrade(field: str) -> Problem:
    return {"field": field, "detail": "{} is not set, and lighthouse:doctor writes it".format(field)}


def unreported_rerun_upgrade() -> Problem:
    return {"field": "suite.junit", "detail": UNREPORTED_RERUN_DETAIL}


def reruns_without_a_report(suite_section: Dict[str, Any]) -> bool:
    rerun = suite_section.get("rerun")
    return isinstance(rerun, str) and bool(rerun.strip()) and suite.junit_reports({"suite": suite_section}) is None


def check_upgrades(repo: str, path: Optional[str] = None) -> List[Problem]:
    profile = repository.load_profile(repo, path)
    suite = section(profile, "suite")
    if not suite:
        return []
    missing = [upgrade("suite." + key) for key in UPGRADED_SUITE_KEYS if key not in suite]
    report = [unreported_rerun_upgrade()] if reruns_without_a_report(suite) else []
    measured = [] if "measured" in profile else [upgrade("measured")]
    return [*missing, *report, *measured]


def load_schema() -> Dict[str, Any]:
    with open(SCHEMA_PATH, encoding="utf-8") as schema_file:
        return json.load(schema_file)


def check_profile(repo: str, path: Optional[str] = None) -> List[Problem]:
    root = repository.toplevel(repo) or os.path.realpath(repo)
    profile_path = path or os.path.join(root, PROFILE_PATH)
    if not os.path.isfile(profile_path):
        return [problem("missing", "{} does not exist".format(profile_path))]
    try:
        with open(profile_path, encoding="utf-8") as profile_file:
            profile = json.load(profile_file)
    except ValueError as error:
        return [problem("malformed", "{} is not valid JSON: {}".format(profile_path, error))]
    except OSError as error:
        return [problem("malformed", "{} cannot be read: {}".format(profile_path, error))]
    return profile_problems(root, profile)


def profile_problems(root: str, profile: Any) -> List[Problem]:
    schema = load_schema()
    if not isinstance(profile, dict):
        return [problem("schema", "the profile must be a JSON object")]
    version = profile.get("version")
    if not (is_integer(version) and version == schema["version"]):
        return [problem("version", "version is {}, and this lighthouse reads version {}".format(json.dumps(version), schema["version"]))]
    retired = retired_problems(profile)
    current = without_retired(profile)
    return [
        *retired,
        *schema_problems(current, schema["profile"], ""),
        *path_problems(root, profile),
        *command_problems(root, profile),
        *pip_problems(profile),
        *rerun_problems(profile),
        *unrecorded_problems(root, profile),
    ]


def checked_before_writing(target: str, root: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    problems = profile_problems(root, profile)
    if problems:
        named = "; ".join("{}: {}".format(item["kind"], item["detail"]) for item in problems)
        raise ProfileRefusal(
            "refusing to write {}: the profile fails the profile checks, so nothing was written: {}".format(target, named),
            problems,
        )
    return profile


def retired_problems(profile: Dict[str, Any]) -> List[Problem]:
    suite_section = profile.get("suite")
    held = isinstance(suite_section, dict) and RETIRED_SUITE_KEY in suite_section
    return [problem("retired", RETIRED_DETAIL)] if held else []


def without_retired(profile: Dict[str, Any]) -> Dict[str, Any]:
    suite_section = profile.get("suite")
    if not isinstance(suite_section, dict) or RETIRED_SUITE_KEY not in suite_section:
        return profile
    kept = {key: value for key, value in suite_section.items() if key != RETIRED_SUITE_KEY}
    return {**profile, "suite": kept}


def rerun_problems(profile: Dict[str, Any]) -> List[Problem]:
    rerun = section(profile, "suite").get("rerun")
    quoted = suite.quoted_placeholders(rerun) if isinstance(rerun, str) else []
    if not quoted:
        return []
    detail = "suite.rerun puts {} inside quotes; leave each placeholder an unquoted word, because lighthouse quotes every value itself"
    return [problem("rerun", detail.format(", ".join(quoted)))]


def is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


TYPE_TESTS: Dict[str, Callable[[Any], bool]] = {
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "integer": is_integer,
    "number": is_number,
    "null": lambda value: value is None,
    "object": lambda value: isinstance(value, dict),
    "map": lambda value: isinstance(value, dict),
    "list": lambda value: isinstance(value, list),
    "any": lambda value: True,
}


def key_path(where: str, key: str) -> str:
    return "{}.{}".format(where, key) if where else key


def schema_problems(value: Any, node: Dict[str, Any], where: str) -> List[Problem]:
    types = node["type"] if isinstance(node["type"], list) else [node["type"]]
    if not any(TYPE_TESTS[name](value) for name in types):
        return [problem("schema", "{} must be {}".format(where or "the profile", " or ".join(types)))]
    if "enum" in node and value not in node["enum"]:
        allowed = ", ".join(json.dumps(item) for item in node["enum"])
        return [problem("schema", "{} is {}, and must be one of {}".format(where, json.dumps(value), allowed))]
    if "minimum" in node and is_number(value) and value < node["minimum"]:
        return [problem("schema", "{} is {}, and must be at least {}".format(where, value, node["minimum"]))]
    if isinstance(value, list) and "items" in node:
        return [
            found
            for index, item in enumerate(value)
            for found in schema_problems(item, node["items"], "{}[{}]".format(where, index))
        ]
    if isinstance(value, dict) and "values" in node:
        return [
            found
            for name, item in value.items()
            for found in schema_problems(item, node["values"], key_path(where, name))
        ]
    if isinstance(value, dict) and ("required" in node or "optional" in node):
        return object_problems(value, node, where)
    return []


def object_problems(value: Dict[str, Any], node: Dict[str, Any], where: str) -> List[Problem]:
    required = node.get("required", {})
    optional = node.get("optional", {})
    known = {**required, **optional}
    missing = [
        problem("schema", "{} is required and missing".format(key_path(where, key)))
        for key in required
        if key not in value
    ]
    unknown = [
        problem("schema", "{} is not a key the profile schema defines".format(key_path(where, key)))
        for key in value
        if key not in known
    ]
    nested = [
        found
        for key, child in known.items()
        if key in value
        for found in schema_problems(value[key], child, key_path(where, key))
    ]
    return [*missing, *unknown, *nested]


def section(container: Any, key: str) -> Dict[str, Any]:
    value = container.get(key) if isinstance(container, dict) else None
    return value if isinstance(value, dict) else {}


def strings(value: Any) -> List[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def surfaces(profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    value = profile.get("surfaces")
    return [surface for surface in value if isinstance(surface, dict)] if isinstance(value, list) else []


def unique(items: List[str]) -> List[str]:
    return list(dict.fromkeys(items))


def recorded_paths(profile: Dict[str, Any]) -> List[str]:
    surface_paths = [path for surface in surfaces(profile) for path in strings(surface.get("paths"))]
    return unique([*strings(profile.get("sources")), *surface_paths])


def recorded_commands(profile: Dict[str, Any]) -> List[str]:
    commands = [
        section(profile, "setup").get("command"),
        section(profile, "suite").get("command"),
        section(profile, "build").get("command"),
        section(profile, "start").get("command"),
        *[section(surface, "sign_in").get("command") for surface in surfaces(profile)],
    ]
    return unique([command for command in commands if isinstance(command, str)])


def inside_repository(path: str) -> bool:
    normal = posixpath.normpath(path)
    return bool(path) and not posixpath.isabs(normal) and normal != ".." and not normal.startswith("../")


def path_problems(root: str, profile: Dict[str, Any]) -> List[Problem]:
    faults = [(path, path_fault(root, path)) for path in recorded_paths(profile)]
    return [problem("path", "{} {}".format(path, fault)) for path, fault in faults if fault]


def path_fault(root: str, path: str) -> Optional[str]:
    if not inside_repository(path):
        return "is not a repository-relative path"
    if not os.path.exists(os.path.join(root, path)):
        return "does not exist in the repository"
    return None


def command_problems(root: str, profile: Dict[str, Any]) -> List[Problem]:
    after_setup = setup_environments(profile)
    faults = [
        (command, command_fault(root, command, environments_before(profile, command, after_setup)))
        for command in recorded_commands(profile)
    ]
    return [
        problem("command", "{} does not resolve: {}".format(command, fault))
        for command, fault in faults
        if fault
    ]


def tokens_of(command: str) -> List[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def is_redirection(token: str) -> bool:
    return bool(token) and set(token) <= set("<>&|") and ("<" in token or ">" in token)


def segments_of(tokens: List[str]) -> List[List[str]]:
    segments: List[List[str]] = [[]]
    skip_next = False
    for token in tokens:
        if skip_next:
            skip_next = False
        elif token in SEGMENT_SEPARATORS:
            segments = [*segments, []]
        elif is_redirection(token):
            skip_next = True
        elif token not in GROUPING_TOKENS:
            segments = [*segments[:-1], [*segments[-1], token]]
    return [segment for segment in segments if segment]


def shell_segments(command: str) -> List[Segment]:
    return flattened(shell_events(command))


def shell_events(command: str) -> Events:
    hidden, substitutions = substitutions_hidden(command)
    tokens = [piece for token in shell_tokens(hidden) for piece in operator_pieces(token)]
    events = shell_list(tokens, 0, frozenset())[0]
    return tuple(expanded for event in events for expanded in substituted(event, substitutions))


def shell_tokens(command: str) -> List[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def substituted(event: Union[str, Command], substitutions: Tuple[Hidden, ...]) -> Events:
    if isinstance(event, str):
        return (event,)
    run_first = tuple(
        inner_event
        for word in event.words
        for number in SUBSTITUTION_PATTERN.findall(word)
        if substitutions[int(number)].inner is not None
        for inner_event in own_shell(shell_events(substitutions[int(number)].inner or ""), SUBSTITUTION_OPENS)
    )
    words = tuple(restored(word, substitutions) for word in event.words)
    return (*(run_first if event.runs else defined(run_first)), event._replace(words=words))


def substitutions_hidden(command: str) -> Tuple[str, Tuple[Hidden, ...]]:
    kept = ""
    substitutions: Tuple[Hidden, ...] = ()
    here_documents: Tuple[HereDocument, ...] = ()
    quote = ""
    index = 0
    while index < len(command):
        character = command[index]
        end = substitution_end(command, index) if quote != "'" else None
        if end is not None:
            kept += SUBSTITUTION_MARK.format(len(substitutions))
            substitutions = (*substitutions, substitution(command[index:end]))
            index = end
            continue
        if not quote and character == "#" and starts_word(kept):
            index = line_end(command, index)
            continue
        if not quote and character == "\n":
            kept += " " if kept.rstrip(UNQUOTED_BLANKS).endswith(LINE_CONTINUING_OPERATORS) else " ; "
            index, here_documents = here_documents_skipped(command, index + 1, here_documents), ()
            continue
        operator = next((name for name in HERE_DOCUMENT_OPERATORS if command.startswith(name, index)), None)
        if not quote and operator is not None:
            if operator != HERE_STRING_OPERATOR:
                document = here_document(command, index + len(operator), operator == TAB_STRIPPING_OPERATOR)
                here_documents = (*here_documents, document)
            kept += operator
            index += len(operator)
            continue
        literal = command[index + 1 : index + 2] if character == "\\" and quote != "'" else ""
        if literal == "\n":
            index += 2
            continue
        if literal in PUNCTUATION or (quote and character in PUNCTUATION):
            kept += SUBSTITUTION_MARK.format(len(substitutions))
            substitutions = (*substitutions, Hidden(literal or character, None))
            index += 2 if literal else 1
            continue
        if literal:
            kept += command[index : index + 2]
            index += 2
            continue
        if character in "'\"" and quote in ("", character):
            quote = "" if quote else character
        kept += character
        index += 1
    return kept, substitutions


def substitution(text: str) -> Hidden:
    if text.startswith("`"):
        return Hidden(text, BACKTICK_ESCAPES.sub(r"\1", text[1:-1]))
    if text.startswith(ARITHMETIC_OPENER) and text.endswith(ARITHMETIC_CLOSER):
        return Hidden(text, None)
    return Hidden(text, text[2:-1])


def starts_word(kept: str) -> bool:
    return not kept or kept[-1] in UNQUOTED_BLANKS or kept[-1] in PUNCTUATION


def line_end(command: str, index: int) -> int:
    end = command.find("\n", index)
    return len(command) if end < 0 else end


def here_document(command: str, index: int, strips_tabs: bool) -> HereDocument:
    start = index
    while start < len(command) and command[start] in UNQUOTED_BLANKS:
        start += 1
    end = start
    while end < len(command) and not command[end].isspace() and command[end] not in PUNCTUATION:
        end += 1
    return HereDocument(DELIMITER_QUOTING.sub("", command[start:end]), strips_tabs)


def here_documents_skipped(command: str, index: int, documents: Tuple[HereDocument, ...]) -> int:
    for document in documents:
        while index < len(command):
            end = line_end(command, index)
            line = command[index:end]
            index = end + 1
            if (line.lstrip("\t") if document.strips_tabs else line) == document.delimiter:
                break
    return min(index, len(command))


def substitution_end(command: str, index: int) -> Optional[int]:
    opener = command[index : index + 2]
    if opener == "$(" or opener in PROCESS_SUBSTITUTIONS:
        close = matching_close(command, index + 1)
        return close + 1 if close is not None else None
    if command[index] == "`":
        close = command.find("`", index + 1)
        while close > 0 and command[close - 1] == "\\":
            close = command.find("`", close + 1)
        return close + 1 if close > 0 else None
    return None


def matching_close(command: str, opening: int) -> Optional[int]:
    depth = 0
    quote = ""
    index = opening
    while index < len(command):
        character = command[index]
        if quote == "'":
            quote = "" if character == "'" else quote
        elif character == "\\":
            index += 1
        elif character in "'\"" and quote in ("", character):
            quote = "" if quote else character
        elif not quote and character in "()":
            depth += 1 if character == "(" else -1
            if depth == 0:
                return index
        index += 1
    return None


def restored(token: str, substitutions: Tuple[Hidden, ...]) -> str:
    return SUBSTITUTION_PATTERN.sub(lambda found: substitutions[int(found.group(1))].text, token)


def operator_pieces(token: str) -> List[str]:
    if not token:
        return []
    if not set(token) <= PUNCTUATION:
        return [token]
    operator = next(candidate for candidate in SHELL_OPERATORS if token.startswith(candidate))
    return [operator, *operator_pieces(token[len(operator) :])]


def flattened(events: Events) -> List[Segment]:
    segments: Tuple[Segment, ...] = ()
    pending: Tuple[str, ...] = ()
    for event in events:
        if event in SCOPE_OPENERS:
            pending = (*pending, str(event))
        elif isinstance(event, Command):
            segments, pending = (*segments, Segment(list(event.words), pending, 0, event.runs)), ()
        elif pending:
            pending = pending[:-1]
        else:
            last = segments[-1]
            segments = (*segments[:-1], last._replace(closes=last.closes + 1))
    return list(segments)


def own_shell(events: Events, opener: str = SCOPE_OPENS) -> Events:
    return (opener, *events, SCOPE_CLOSES)


def defined(events: Events) -> Events:
    return tuple(event._replace(runs=False) if isinstance(event, Command) else event for event in events)


def shell_list(tokens: List[str], index: int, closers: FrozenSet[str]) -> Tuple[Events, int]:
    events: Events = ()
    while index < len(tokens) and tokens[index] not in closers:
        if tokens[index] in LIST_SEPARATORS:
            index += 1
            continue
        and_or, after = shell_and_or(tokens, index, closers)
        backgrounded = after < len(tokens) and tokens[after] == "&"
        events = (*events, *(own_shell(and_or) if backgrounded else and_or))
        index = after if after > index else after + 1
    return events, index


def shell_and_or(tokens: List[str], index: int, closers: FrozenSet[str]) -> Tuple[Events, int]:
    events, index = shell_pipeline(tokens, index, closers)
    while index < len(tokens) and tokens[index] in AND_OR_OPERATORS:
        following, index = shell_pipeline(tokens, index + 1, closers)
        events = (*events, *following)
    return events, index


def shell_pipeline(tokens: List[str], index: int, closers: FrozenSet[str]) -> Tuple[Events, int]:
    first, index = shell_command(tokens, index, closers)
    elements = (first,)
    while index < len(tokens) and tokens[index] in PIPELINE_SEPARATORS:
        following, index = shell_command(tokens, index + 1, closers)
        elements = (*elements, following)
    if len(elements) == 1:
        return first, index
    return tuple(event for element in elements for event in own_shell(element)), index


def shell_command(tokens: List[str], index: int, closers: FrozenSet[str]) -> Tuple[Events, int]:
    word = tokens[index] if index < len(tokens) else ""
    if word in closers or word in LIST_SEPARATORS:
        return (), index
    if word in COMMAND_PREFIXES:
        return shell_command(tokens, index + 1, closers)
    if word == "(":
        inner, index = shell_list(tokens, index + 1, frozenset([")"]))
        return own_shell(inner), after_redirections(tokens, skipped(tokens, index, ")"))
    if word in GROUP_CLOSERS:
        inner, index = shell_list(tokens, index + 1, frozenset([GROUP_CLOSERS[word]]))
        return inner, after_redirections(tokens, skipped(tokens, index, GROUP_CLOSERS[word]))
    if word in LOOP_KEYWORDS:
        inner, index = shell_list(tokens, past(tokens, index, "do"), frozenset(["done"]))
        return inner, after_redirections(tokens, skipped(tokens, index, "done"))
    if word == "case":
        return shell_case(tokens, past(tokens, index, "in"))
    if word == "function":
        name_end = index + 2
        body_start = name_end + 2 if tokens[name_end : name_end + 2] == ["(", ")"] else name_end
        body, index = shell_command(tokens, past_separators(tokens, body_start), closers)
        return own_shell(defined(body)), index
    return shell_simple(tokens, index, closers)


def shell_simple(tokens: List[str], index: int, closers: FrozenSet[str]) -> Tuple[Events, int]:
    words: Tuple[str, ...] = ()
    while index < len(tokens) and tokens[index] not in CONTROL_OPERATORS:
        if is_redirection(tokens[index]):
            index += 2
            continue
        words, index = (*words, tokens[index]), index + 1
    if len(words) == 1 and tokens[index : index + 2] == ["(", ")"]:
        body, index = shell_command(tokens, past_separators(tokens, index + 2), closers)
        return own_shell(defined(body)), index
    return ((Command(words, True),) if words else ()), index


def shell_case(tokens: List[str], index: int) -> Tuple[Events, int]:
    events: Events = ()
    while index < len(tokens) and tokens[index] != "esac":
        if tokens[index] in CASE_TERMINATORS or tokens[index] in LIST_SEPARATORS:
            index += 1
            continue
        body, index = shell_list(tokens, past(tokens, index, ")"), CASE_ITEM_CLOSERS)
        events = (*events, *body)
    return events, after_redirections(tokens, skipped(tokens, index, "esac"))


def past_separators(tokens: List[str], index: int) -> int:
    while index < len(tokens) and tokens[index] in LIST_SEPARATORS:
        index += 1
    return index


def past(tokens: List[str], index: int, word: str) -> int:
    return tokens.index(word, index) + 1 if word in tokens[index:] else len(tokens)


def skipped(tokens: List[str], index: int, word: str) -> int:
    return index + 1 if index < len(tokens) and tokens[index] == word else index


def after_redirections(tokens: List[str], index: int) -> int:
    while index < len(tokens) and is_redirection(tokens[index]):
        index += 2
    return index


def setup_command(profile: Dict[str, Any]) -> Optional[str]:
    command = section(profile, "setup").get("command")
    return command if isinstance(command, str) else None


def setup_environments(profile: Dict[str, Any]) -> Dict[str, bool]:
    command = setup_command(profile)
    environments = walked(command, {}).environments if command is not None else {}
    return {folder: upgraded for folder, upgraded in environments.items() if not is_unnamed(folder)}


def is_unnamed(folder: str) -> bool:
    return folder.startswith(UNNAMED_FOLDER.format(""))


def environments_before(profile: Dict[str, Any], command: str, after_setup: Environments) -> Environments:
    return {} if command == setup_command(profile) else after_setup


def pip_problems(profile: Dict[str, Any]) -> List[Problem]:
    after_setup = setup_environments(profile)
    walks = [
        (command, walked(command, environments_before(profile, command, after_setup)))
        for command in recorded_commands(profile)
    ]
    return [
        problem("pip", PIP_DETAIL.format(command=command, folder=walk.bundled[0]))
        for command, walk in walks
        if walk.bundled
    ]


def walked(command: str, environments: Environments) -> EnvironmentWalk:
    try:
        segments = shell_segments(command)
    except ValueError:
        return EnvironmentWalk(dict(environments), (), ())
    return environment_walk(segments, environments)


def environment_walk(segments: List[Segment], environments: Environments) -> EnvironmentWalk:
    current = dict(environments)
    bundled: Tuple[str, ...] = ()
    known: Tuple[Place, ...] = ()
    activated: Optional[PipInstall] = None
    here = ROOT_FOLDER
    enclosing: Tuple[Tuple[Folder, Optional[PipInstall]], ...] = ()
    for position, segment in enumerate(segments):
        enclosing = (*enclosing, *[(here, activated)] * len(segment.opens))
        known = (*known, Place(frozenset(current), here))
        words = program_words(segment.words) if segment.runs else []
        program, arguments = (words[0], words[1:]) if words else ("", [])
        if program == "cd":
            here = folder_entered(here, arguments, position)
        elif program:
            current = {**current, **created_environments(program, arguments, here)}
            activated = activated_environment(program, arguments, here) or activated
            install = pip_install(program, arguments, activated, here)
            if install is not None and install.folder in current:
                if upgrades_pip(install.arguments):
                    current = {**current, install.folder: True}
                elif not current[install.folder]:
                    bundled = (*bundled, install.spelled)
        if segment.closes:
            kept = len(enclosing) - min(segment.closes, len(enclosing))
            here, activated = enclosing[kept] if kept < len(enclosing) else (here, activated)
            enclosing = enclosing[:kept]
    return EnvironmentWalk(current, bundled, known)


def located(here: Folder, path: str) -> str:
    joined = posixpath.normpath(posixpath.join(here.path, path))
    return joined if posixpath.isabs(joined) or not here.anchor else posixpath.join(here.anchor, joined)


def folder_entered(here: Folder, arguments: List[str], position: int) -> Folder:
    if len(arguments) != 1 or arguments[0] == PREVIOUS_FOLDER or not LITERAL_DIRECTORY.match(arguments[0]):
        return Folder(UNNAMED_FOLDER.format(position), REPOSITORY_ROOT)
    target = arguments[0]
    if posixpath.isabs(target):
        return Folder("", posixpath.normpath(target))
    return Folder(here.anchor, posixpath.normpath(posixpath.join(here.path, target)))


def created_environments(program: str, arguments: List[str], here: Folder) -> Dict[str, bool]:
    if not PYTHON_PROGRAM.match(posixpath.basename(program)):
        return {}
    module = python_module(arguments)
    if not module or module[0] != "venv":
        return {}
    options = [venv_option(option) for option in module[1:]]
    if VENV_HELP_OPTIONS.intersection(options):
        return {}
    upgraded = UPGRADE_DEPS_OPTION in options
    return {located(here, folder): upgraded for folder in venv_folders(options)}


def venv_option(word: str) -> str:
    if not word.startswith("--") or word == "--" or "=" in word:
        return word
    matches = [name for name in VENV_LONG_OPTIONS if name.startswith(word)]
    return word if word in matches or len(matches) != 1 else matches[0]


def venv_folders(options: List[str]) -> List[str]:
    folders: List[str] = []
    index = 0
    while index < len(options):
        option = options[index]
        if option == "--":
            return [*folders, *options[index + 1 :]]
        if not option.startswith("-"):
            folders = [*folders, option]
        index += 2 if option == VENV_PROMPT_OPTION else 1
    return folders


def environment_folder(path: str, name_pattern: "re.Pattern") -> Optional[str]:
    programs, name = posixpath.split(path)
    folder, holder = posixpath.split(programs)
    if not folder or holder != ENVIRONMENT_PROGRAMS or not name_pattern.match(name):
        return None
    return folder


def activated_environment(program: str, arguments: List[str], here: Folder) -> Optional[PipInstall]:
    if program not in ACTIVATE_PROGRAMS or not arguments:
        return None
    folder = environment_folder(arguments[0], ACTIVATE_SCRIPT)
    return PipInstall(located(here, folder), folder, []) if folder is not None else None


def pip_install(
    program: str, arguments: List[str], activated: Optional[PipInstall], here: Folder
) -> Optional[PipInstall]:
    if "/" in program:
        return environment_pip_install(program, arguments, here)
    if activated is None:
        return None
    if ENVIRONMENT_PIP.match(program):
        pip_arguments: Optional[List[str]] = arguments
    elif program in BARE_PYTHONS:
        pip_arguments = pip_module_arguments(arguments)
    else:
        pip_arguments = None
    install = install_arguments(pip_arguments)
    return activated._replace(arguments=install) if install is not None else None


def environment_pip_install(program: str, arguments: List[str], here: Folder) -> Optional[PipInstall]:
    pip_folder = environment_folder(program, ENVIRONMENT_PIP)
    python_folder = environment_folder(program, ENVIRONMENT_PYTHON)
    if pip_folder is not None:
        folder, install = pip_folder, install_arguments(arguments)
    elif python_folder is not None:
        folder, install = python_folder, install_arguments(pip_module_arguments(arguments))
    else:
        return None
    return PipInstall(located(here, folder), folder, install) if install is not None else None


def pip_module_arguments(arguments: List[str]) -> Optional[List[str]]:
    module = python_module(arguments)
    return module[1:] if module and module[0] == "pip" else None


def install_arguments(pip_arguments: Optional[List[str]]) -> Optional[List[str]]:
    index = 0
    while pip_arguments is not None and index < len(pip_arguments):
        argument = pip_arguments[index]
        if not argument.startswith("-"):
            return pip_arguments[index + 1 :] if argument == "install" else None
        index += option_width(argument, PIP_GENERAL_VALUE_OPTIONS, frozenset())
    return None


def option_width(argument: str, long_values: FrozenSet[str], short_values: FrozenSet[str]) -> int:
    if argument.startswith("--"):
        return 2 if argument in long_values else 1
    letters = short_letters(argument, short_values)
    return 2 if letters and letters[-1] in short_values and letters == argument[1:] else 1


def short_letters(argument: str, short_values: FrozenSet[str]) -> str:
    letters = argument[1:]
    cut = next((position for position, letter in enumerate(letters) if letter in short_values), None)
    return letters if cut is None else letters[: cut + 1]


def upgrades_pip(arguments: List[str]) -> bool:
    upgrading = False
    operands: List[str] = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            operands = [*operands, *arguments[index + 1 :]]
            break
        if not argument.startswith("-") or argument == "-":
            operands = [*operands, argument]
            index += 1
            continue
        flags = short_letters(argument, PIP_INSTALL_SHORT_VALUES) if not argument.startswith("--") else ""
        upgrading = upgrading or argument == PIP_UPGRADE_LONG or PIP_UPGRADE_SHORT in flags
        index += option_width(argument, PIP_INSTALL_VALUE_OPTIONS, PIP_INSTALL_SHORT_VALUES)
    return upgrading and any(PIP_REQUIREMENT.match(operand) for operand in operands)


def python_module(arguments: List[str]) -> Optional[List[str]]:
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "-m":
            return arguments[index + 1 :] if index + 1 < len(arguments) else None
        if argument.startswith("-m") and not argument.startswith("--"):
            return [argument[2:], *arguments[index + 1 :]]
        if not argument.startswith("-"):
            return None
        index += 2 if argument in PYTHON_OPTIONS[0] else 1
    return None


def command_fault(root: str, command: str, environments: Optional[Environments] = None) -> Optional[str]:
    try:
        scoped = shell_segments(command)
    except ValueError as error:
        return "it cannot be parsed: {}".format(error)
    segments = [segment.words for segment in scoped]
    known = (
        environment_walk(scoped, environments).known
        if environments is not None
        else (Place(frozenset(), ROOT_FOLDER),) * len(segments)
    )
    if not any(program_words(words) for words in segments):
        return "it names no program"
    folders: Optional[List[str]] = [root]
    enclosing: Tuple[Tuple[str, Optional[List[str]]], ...] = ()
    for segment, here in zip(scoped, known):
        enclosing = (*enclosing, *((opener, folders) for opener in segment.opens))
        words = program_words(segment.words)
        fault = segment_fault(folders, words[0], words[1:], here) if words and folders is not None else None
        if fault:
            return fault
        if words and words[0] == "cd" and folders is not None:
            folders = folders_after_cd(root, folders, words[1:])
        kept = len(enclosing) - min(segment.closes, len(enclosing))
        folders = folders_after_scopes(folders, enclosing[kept:])
        enclosing = enclosing[:kept]
    return None


def folders_after_scopes(
    folders: Optional[List[str]], ended: Tuple[Tuple[str, Optional[List[str]]], ...]
) -> Optional[List[str]]:
    substitutions = [before for opener, before in ended if opener == SUBSTITUTION_OPENS]
    return substitutions[0] if substitutions else folders


def program_words(segment: List[str]) -> List[str]:
    start = 0
    while start < len(segment) and (ASSIGNMENT.match(segment[start]) or segment[start] in LEADING_KEYWORDS):
        start += 1
    words = segment[start:]
    return [] if words and words[0] in PROGRAMLESS_KEYWORDS else words


def folders_after_cd(root: str, folders: List[str], arguments: List[str]) -> Optional[List[str]]:
    if len(arguments) != 1 or not LITERAL_DIRECTORY.match(arguments[0]):
        return None
    target = arguments[0]
    entered = [os.path.normpath(os.path.join(folder, target)) for folder in folders]
    return unique([*folders, *[folder for folder in entered if is_within(root, folder)]])


def is_within(root: str, folder: str) -> bool:
    return os.path.commonpath([root, folder]) == root


def exists_in_any(folders: List[str], path: str) -> bool:
    return any(os.path.exists(os.path.join(folder, path)) for folder in folders)


def segment_fault(
    folders: List[str], program: str, arguments: List[str], place: Place = Place(frozenset(), ROOT_FOLDER)
) -> Optional[str]:
    if not program_resolves(folders, program, place):
        return "program {} is not a shell builtin, not on PATH and not an existing path".format(program)
    options = INTERPRETERS.get(posixpath.basename(program))
    script = script_argument(arguments, options) if options else None
    if script is not None and looks_like_script(script) and not exists_in_any(folders, script):
        return "script {} does not exist in the repository".format(script)
    return None


def program_resolves(folders: List[str], program: str, place: Place = Place(frozenset(), ROOT_FOLDER)) -> bool:
    if "/" in program:
        return exists_in_any(folders, program) or in_environment_programs(program, place)
    return program in SHELL_BUILTINS or shutil.which(program) is not None or exists_in_any(folders, program)


def in_environment_programs(program: str, place: Place) -> bool:
    programs = located(place.folder, posixpath.dirname(program))
    return any(programs == posixpath.join(folder, ENVIRONMENT_PROGRAMS) for folder in place.environments)


def script_argument(arguments: List[str], options: InterpreterOptions) -> Optional[str]:
    value_options, scriptless_options = options
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            return arguments[index + 1] if index + 1 < len(arguments) else None
        if argument == "-":
            return None
        if not argument.startswith("-"):
            return argument
        if argument.startswith("--"):
            name = argument.split("=", 1)[0]
            if name in scriptless_options:
                return None
            index += 2 if name in value_options and "=" not in argument else 1
            continue
        consumed = short_options_consumed(argument, value_options, scriptless_options)
        if consumed is None:
            return None
        index += consumed
    return None


def short_options_consumed(argument: str, value_options: frozenset, scriptless_options: frozenset) -> Optional[int]:
    letters = argument[1:]
    for position, letter in enumerate(letters):
        flag = "-" + letter
        if flag in scriptless_options:
            return None
        if flag in value_options:
            return 2 if position == len(letters) - 1 else 1
    return 1


def looks_like_script(argument: str) -> bool:
    if any(marker in argument for marker in GLOB_MARKERS):
        return False
    return argument.endswith(SCRIPT_SUFFIXES) or "/" in argument


def tracked_files(root: str) -> List[str]:
    code, stdout, _ = repository.git(root, ["ls-files", "-z"])
    if code != 0:
        return []
    return [path for path in stdout.split("\0") if path and not path.startswith(".lighthouse/")]


def is_source(path: str) -> bool:
    name = posixpath.basename(path)
    return (
        any(fnmatch.fnmatchcase(name, pattern) for pattern in SOURCE_NAMES)
        or path in SOURCE_PATHS
        or (posixpath.dirname(path) == WORKFLOW_FOLDER and path.endswith(WORKFLOW_SUFFIXES))
    )


def unrecorded_problems(root: str, profile: Dict[str, Any]) -> List[Problem]:
    recorded = {posixpath.normpath(path) for path in strings(profile.get("sources"))}
    return [
        problem("unrecorded", "{} is a manifest, CI or test configuration the profile's sources do not list".format(path))
        for path in tracked_files(root)
        if is_source(path) and posixpath.normpath(path) not in recorded
    ]


def fold_answers(profile: Dict[str, Any], answers: Dict[str, Any]) -> Dict[str, Any]:
    facts = profile.get("facts")
    if not isinstance(facts, dict):
        return dict(profile)
    folded = {
        name: {**fact, "value": answers[name], "confirmed": True} if name in answers and isinstance(fact, dict) else fact
        for name, fact in facts.items()
    }
    return {**profile, "facts": folded}


def publish_command(args: List[str]) -> Outcome:
    options = publish_parser().parse_args(args)
    root = require_root(options.repo)
    profile = repository.load_profile(root, os.path.abspath(options.profile) if options.profile else None)
    if not isinstance(profile, dict):
        raise Refusal("there is no readable profile at {}".format(options.profile or os.path.join(root, PROFILE_PATH)))
    folded = fold_answers(profile, repository.read_answers(root))
    commit = repository.resolve_branch(root, options.feature)
    if commit is None:
        raise Refusal("branch {} does not exist locally or on origin".format(options.feature))
    return 0, json.dumps(publish(root, options.feature, commit, folded)), None


def publish(root: str, feature: str, commit: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    holder = tempfile.mkdtemp(prefix="lighthouse-publish-")
    worktree = os.path.join(holder, "feature")
    try:
        checked_git(root, ["worktree", "add", "--quiet", "--detach", worktree, commit])
        return commit_profile(root, worktree, feature, commit, profile)
    finally:
        repository.git(root, ["worktree", "remove", "--force", worktree])
        repository.git(root, ["worktree", "prune"])
        shutil.rmtree(holder, ignore_errors=True)


def commit_profile(root: str, worktree: str, feature: str, commit: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    target = os.path.join(worktree, PROFILE_PATH)
    linked = [path for path in (os.path.dirname(target), target) if os.path.islink(path)]
    if linked:
        raise Refusal(
            "{} on {} is a symbolic link, so lighthouse will not write through it".format(
                os.path.relpath(linked[0], worktree), feature
            )
        )
    checked_before_writing("{} on {}".format(PROFILE_PATH, feature), worktree, profile)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(descriptor, "w", encoding="utf-8") as profile_file:
        profile_file.write(json.dumps(profile, indent=2) + "\n")
    if not checked_git(worktree, ["status", "--porcelain", "--", PROFILE_PATH]).strip():
        return {"committed": False}
    has_origin = repository.has_origin(root)
    holders = [] if has_origin else branch_holders(root, feature)
    if holders:
        raise Refusal(
            "{} is checked out in {} and there is no origin to push to, so lighthouse will not move it".format(
                feature, ", ".join(holders)
            )
        )
    checked_git(worktree, ["add", "--force", "--", PROFILE_PATH])
    checked_git(worktree, ["commit", "--quiet", "-m", PUBLISH_MESSAGE, "--", PROFILE_PATH])
    published = checked_git(worktree, ["rev-parse", "HEAD"]).strip()
    if has_origin:
        checked_git(worktree, ["push", "--quiet", "origin", "HEAD:refs/heads/" + feature])
    else:
        checked_git(root, ["update-ref", "refs/heads/" + feature, published, commit])
    return {"committed": True, "commit": published}


def branch_holders(root: str, feature: str) -> List[str]:
    listing = checked_git(root, ["worktree", "list", "--porcelain"])
    blocks = [block.splitlines() for block in listing.strip().split("\n\n") if block.strip()]
    wanted = "branch refs/heads/" + feature
    return [
        block[0][len("worktree "):]
        for block in blocks
        if block and block[0].startswith("worktree ") and wanted in block
    ]


def measure_command(args: List[str]) -> Outcome:
    options = measure_parser().parse_args(args)
    root = require_root(options.repo)
    profile_path = os.path.abspath(options.profile) if options.profile else os.path.join(root, PROFILE_PATH)
    profile = repository.load_profile(root, profile_path)
    if not isinstance(profile, dict):
        raise Refusal("there is no readable profile at {}".format(profile_path))
    if suite.step_command(profile, "suite") is None:
        raise Refusal("the profile records no suite command")
    written_paths = (profile_path,) if options.profile else (os.path.dirname(profile_path), profile_path)
    linked = [path for path in written_paths if os.path.islink(path)]
    if linked:
        raise Refusal("{} is a symbolic link, so lighthouse will not write through it".format(linked[0]))
    unmeasured = {key: value for key, value in profile.items() if key != "measured"}
    holder = tempfile.mkdtemp(prefix="lighthouse-measure-")
    try:
        measured, available = measure(root, unmeasured, holder)
    finally:
        shutil.rmtree(holder, ignore_errors=True)
    written = checked_before_writing(
        profile_path, root, {**with_availability(profile, available), "measured": measured}
    )
    write_atomically(profile_path, json.dumps(written, indent=2) + "\n")
    reported = {
        item["name"]: item["available"]
        for item in surfaces(written)
        if isinstance(item.get("name"), str) and isinstance(item.get("available"), bool)
    }
    return 0, json.dumps({"measured": measured, "available": reported}), None


def with_availability(profile: Dict[str, Any], available: Dict[str, bool]) -> Dict[str, Any]:
    listed = profile.get("surfaces")
    if not isinstance(listed, list):
        return dict(profile)
    marked = [
        {**item, "available": available[item["name"]]} if isinstance(item, dict) and item.get("name") in available else item
        for item in listed
    ]
    return {**profile, "surfaces": marked}


def rounded(seconds: Optional[float]) -> Optional[float]:
    return None if seconds is None else round(seconds, MEASURED_DIGITS)


def timed_step(
    root: str, step: str, command: str, log_path: str, profile: Dict[str, Any], hidden: credentials.Secrets
) -> Tuple[Optional[int], float]:
    started = time.monotonic()
    outcome = suite.run_step(step, command, root, "feature", log_path, profile, hidden)
    return outcome.exit, round(time.monotonic() - started, MEASURED_DIGITS)


def reach_command(item: Dict[str, Any]) -> Optional[str]:
    reach = item.get("reach")
    return reach if isinstance(reach, str) and reach.strip() and isinstance(item.get("name"), str) else None


def measure(root: str, profile: Dict[str, Any], holder: str) -> Tuple[Dict[str, Any], Dict[str, bool]]:
    hidden = suite.hidden_values(root, profile)
    log_path = os.path.join(holder, "measure.log")
    preparation = {
        step: timed_step(root, step, command, log_path, profile, hidden)[1]
        for step, command in ((step, suite.step_command(profile, step)) for step in MEASURED_STEPS)
        if command is not None
    }
    start_seconds, ready, _ = while_started(root, profile, os.path.join(holder, "start.log"), lambda: None)
    reached = {
        item["name"]: timed_step(root, "reach", command, log_path, profile, hidden)
        for item, command in ((item, reach_command(item)) for item in surfaces(profile))
        if command is not None
    }
    measured = {
        "commit": checked_git(root, ["rev-parse", "HEAD"]).strip(),
        "measured_at": utc_now(),
        "setup_seconds": preparation.get("setup"),
        "build_seconds": preparation.get("build"),
        "start_seconds": start_seconds,
        "ready": ready,
        "drivers": {name: {"seconds": seconds, "exit": code} for name, (code, seconds) in reached.items()},
    }
    return measured, {name: code == 0 for name, (code, _) in reached.items()}


def ready_check(root: str, ready: str, start_log: str, deadline: Optional[float] = None) -> wait.Check:
    text = ready.strip()
    if wait.requestable(text):
        url = wait.checked_url(text)
        return lambda: wait.url_answers(url)
    if command_fault(root, ready) is None:
        command = "cd {} && {}".format(shlex.quote(root), ready)
        return lambda: wait.check_passes(command, wait.seconds_left(deadline))
    return lambda: wait.log_holds(start_log, ready)


Acted = TypeVar("Acted")


def while_started(
    root: str,
    profile: Dict[str, Any],
    start_log: str,
    action: Callable[[], Acted],
    deadline: Optional[float] = None,
) -> Tuple[Optional[float], Optional[bool], Optional[Acted]]:
    command = suite.step_command(profile, "start")
    ready = section(profile, "start").get("ready")
    if command is None or not isinstance(ready, str):
        return None, None, action()
    check = ready_check(root, ready, start_log, deadline)
    with open(start_log, "wb") as output, ExitStack() as owning:
        try:
            process = owning.enter_context(
                process_tree.started(
                    ["/bin/sh", "-c", command],
                    STOP_GRACE_SECONDS,
                    cwd=root,
                    env={**noninteractive.environment(os.environ), "LIGHTHOUSE_BUILD": "feature"},
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                )
            )
        except OSError:
            return None, False, None
        passed, seconds = wait.wait_until(
            check, READY_POLL_SECONDS, lambda: process_tree.has_exited(process) or wait.has_passed(deadline)
        )
        if not passed:
            return None, False, None
        return rounded(seconds), True, action()
