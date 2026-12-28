"""Running blood itself (blood_doctor.runner), against small stand-in programs."""
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from blood_doctor import runner
from blood_doctor.failure import ToolError


class Scratch(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="blood-doctor-runner-"))

    def program(self, source):
        """An executable stand-in for blood that runs `source`."""
        path = self.dir / "blood"
        path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(source), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)


class FindBloodTest(Scratch):
    def test_a_path_must_be_an_executable_file(self):
        for path in (str(self.dir), str(self.dir / "missing")):
            with self.subTest(path=path):
                with self.assertRaises(ToolError) as caught:
                    runner.find_blood(path)
                self.assertEqual(caught.exception.code, "blood_not_found")
                self.assertIn("blood-lang.org", caught.exception.message)

    def test_a_name_is_looked_up_on_the_path(self):
        program = self.program("raise SystemExit(0)\n")
        with mock.patch.dict(os.environ, {"PATH": f"{self.dir}{os.pathsep}{os.environ.get('PATH', '')}"}):
            self.assertEqual(runner.find_blood("blood"), program)

    def test_the_environment_names_the_binary_when_no_flag_does(self):
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_BLOOD": str(self.dir / "from-env")}):
            with self.assertRaises(ToolError) as caught:
                runner.find_blood()
        self.assertIn("from-env", caught.exception.message)


class RunBloodCheckTest(Scratch):
    def read(self, program, cwd=None):
        with mock.patch.object(os, "getcwd", return_value=cwd or str(self.dir)):
            return runner.run_blood_check(program, [], [], timeout=30)

    def test_the_report_on_stdout_is_returned_as_printed(self):
        program = self.program("import sys\nsys.stdout.write('{\"ok\": true, \"diagnostics\": []}')\nraise SystemExit(1)\n")
        self.assertEqual(self.read(program), '{"ok": true, "diagnostics": []}')

    def test_output_that_is_not_json_is_reported_with_what_was_printed(self):
        program = self.program("import sys\nsys.stdout.write('panicked in the driver')\nraise SystemExit(1)\n")
        with self.assertRaises(ToolError) as caught:
            self.read(program)
        self.assertEqual(caught.exception.code, "blood_bad_output")
        self.assertIn("panicked in the driver", caught.exception.message)

    def test_no_output_at_all_is_said_so(self):
        program = self.program("raise SystemExit(2)\n")
        with self.assertRaises(ToolError) as caught:
            self.read(program)
        self.assertEqual(caught.exception.code, "blood_bad_output")
        self.assertIn("no output at all", caught.exception.message)

    def test_a_crash_is_reported_with_its_signal_and_stderr(self):
        program = self.program("import os, signal, sys\nsys.stderr.write('fatal runtime error\\n')\nos.kill(os.getpid(), signal.SIGKILL)\n")
        with self.assertRaises(ToolError) as caught:
            self.read(program)
        self.assertEqual(caught.exception.code, "blood_failed")
        self.assertIn("signal 9", caught.exception.message)
        self.assertIn("fatal runtime error", caught.exception.message)

    def test_an_exit_status_blood_does_not_document_is_a_crash_even_with_output(self):
        program = self.program("import sys\nsys.stdout.write('partial {')\nraise SystemExit(3)\n")
        with self.assertRaises(ToolError) as caught:
            self.read(program)
        self.assertEqual(caught.exception.code, "blood_failed")
        self.assertIn("status 3", caught.exception.message)

    def test_a_program_that_cannot_be_started_is_reported(self):
        locked = self.dir / "locked"
        locked.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
        locked.chmod(0o700)
        with self.assertRaises(ToolError) as caught:
            self.read(str(locked))
        self.assertEqual(caught.exception.code, "blood_failed")
        self.assertIn("could not run", caught.exception.message)

    def test_a_hanging_program_is_stopped_at_the_timeout(self):
        program = self.program("import time\ntime.sleep(30)\n")
        with self.assertRaises(ToolError) as caught:
            runner.run_blood_check(program, [], [], timeout=0.2)
        self.assertEqual(caught.exception.code, "blood_timeout")
        self.assertIn("0.2 seconds", caught.exception.message)


class VersionTest(Scratch):
    def test_the_version_is_what_blood_prints(self):
        program = self.program("print('blood 0.0.25 (store vintage #abc)')\n")
        self.assertEqual(runner.blood_version(program, 30), "blood 0.0.25 (store vintage #abc)")

    def test_a_binary_that_cannot_be_asked_gives_no_version(self):
        self.assertIsNone(runner.blood_version(str(self.dir / "missing"), 30))
        self.assertIsNone(runner.blood_version(self.program("raise SystemExit(0)\n"), 30))


if __name__ == "__main__":
    unittest.main()
