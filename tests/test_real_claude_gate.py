import ast
import glob
import os
import unittest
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


if __name__ == "__main__":
    unittest.main()
