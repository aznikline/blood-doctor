"""`blood-doctor gate` end to end."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from .cli_support import run, run_json
from .support import fixture_path

MIXED = str(fixture_path("mixed.json"))
OK = str(fixture_path("ok.json"))


class GateFailureTest(unittest.TestCase):
    def test_failure_prints_the_first_error_to_fix_as_plain_text(self):
        code, out, _ = run(["gate", "--input", MIXED])
        self.assertEqual(code, 1)
        self.assertFalse(out.lstrip().startswith("{"))
        self.assertIn("unhandled_failure", out)
        self.assertIn("src/api.blood:4:18", out)
        self.assertIn("billing.api.describe", out)
        self.assertIn("catch it, or add it to `fails`", out)
        self.assertIn("4 diagnostic", out)

    def test_by_default_only_the_first_diagnostic_is_shown(self):
        _, out, _ = run(["gate", "--input", MIXED])
        self.assertNotIn("type_mismatch", out)
        self.assertNotIn("use_after_move", out)

    def test_max_raises_the_number_of_diagnostics_shown(self):
        _, out, _ = run(["gate", "--input", MIXED, "--max", "2"])
        self.assertIn("service_wiring", out)
        self.assertNotIn("type_mismatch", out)
        _, out, _ = run(["gate", "--input", MIXED, "--max", "10"])
        for code in ("unhandled_failure", "service_wiring", "type_mismatch", "use_after_move"):
            self.assertIn(code, out)
        self.assertLess(out.index("unhandled_failure"), out.index("type_mismatch"))

    def test_max_must_be_a_positive_integer(self):
        for value in ("0", "-1", "two"):
            with self.subTest(value=value):
                code, out, err = run(["gate", "--input", MIXED, "--max", value])
                self.assertEqual(code, 2)
                self.assertIn("--max", err + out)

    def test_stdin_is_read_when_input_is_a_dash(self):
        code, out, _ = run(["gate", "--input", "-"], stdin=Path(MIXED).read_text(encoding="utf-8"))
        self.assertEqual((code, "unhandled_failure" in out), (1, True))

    def test_blood_doctor_reports_are_accepted_too(self):
        _, report = run_json(["check", "--input", MIXED, "--json"])
        code, out, _ = run(["gate", "--input", "-"], stdin=json.dumps(report))
        self.assertEqual((code, "src/api.blood:4:18" in out), (1, True))

    def test_a_diagnostic_without_a_location_says_so(self):
        code, out, _ = run(["gate", "--input", "-"], stdin='{"ok": false, "diagnostics": ["[sig] missing definition pkg.gone (pkg.f)"]}')
        self.assertEqual(code, 1)
        self.assertIn("no location", out)
        self.assertIn("pkg.gone", out)


class GateRefusalTest(unittest.TestCase):
    def test_a_refusal_by_blood_fails_the_gate_and_quotes_it(self):
        code, out, _ = run(["gate", "--input", str(fixture_path("refusal_no_project.json"))])
        self.assertEqual(code, 1)
        self.assertIn("no_project", out)
        self.assertIn("no Blood workspace", out)

    def test_a_failed_check_without_any_diagnostic_still_fails(self):
        code, out, _ = run(["gate", "--input", "-"], stdin='{"ok": false}')
        self.assertEqual(code, 1)
        self.assertIn("no diagnostics", out)

    def test_ok_with_diagnostics_fails_closed(self):
        report = json.loads(Path(MIXED).read_text(encoding="utf-8"))
        report["ok"] = True
        code, out, _ = run(["gate", "--input", "-"], stdin=json.dumps(report))
        self.assertEqual(code, 1)
        self.assertIn("ok: true", out)
        self.assertIn("unhandled_failure", out)


class GateSuccessTest(unittest.TestCase):
    def test_success_exits_zero_without_output(self):
        code, out, err = run(["gate", "--input", OK])
        self.assertEqual((code, out, err), (0, "", ""))

    def test_a_clean_blood_doctor_report_passes_too(self):
        _, report = run_json(["check", "--input", OK, "--json"])
        self.assertEqual(run(["gate", "--input", "-"], stdin=json.dumps(report))[0], 0)


class GateUsageTest(unittest.TestCase):
    def test_input_is_required(self):
        code, out, err = run(["gate"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage", err)
        self.assertIn("--input", err)

    def test_an_unusable_input_file_is_a_tool_error(self):
        code, out, err = run(["gate", "--input", "missing.json"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("missing.json", err)

    def test_input_that_is_not_a_report_is_a_tool_error_not_a_failure(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write("<html>not a report</html>")
        self.addCleanup(os.remove, handle.name)
        code, _, err = run(["gate", "--input", handle.name])
        self.assertEqual(code, 2)
        self.assertIn(handle.name, err)
        self.assertIn("is not a valid check report", err)


if __name__ == "__main__":
    unittest.main()
