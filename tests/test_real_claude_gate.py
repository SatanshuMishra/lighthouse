import ast
import glob
import os
import unittest
from typing import FrozenSet, Optional
from typing import List

from tests import scratch

TESTS = os.path.join(scratch.ROOT, "tests")
PROGRAM = "claude"
SCRIPT_START = "#!"
CONSTANT_MARK = "CLAUDE"


def _source_tree(path: str) -> ast.Module:
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=path)


def _is_program_name(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value == PROGRAM


def _calls_given_the_program_name(tree: ast.Module) -> List[int]:
    return sorted(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and any(_is_program_name(argument) for argument in [*node.args, *(keyword.value for keyword in node.keywords)])
    )


def _assigned_names(statement: ast.stmt) -> List[str]:
    if isinstance(statement, ast.Assign):
        return [target.id for target in statement.targets if isinstance(target, ast.Name)]
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
        return [statement.target.id]
    return []


def _is_script_text(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(SCRIPT_START)


def _module_scripts_standing_in(tree: ast.Module) -> List[int]:
    return sorted(
        statement.lineno
        for statement in tree.body
        if isinstance(statement, (ast.Assign, ast.AnnAssign))
        and any(CONSTANT_MARK in name for name in _assigned_names(statement))
        and _is_script_text(statement.value)
    )


def scripted_claudes(path: str) -> List[str]:
    tree = _source_tree(path)
    relative = os.path.relpath(path, scratch.ROOT)
    calls = ["{}:{} passes the literal {} to a call".format(relative, line, PROGRAM) for line in _calls_given_the_program_name(tree)]
    scripts = ["{}:{} holds a module-level claude script".format(relative, line) for line in _module_scripts_standing_in(tree)]
    return calls + scripts


README = os.path.join(scratch.ROOT, "README.md")
TESTS_HEADING = "## Tests"
RELEASE_GATE = (
    "Tests that start claude run the installed Claude Code CLI, signed in on this Mac.",
    "They skip when CI is set and fail when claude is missing.",
    "Run them before each release with python3 -m unittest discover tests.",
)
SUPPORT_MODULES = ("real_claude.py", "test_real_claude_gate.py")
CREATING_CALLS = frozenset(
    {
        "open", "symlink", "link", "copy", "copy2", "copyfile", "copytree", "move", "rename", "replace",
        "write_text", "write_bytes", "symlink_to", "hardlink_to", "touch",
    }
)
READING_MODES = frozenset("rbt")
SUPPORT_NAME = "real_claude"
SCENARIO_REPOSITORY = "feature_repo"
BLOCKED_FLAG = "missing_feature"


def _names_the_program(node: ast.AST, tainted: FrozenSet[str]) -> bool:
    return any(
        _is_program_name(inner) or (isinstance(inner, ast.Name) and inner.id in tainted) for inner in ast.walk(node)
    )


def _program_bound_names(tree: ast.Module) -> FrozenSet[str]:
    bindings = [
        (name, statement.value)
        for statement in ast.walk(tree)
        if isinstance(statement, (ast.Assign, ast.AnnAssign)) and statement.value is not None
        for name in _assigned_names(statement)
    ]
    tainted: FrozenSet[str] = frozenset()
    while True:
        grown = frozenset(name for name, value in bindings if _names_the_program(value, tainted))
        if grown == tainted:
            return tainted
        tainted = grown


def _called_name(call: ast.Call) -> str:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _open_mode(call: ast.Call) -> Optional[ast.AST]:
    given = [keyword.value for keyword in call.keywords if keyword.arg in ("mode", "flags")]
    return given[0] if given else (call.args[1] if len(call.args) > 1 else None)


def _only_reads(call: ast.Call) -> bool:
    if _called_name(call) != "open":
        return False
    mode = _open_mode(call)
    if mode is None:
        return True
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) <= READING_MODES


def _creation_parts(call: ast.Call) -> List[ast.AST]:
    receiver = [call.func.value] if isinstance(call.func, ast.Attribute) else []
    return [*receiver, *call.args, *(keyword.value for keyword in call.keywords)]


def _calls_creating_the_program(tree: ast.Module) -> List[int]:
    tainted = _program_bound_names(tree)
    return sorted(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and _called_name(node) in CREATING_CALLS
        and not _only_reads(node)
        and any(_names_the_program(part, tainted) for part in _creation_parts(node))
    )


def programs_created(path: str) -> List[str]:
    tree = _source_tree(path)
    relative = os.path.relpath(path, scratch.ROOT)
    created = [
        "{}:{} creates a file or link named {}".format(relative, line, PROGRAM)
        for line in _calls_creating_the_program(tree)
    ]
    scripts = ["{}:{} holds a module-level claude script".format(relative, line) for line in _module_scripts_standing_in(tree)]
    return created + scripts


def _builds_the_blocked_repository(call: ast.Call) -> bool:
    flags = [keyword.value for keyword in call.keywords if keyword.arg == BLOCKED_FLAG] + call.args[:1]
    receiver = call.func.value if isinstance(call.func, ast.Attribute) else None
    from_support = isinstance(receiver, ast.Name) and receiver.id == SUPPORT_NAME
    return from_support and _called_name(call) == SCENARIO_REPOSITORY and any(
        not (isinstance(flag, ast.Constant) and not flag.value) for flag in flags
    )


def blocked_scenarios_built(path: str) -> List[str]:
    relative = os.path.relpath(path, scratch.ROOT)
    return [
        "{}:{} builds the blocked scenario outside real_claude.blocked_launch".format(relative, node.lineno)
        for node in ast.walk(_source_tree(path))
        if isinstance(node, ast.Call) and _builds_the_blocked_repository(node)
    ]


def test_modules() -> List[str]:
    return sorted(
        path
        for path in glob.glob(os.path.join(TESTS, "**", "*.py"), recursive=True)
        if os.path.relpath(path, TESTS) not in SUPPORT_MODULES
    )


def tests_section(text: str) -> str:
    start = text.index("\n" + TESTS_HEADING + "\n")
    following = text.find("\n## ", start + 1)
    return text[start:] if following == -1 else text[start:following]


class RealClaudeGateTest(unittest.TestCase):
    def test_accept_tests_start_no_scripted_claude(self):
        modules = [os.path.join(TESTS, "accept_support.py"), *sorted(glob.glob(os.path.join(TESTS, "test_accept_*.py")))]
        self.assertGreater(len(modules), 1, modules)

        found = [finding for module in modules for finding in scripted_claudes(module)]

        self.assertEqual(found, [])

    def test_trial_tests_start_no_scripted_claude(self):
        found = scripted_claudes(os.path.join(TESTS, "test_trial.py"))

        self.assertEqual(found, [])

    def test_run_record_tests_start_no_scripted_claude(self):
        modules = [os.path.join(TESTS, "test_run_record.py"), os.path.join(TESTS, "test_metrics_queries.py")]

        found = [finding for module in modules for finding in scripted_claudes(module)]

        self.assertEqual(found, [])

    def test_launch_tests_start_no_scripted_claude(self):
        modules = [os.path.join(TESTS, "test_launch.py"), os.path.join(TESTS, "test_k3_verdict.py")]

        found = [finding for module in modules for finding in scripted_claudes(module)]

        self.assertEqual(found, [])

    def test_harness_tests_start_no_scripted_claude(self):
        found = scripted_claudes(os.path.join(TESTS, "test_e2e_harness_spend.py"))

        self.assertEqual(found, [])

    def test_no_test_module_starts_a_scripted_claude(self):
        modules = test_modules()
        self.assertIn(os.path.join(TESTS, "test_launch.py"), modules)

        found = [finding for module in modules for finding in programs_created(module)]

        self.assertEqual(found, [])

    def test_no_test_module_launches_the_blocked_scenario_outside_its_memo(self):
        modules = test_modules()
        self.assertIn(os.path.join(TESTS, "test_launch_real.py"), modules)

        found = [finding for module in modules for finding in blocked_scenarios_built(module)]

        self.assertEqual(found, [])

    def test_readme_states_the_real_claude_release_gate(self):
        section = " ".join(tests_section(scratch.read_text(README)).split())

        missing = [sentence for sentence in RELEASE_GATE if sentence not in section]

        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
