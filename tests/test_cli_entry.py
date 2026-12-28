"""The command-line entry point itself: version, help, usage errors and where output goes."""
import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import unittest
from unittest import mock

from blood_doctor import __version__, cli

from .cli_support import run, run_json
from .support import REPO, fixture_path


class VersionAndHelpTest(unittest.TestCase):
    def test_the_bare_version_flag_prints_the_version(self):
        code, out, err = run(["--version"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"blood-doctor {__version__}\n")

    def test_version_is_only_a_flag_of_the_command_itself(self):
        code, _, err = run(["check", "--version"])
        self.assertEqual(code, 2)
        self.assertIn("usage", err)

    def test_help_exits_zero_and_names_every_command(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = cli.main(["--help"], stdout=io.StringIO(), stderr=io.StringIO())
        self.assertEqual(code, 0)
        for word in ("check", "diff", "gate", "explain"):
            self.assertIn(word, printed.getvalue())

    def test_running_as_a_module_exits_with_the_command_status(self):
        for args, expected in ((["explain", "type_mismatch"], 0), (["explain", "no_such_code"], 1), (["gate"], 2)):
            with self.subTest(args=args):
                with mock.patch.object(sys, "argv", ["blood-doctor", *args]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as caught:
                        runpy.run_module("blood_doctor", run_name="__main__")
                self.assertEqual(caught.exception.code, expected)


class UsageTest(unittest.TestCase):
    def assert_usage(self, args, *mentioned):
        code, out, err = run(args)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage:", err)
        for word in mentioned:
            self.assertIn(word, err)
        return err

    def test_a_command_is_required(self):
        self.assert_usage([], "COMMAND")

    def test_an_unknown_command_is_refused(self):
        self.assert_usage(["inspect"], "COMMAND")

    def test_the_timeout_must_be_a_positive_number_of_seconds(self):
        for value in ("0", "-5", "soon", "nan", "inf"):
            with self.subTest(value=value):
                self.assert_usage(["check", "--timeout", value], "--timeout")

    def test_diff_prints_json_or_text_but_not_both(self):
        before, after = str(fixture_path("before.json")), str(fixture_path("after.json"))
        # `--json` is among the arguments, so the usage error itself is reported as JSON.
        code, out = run_json(["diff", "--before", before, "--after", after, "--json", "--text"])
        self.assertEqual((code, out["error"]["code"]), (2, "usage"))
        self.assertIn("--text", out["error"]["message"])

    def test_saved_reports_cannot_be_combined_with_paths_for_blood(self):
        before, after = str(fixture_path("before.json")), str(fixture_path("after.json"))
        self.assert_usage(["diff", "--before", before, "--after", after, "src/a.blood"], "PATH")
        code, out = run_json(["diff", "--after", after, "--json", "--", "--all-errors"])
        self.assertEqual((code, out["error"]["code"]), (2, "usage"))

    def test_a_usage_error_with_json_is_still_a_json_error(self):
        code, out = run_json(["check", "--input", "-", "src/a.blood", "--json"], stdin='{"ok": true}')
        self.assertEqual((code, out["error"]["code"], out["ok"]), (2, "usage", False))


class OutputHandlingTest(unittest.TestCase):
    class Pipe(io.StringIO):
        def write(self, text):
            raise BrokenPipeError

    def test_a_reader_that_has_gone_away_does_not_cause_a_traceback(self):
        code = cli.main(["explain", "type_mismatch"], stdout=self.Pipe(), stderr=io.StringIO())
        self.assertEqual(code, 2)

    class Stream:
        def __init__(self, encoding, fails=False):
            self.encoding, self.fails, self.reconfigured = encoding, fails, None

        def reconfigure(self, **options):
            if self.fails:
                raise ValueError("cannot reconfigure")
            self.reconfigured = options

    def test_a_stream_in_a_narrower_encoding_is_switched_to_utf8(self):
        for spelling in ("ascii", "US-ASCII", "cp1252"):
            with self.subTest(encoding=spelling):
                stream = self.Stream(spelling)
                self.assertEqual(cli._utf8(stream).reconfigured, {"encoding": "utf-8"})

    def test_a_stream_already_in_utf8_or_without_an_encoding_is_left_alone(self):
        self.assertIsNone(cli._utf8(self.Stream("UTF-8")).reconfigured)
        self.assertIsNone(cli._utf8(self.Stream("utf-8")).reconfigured)
        self.assertEqual(cli._utf8(io.StringIO()).getvalue(), "")

    def test_a_stream_that_cannot_be_reconfigured_keeps_its_encoding(self):
        self.assertIsNone(cli._utf8(self.Stream("ascii", fails=True)).reconfigured)

    def test_without_an_argument_list_the_real_one_is_used(self):
        with mock.patch.object(sys, "argv", ["blood-doctor", "explain", "type_mismatch"]):
            self.assertEqual(cli.main(stdout=io.StringIO(), stderr=io.StringIO()), 0)

    def test_a_narrow_output_encoding_does_not_lose_characters_in_a_real_process(self):
        # Force the interpreter to give the tool an ASCII stdout, as a minimal locale would.
        env = {**os.environ, "PYTHONIOENCODING": "ascii"}
        env.pop("BLOOD_DOCTOR_STATE_DIR", None)
        proc = subprocess.run(
            [sys.executable, "-m", "blood_doctor", "check", "--input", os.path.relpath(fixture_path("mixed.json"), REPO)],
            cwd=REPO, env=env, capture_output=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("—".encode("utf-8"), proc.stdout)
        self.assertNotIn(b"\\u2014", proc.stdout)


    def test_a_usage_error_is_json_too_when_json_was_asked_for(self):
        for args in (["check", "--json", "--nope"], ["check", "--json", "--timeout", "soon"], ["diff", "--json", "--text", "--before", "a", "--after", "b"]):
            with self.subTest(args=args):
                code, out, err = run(args)
                self.assertEqual((code, err), (2, ""))
                error = json.loads(out)
                self.assertEqual(error["ok"], False)
                self.assertEqual(error["error"]["code"], "usage")
                self.assertIn("usage: blood-doctor", error["error"]["usage"])

    def test_a_usage_error_without_json_stays_on_stderr(self):
        code, out, err = run(["check", "--nope"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage: blood-doctor", err)

    def test_an_interpreter_that_is_too_old_is_told_so_plainly(self):
        import shutil

        candidates = ["/usr/bin/python3", shutil.which("python3.10"), shutil.which("python3.9")]
        old = next((path for path in candidates if path and _version_of(path) < (3, 11)), None)
        if old is None:
            self.skipTest("no Python older than 3.11 is installed on this machine")
        proc = subprocess.run(
            [old, "-m", "blood_doctor", "--version"],
            cwd=REPO, env={"PYTHONPATH": str(REPO), "PATH": os.environ.get("PATH", "")},
            capture_output=True, text=True, timeout=60,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("needs Python 3.11 or newer", proc.stderr)
        self.assertNotIn("ImportError", proc.stderr)


def _version_of(interpreter):
    proc = subprocess.run([interpreter, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"], capture_output=True, text=True, timeout=60)
    try:
        return tuple(int(part) for part in proc.stdout.split())
    except ValueError:
        return (0, 0)


if __name__ == "__main__":
    unittest.main()
