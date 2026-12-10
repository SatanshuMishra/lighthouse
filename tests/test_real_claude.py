import json
import os
import re
import secrets
import subprocess
import sys
import unittest

from lighthouse_tool import trial
from tests import real_claude, scratch

VERSION = re.compile(r"\d+\.\d+\.\d+")
MISSING_PATH = os.pathsep.join(["/usr/bin", "/bin"])
REQUEST = "Reply only OK."
CI_VARIABLE = "CI"
EXTRA_VARIABLE = "LIGHTHOUSE_REAL_CLAUDE_EXTRA"


def without_ci():
    return {name: value for name, value in os.environ.items() if name != CI_VARIABLE}


class RealClaudeSupportTest(unittest.TestCase):
    def test_the_claude_lookup_leaves_out_plugin_cache_folders(self):
        config = scratch.temporary_folder(self, "lh-config-")
        cached = os.path.join(config, "plugins", "cache", "market", "demo", "1.0.0", "bin")
        os.makedirs(cached)
        ordinary = scratch.temporary_folder(self, "lh-ordinary-")
        real_claude.write_wrapper(cached, sys.executable)
        real_claude.write_wrapper(ordinary, sys.executable)
        environ = {"CLAUDE_CONFIG_DIR": config, "PATH": os.pathsep.join([cached, ordinary])}
        self.assertEqual(real_claude.installed_claude(environ), os.path.join(ordinary, "claude"))

    def test_claude_program_is_the_installed_cli(self):
        found = real_claude.require_claude()
        cache = os.path.join(trial.config_folder(os.environ), trial.PLUGIN_CACHE)
        self.assertFalse(trial.inside(cache, found), "{} lies inside the plugin cache {}".format(found, cache))
        completed = subprocess.run([found, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, VERSION)

    def test_a_real_claude_test_skips_when_ci_is_set(self):
        with self.assertRaises(unittest.SkipTest):
            real_claude.require_claude({**os.environ, CI_VARIABLE: "true"})

    def test_a_real_claude_test_fails_when_claude_is_missing(self):
        environ = {**without_ci(), "PATH": MISSING_PATH}
        try:
            real_claude.require_claude(environ)
        except unittest.SkipTest as skipped:
            self.fail("require_claude skipped with CI unset: {}".format(skipped))
        except AssertionError as missing:
            self.assertIn("claude", str(missing))
            return
        self.fail("require_claude returned although claude is missing")

    def test_a_real_claude_test_skips_when_ci_is_set_and_claude_is_missing(self):
        with self.assertRaises(unittest.SkipTest):
            real_claude.require_claude({**without_ci(), CI_VARIABLE: "true", "PATH": MISSING_PATH})

    def test_the_recording_wrapper_passes_everything_on_unchanged(self):
        target = real_claude.require_claude()
        wrapper = real_claude.write_wrapper(scratch.temporary_folder(self, "lh-wrapper-"), target)
        working = scratch.temporary_folder(self, "lh-working-")
        extra = secrets.token_hex(8)
        env = {**scratch.base_environment(), EXTRA_VARIABLE: extra}
        process = subprocess.Popen(
            [os.path.join(wrapper, "claude"), "--version"],
            cwd=working,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, _ = process.communicate()
        direct = subprocess.run([target, "--version"], cwd=working, env=env, stdin=subprocess.DEVNULL, capture_output=True)
        self.assertEqual(process.returncode, direct.returncode)
        self.assertEqual(stdout, direct.stdout)
        records = real_claude.calls(wrapper)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["argv"], ["--version"])
        self.assertEqual(os.path.realpath(record["cwd"]), working)
        self.assertEqual(record["pid"], process.pid)
        self.assertEqual(record["env"].get(EXTRA_VARIABLE), extra)
        self.assertIs(record["stdin_null"], True)
        self.assertIn(os.path.basename(working), record["siblings"])

    def test_a_failed_check_on_recorded_calls_never_prints_the_recorded_environment(self):
        folder = scratch.temporary_folder(self, "lh-wrapper-")
        wrapper = real_claude.write_wrapper(folder, os.path.join(folder, "absent"))
        canary = secrets.token_hex(16)
        subprocess.run(
            [os.path.join(wrapper, "claude")],
            cwd=scratch.temporary_folder(self, "lh-working-"),
            env={**scratch.base_environment(), EXTRA_VARIABLE: canary},
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        records = real_claude.calls(wrapper)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["env"].get(EXTRA_VARIABLE), canary)
        checks = {
            "equal to no calls": lambda: self.assertEqual(records, []),
            "variable absent": lambda: self.assertNotIn(EXTRA_VARIABLE, records[0]["env"]),
            "environment equal": lambda: self.assertEqual(records[0]["env"], {}),
        }
        for name, check in checks.items():
            with self.subTest(check=name):
                with self.assertRaises(AssertionError) as failed:
                    check()
                self.assertFalse(canary in str(failed.exception), "the failure message printed the recorded environment")

    def test_the_signed_in_environment_answers_from_sonnet_only(self):
        wrapper = real_claude.write_wrapper(scratch.temporary_folder(self, "lh-wrapper-"), real_claude.require_claude())
        env = real_claude.signed_in_environment(wrapper, scratch.temporary_folder(self, "lh-store-"))
        code, stdout, stderr = real_claude.call(
            ["-p", REQUEST, "--model", "opus", "--effort", "low", "--output-format", "json"],
            env,
            scratch.temporary_folder(self, "lh-caller-"),
        )
        self.assertEqual(code, 0, stderr)
        reply = json.loads(stdout)
        self.assertIsInstance(reply.get("session_id"), str)
        self.assertEqual(sorted(reply.get("modelUsage", {})), [real_claude.SONNET])

    def test_the_signed_out_environment_gets_a_reply_without_structured_output(self):
        wrapper = real_claude.write_wrapper(scratch.temporary_folder(self, "lh-wrapper-"), real_claude.require_claude())
        env = real_claude.signed_out_environment(
            wrapper, scratch.temporary_folder(self, "lh-store-"), scratch.make_home(self)
        )
        code, stdout, stderr = real_claude.call(
            ["-p", REQUEST, "--model", "sonnet", "--effort", "low", "--output-format", "json"],
            env,
            scratch.temporary_folder(self, "lh-caller-"),
        )
        self.assertNotEqual(code, 0, stderr)
        reply = json.loads(stdout)
        self.assertIsInstance(reply.get("session_id"), str)
        self.assertIs(reply.get("is_error"), True)
        self.assertFalse("structured_output" in reply, "the signed-out reply carries structured_output")


if __name__ == "__main__":
    unittest.main()
