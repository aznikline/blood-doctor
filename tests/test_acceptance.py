"""The acceptance criteria from the project brief, run against the real command line."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from .support import REPO

FIELDS = ("file", "line", "col", "code", "message")


class AcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = tempfile.TemporaryDirectory(prefix="blood-doctor-acceptance-")

    @classmethod
    def tearDownClass(cls):
        cls.state.cleanup()

    def doctor(self, *args, stdin=None):
        """Run `python -m blood_doctor` from the repository root, with an isolated baseline store."""
        env = {key: value for key, value in os.environ.items() if not key.startswith("BLOOD_DOCTOR_")}
        env["BLOOD_DOCTOR_STATE_DIR"] = self.state.name
        return subprocess.run(
            [sys.executable, "-m", "blood_doctor", *args],
            cwd=REPO,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=60,
        )

    def test_check_reads_a_saved_report_and_structures_every_diagnostic(self):
        proc = self.doctor("check", "--input", "fixtures/mixed.json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(proc.stdout)  # exactly the command the brief gives, with no `--json`
        self.assertIs(report["ok"], False)
        self.assertEqual(len(report["diagnostics"]), 4)
        for diag in report["diagnostics"]:
            for field in FIELDS:
                self.assertIn(field, diag)
                self.assertIsNotNone(diag[field], f"{field} is missing from {diag}")
            self.assertIsInstance(diag["line"], int)
            self.assertIsInstance(diag["col"], int)
        self.assertEqual(
            report["summary"]["by_code"],
            {"service_wiring": 1, "type_mismatch": 1, "unhandled_failure": 1, "use_after_move": 1},
        )
        self.assertEqual(report["summary"]["unparsed"], 0)
        self.assertEqual(sum(1 for diag in report["diagnostics"] if diag["fix"] is not None), 4)

    def test_diff_finds_introduced_and_resolved_errors_and_names_the_first_to_fix(self):
        proc = self.doctor("diff", "--before", "fixtures/before.json", "--after", "fixtures/after.json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        diff = json.loads(proc.stdout)
        self.assertEqual(len(diff["introduced"]), 2)
        self.assertEqual(len(diff["resolved"]), 2)
        self.assertEqual(set(diff), {"ok", "introduced", "resolved", "persisting", "first_to_fix", "summary", "refusal", "baseline", "warnings"})
        first = diff["first_to_fix"]
        self.assertEqual((first["code"], first["file"], first["line"]), ("type_mismatch", "src/main.blood", 9))
        self.assertEqual(first, diff["introduced"][0])

    def test_gate_fails_and_prints_the_first_error_as_plain_text(self):
        proc = self.doctor("gate", "--input", "fixtures/mixed.json")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(proc.stdout.lstrip().startswith("{"))
        self.assertIn("unhandled_failure", proc.stdout)
        self.assertIn("src/api.blood:4:18", proc.stdout)

    def test_explain_prints_a_fix_and_exits_zero(self):
        proc = self.doctor("explain", "type_mismatch")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertIn("make both sides one type, and give a literal a typed slot", proc.stdout)

    def test_every_fixture_is_a_report_the_tool_reads_without_unparsed_diagnostics(self):
        fixtures = sorted(path for path in (REPO / "fixtures").glob("*.json"))
        self.assertGreaterEqual(len(fixtures), 19)
        for path in fixtures:
            with self.subTest(fixture=path.name):
                proc = self.doctor("check", "--input", os.path.relpath(path, REPO), "--json")
                self.assertIn(proc.returncode, (0, 1), proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["summary"]["unparsed"], 0)
                self.assertEqual(report["summary"]["total"], len(report["diagnostics"]))


if __name__ == "__main__":
    unittest.main()
