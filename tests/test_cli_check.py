"""`blood-doctor check` end to end."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from .cli_support import run, run_json
from .fake_blood import FakeBlood, raw
from .support import fixture_path, load_fixture

MIXED = str(fixture_path("mixed.json"))
OK = str(fixture_path("ok.json"))
ERROR_KEYS = {"code", "message"}


class CheckFromInputTest(unittest.TestCase):
    def test_a_failing_raw_report_becomes_structured(self):
        code, out = run_json(["check", "--input", MIXED, "--json"])
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(len(out["diagnostics"]), 4)
        for diag in out["diagnostics"]:
            for field in ("file", "line", "col", "code", "message", "fix"):
                self.assertIn(field, diag)
        self.assertEqual(out["first_to_fix"]["code"], "unhandled_failure")
        self.assertEqual(out["summary"], {
            "total": 4,
            "by_code": {"service_wiring": 1, "type_mismatch": 1, "unhandled_failure": 1, "use_after_move": 1},
            "by_file": {"src/api.blood": 2, "src/accounts.blood": 1, "src/notify.blood": 1},
            "unparsed": 0,
        })
        self.assertEqual(set(out), {"ok", "diagnostics", "first_to_fix", "summary", "refusal", "blood_version", "captured_at", "warnings"})

    def test_a_clean_report_exits_zero(self):
        code, out = run_json(["check", "--input", OK, "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["diagnostics"], [])
        self.assertIsNone(out["first_to_fix"])

    def test_a_refusal_fails_the_check_and_is_passed_through(self):
        code, out = run_json(["check", "--input", str(fixture_path("refusal_no_project.json")), "--json"])
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["diagnostics"], [])
        self.assertEqual(out["refusal"]["error"], "no_project")
        self.assertIn("no Blood workspace", out["refusal"]["message"])

    def test_stdin_is_read_when_input_is_a_dash(self):
        status, out = run_json(["check", "--input", "-", "--json"], stdin=raw("mixed"))
        self.assertEqual((status, len(out["diagnostics"])), (1, 4))

    def test_blood_doctor_output_can_be_read_back(self):
        _, first = run_json(["check", "--input", MIXED, "--json"])
        code, second = run_json(["check", "--input", "-", "--json"], stdin=json.dumps(first))
        self.assertEqual(second["diagnostics"], first["diagnostics"])
        self.assertEqual(second["summary"], first["summary"])

    def test_unparsed_diagnostics_are_counted_and_warned_about(self):
        code, out = run_json(["check", "--input", "-", "--json"], stdin='{"ok": false, "diagnostics": ["[check] a new shape"]}')
        self.assertEqual(code, 1)
        self.assertEqual(out["summary"]["unparsed"], 1)
        self.assertIsNone(out["diagnostics"][0]["code"])
        self.assertTrue(any("did not match" in warning for warning in out["warnings"]))

    def test_a_missing_input_file_is_a_tool_error(self):
        code, out = run_json(["check", "--input", "does-not-exist.json", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(out["ok"], False)
        self.assertEqual(set(out["error"]), ERROR_KEYS)
        self.assertEqual(out["error"]["code"], "unreadable_input")
        self.assertIn("does-not-exist.json", out["error"]["message"])

    def test_a_tool_error_without_json_goes_to_stderr(self):
        code, out, err = run(["check", "--input", "does-not-exist.json"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("does-not-exist.json", err)

    def test_input_that_is_not_json_is_a_tool_error(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write("not json")
        self.addCleanup(os.remove, handle.name)
        code, out = run_json(["check", "--input", handle.name, "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "invalid_report"))

    def test_a_report_without_ok_is_a_tool_error(self):
        code, out = run_json(["check", "--input", "-", "--json"], stdin='{"diagnostics": []}')
        self.assertEqual((code, out["error"]["code"]), (2, "invalid_report"))

    def test_path_arguments_cannot_be_combined_with_input(self):
        code, out = run_json(["check", "--input", MIXED, "src/a.blood", "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "usage"))


class CheckWithBloodTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeBlood()
        patcher = mock.patch.dict(os.environ, self.fake.env())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_blood_is_invoked_exactly_as_documented(self):
        code, out = run_json(["check", "src/a.blood", "pkg.symbol", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.fake.argv(), ["--json", "check", "src/a.blood", "pkg.symbol"])
        self.assertEqual(self.fake.cwd(), os.getcwd())
        self.assertEqual(len(out["diagnostics"]), 4)

    def test_without_a_path_blood_checks_the_current_directory(self):
        run_json(["check", "--json"])
        self.assertEqual(self.fake.argv(), ["--json", "check"])

    def test_arguments_after_a_double_dash_are_passed_to_blood(self):
        run_json(["check", "src/a.blood", "--json", "--", "--all-errors", "--db", "/tmp/db"])
        self.assertEqual(self.fake.argv(), ["--json", "check", "src/a.blood", "--all-errors", "--db", "/tmp/db"])

    def test_the_blood_version_is_recorded(self):
        _, out = run_json(["check", "--json"])
        self.assertEqual(out["blood_version"], "blood 0.0.25 (test)")

    def test_the_live_report_equals_the_one_built_from_saved_output(self):
        _, live = run_json(["check", "--json"])
        _, saved = run_json(["check", "--input", MIXED, "--json"])
        self.assertEqual(live["diagnostics"], saved["diagnostics"])
        self.assertEqual(live["first_to_fix"], saved["first_to_fix"])

    def test_the_binary_can_be_chosen_with_a_flag_or_an_environment_variable(self):
        run_json(["check", "--blood", self.fake.path, "--json"])
        self.assertEqual(self.fake.argv(), ["--json", "check"])
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_BLOOD": self.fake.path}):
            run_json(["check", "--json"])
        self.assertEqual(self.fake.argv(), ["--json", "check"])

    def test_a_missing_binary_is_a_tool_error_with_install_advice(self):
        code, out = run_json(["check", "--blood", "/nonexistent/blood", "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "blood_not_found"))
        self.assertIn("blood-lang.org", out["error"]["message"])
        code, _, err = run(["check", "--blood", "/nonexistent/blood"])
        self.assertEqual(code, 2)
        self.assertIn("/nonexistent/blood", err)

    def test_output_that_is_not_json_is_a_tool_error(self):
        self.fake_env = mock.patch.dict(os.environ, self.fake.env(STDOUT="panicked at compiler/drive"))
        self.fake_env.start()
        self.addCleanup(self.fake_env.stop)
        code, out = run_json(["check", "--blood", self.fake.path, "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "blood_bad_output"))
        self.assertIn("panicked", out["error"]["message"])

    def test_a_crash_that_prints_nothing_reports_the_exit_status_and_stderr(self):
        patcher = mock.patch.dict(os.environ, self.fake.env(STDOUT="", EXIT=139, STDERR="segfault"))
        patcher.start()
        self.addCleanup(patcher.stop)
        code, out = run_json(["check", "--blood", self.fake.path, "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "blood_failed"))
        self.assertIn("139", out["error"]["message"])
        self.assertIn("segfault", out["error"]["message"])

    def test_the_json_report_decides_even_when_the_exit_status_disagrees(self):
        patcher = mock.patch.dict(os.environ, self.fake.env(STDOUT=raw("ok"), EXIT=1))
        patcher.start()
        self.addCleanup(patcher.stop)
        code, out = run_json(["check", "--blood", self.fake.path, "--json"])
        self.assertEqual((code, out["ok"]), (0, True))


    def test_a_live_check_that_blood_refuses_to_run_leaves_the_saved_baseline_alone(self):
        _, before = run_json(["check", "--input", str(fixture_path("before.json")), "--json"])
        with mock.patch.dict(os.environ, self.fake.env(STDOUT=raw("before"))):
            run_json(["check", "--json"])
        refused = load_fixture("refusal_no_project.json")
        patcher = mock.patch.dict(os.environ, self.fake.env(STDOUT=json.dumps(refused)))
        patcher.start()
        self.addCleanup(patcher.stop)
        status, out = run_json(["check", "--json"])
        self.assertEqual(status, 1)
        self.assertEqual(out["refusal"]["error"], "no_project")
        self.assertTrue(any("saved baseline was left" in warning for warning in out["warnings"]))
        # The baseline still holds the three real errors, not the refusal.
        self.assertEqual(json.loads(next(Path(self.fake.state).glob("*.json")).read_text(encoding="utf-8"))["diagnostics"], before["diagnostics"])

    def test_a_hanging_blood_is_stopped_at_the_timeout(self):
        patcher = mock.patch.dict(os.environ, self.fake.env(SLEEP="30"))
        patcher.start()
        self.addCleanup(patcher.stop)
        started = time.monotonic()
        code, out = run_json(["check", "--blood", self.fake.path, "--timeout", "0.3", "--json"])
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((code, out["error"]["code"]), (2, "blood_timeout"))


class CheckTextTest(unittest.TestCase):
    def test_the_default_output_is_text_and_lists_the_most_important_error_first(self):
        code, out, _ = run(["check", "--input", MIXED, "--text"])
        self.assertEqual(code, 1)
        self.assertFalse(out.lstrip().startswith("{"))
        self.assertIn("FAILED", out)
        self.assertIn("unhandled_failure", out)
        self.assertIn("src/api.blood:4:18", out)
        self.assertIn("billing.api.describe", out)
        self.assertIn("catch it, or add it to `fails`", out)
        self.assertLess(out.index("unhandled_failure"), out.index("type_mismatch"))
        self.assertLess(out.index("type_mismatch"), out.index("use_after_move"))

    def test_a_clean_check_says_so(self):
        code, out, _ = run(["check", "--input", OK, "--text"])
        self.assertEqual(code, 0)
        self.assertIn("ok", out)
        self.assertNotIn("FAILED", out)

    def test_a_refusal_is_explained_in_text(self):
        code, out, _ = run(["check", "--input", str(fixture_path("refusal_workspace_refused.json")), "--text"])
        self.assertEqual(code, 1)
        self.assertIn("workspace_refused", out)
        self.assertIn("expected an unescaped identifier", out)

    def test_output_is_utf_8_even_when_the_locale_is_not(self):
        # The real messages contain an em dash; nothing may be lost or raise on the way out.
        _, out, _ = run(["check", "--input", MIXED, "--text"])
        self.assertIn("—", out)


class CheckOutputFormatTest(unittest.TestCase):
    def test_the_report_is_json_unless_text_is_asked_for(self):
        code, out = run_json(["check", "--input", MIXED])
        self.assertEqual((code, len(out["diagnostics"])), (1, 4))
        self.assertFalse(run(["check", "--input", MIXED, "--text"])[1].lstrip().startswith("{"))

    def test_json_and_text_cannot_both_be_asked_for(self):
        code, out = run_json(["check", "--input", MIXED, "--json", "--text"])
        self.assertEqual((code, out["error"]["code"]), (2, "usage"))


if __name__ == "__main__":
    unittest.main()
