"""Loading check reports (blood_doctor.report): raw `blood --json check` output, blood-doctor's
own output, refusals, and malformed input."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from blood_doctor import error_table, diag_format, report
from blood_doctor.failure import ReportError

from .support import fixture_path, load_fixture

RAW_MIXED = load_fixture("mixed")
RAW_OK = load_fixture("ok")


def load_raw(obj):
    return report.report_from_json_text(json.dumps(obj))


class RawBloodReportTest(unittest.TestCase):
    def test_a_failing_report_parses_its_diagnostics(self):
        rep = report.report_from_json_text(fixture_path("mixed.json").read_text(encoding="utf-8"))
        self.assertFalse(rep.ok)
        self.assertEqual(len(rep.diagnostics), 4)
        self.assertIsNone(rep.refusal)
        self.assertEqual(rep.diagnostics[1].code, "unhandled_failure")

    def test_a_clean_report_is_ok(self):
        rep = load_raw(RAW_OK)
        self.assertTrue(rep.ok)
        self.assertEqual(rep.diagnostics, ())

    def test_fields_blood_adds_beyond_ok_and_diagnostics_are_ignored(self):
        rep = load_raw(dict(RAW_MIXED, peak_rss_bytes=1, work={"pages": 3}, brand_new_field=[1, 2]))
        self.assertFalse(rep.ok)
        self.assertEqual(len(rep.diagnostics), 4)

    def test_a_host_refusal_is_reported_as_one(self):
        for name, error in (("refusal_no_project", "no_project"), ("refusal_workspace_refused", "workspace_refused")):
            with self.subTest(fixture=name):
                rep = load_raw(load_fixture(name))
                self.assertFalse(rep.ok)
                self.assertEqual(rep.diagnostics, ())
                self.assertEqual(rep.refusal.error, error)
                self.assertTrue(rep.refusal.message)

    def test_a_blood_doctor_error_object_is_not_mistaken_for_a_report(self):
        # `check --json` prints this when it cannot run; feeding it to `gate` must say what happened.
        tool_error = {"ok": False, "error": {"code": "blood_not_found", "message": "cannot find the Blood compiler 'blood'"}}
        with self.assertRaises(ReportError) as caught:
            load_raw(tool_error)
        self.assertIn("blood-doctor error, not a check report: blood_not_found: cannot find", caught.exception.message)

    def test_a_refusal_without_a_message_field_still_reports_its_code(self):
        rep = load_raw({"ok": False, "error": "no_store"})
        self.assertEqual((rep.refusal.error, rep.refusal.message), ("no_store", ""))

    def test_a_missing_ok_field_is_an_error(self):
        for obj in ({}, {"diagnostics": []}, {"ok": "false", "diagnostics": []}, None, [], "text", 3):
            with self.subTest(obj=obj), self.assertRaises(ReportError):
                load_raw(obj)

    def test_diagnostics_must_be_a_list_of_strings(self):
        for obj in ({"ok": False, "diagnostics": "x"}, {"ok": False, "diagnostics": [1]}, {"ok": False, "diagnostics": None}):
            with self.subTest(obj=obj), self.assertRaises(ReportError):
                load_raw(obj)

    def test_a_failed_check_without_diagnostics_fails_closed_with_a_warning(self):
        rep = load_raw({"ok": False})
        self.assertFalse(rep.ok)
        self.assertTrue(any("no diagnostics" in warning for warning in rep.warnings))

    def test_ok_with_diagnostics_fails_closed_with_a_warning(self):
        rep = load_raw({"ok": True, "diagnostics": RAW_MIXED["diagnostics"]})
        self.assertFalse(rep.ok)
        self.assertEqual(len(rep.diagnostics), 4)
        self.assertTrue(any("ok: true" in warning for warning in rep.warnings))

    def test_the_report_carries_metadata(self):
        rep = report.CheckReport(ok=True, blood_version="blood 0.0.25", captured_at="2026-12-28T00:00:00Z")
        self.assertEqual((rep.blood_version, rep.captured_at), ("blood 0.0.25", "2026-12-28T00:00:00Z"))


class JsonTextTest(unittest.TestCase):
    def test_surrounding_whitespace_and_a_byte_order_mark_are_tolerated(self):
        text = "\ufeff" + json.dumps(RAW_OK) + "\n\n"
        self.assertTrue(report.report_from_json_text(text).ok)

    def test_anything_that_is_not_a_json_object_is_an_error(self):
        for text in ("", "not json", "[1, 2]", "null", '{"ok": true,}', "{}{}"):
            with self.subTest(text=text):
                with self.assertRaises(ReportError) as caught:
                    report.report_from_json_text(text)
                self.assertEqual(caught.exception.code, "invalid_report")


def structured(code, file=None, line=None, col=None, **extra):
    return dict({"file": file, "line": line, "col": col, "code": code, "message": f"about {code}"}, **extra)


class StructuredReportTest(unittest.TestCase):
    """blood-doctor's own `check` output is a valid input for `diff` and `gate`."""

    def test_own_output_round_trips(self):
        original = load_raw(RAW_MIXED)
        again = load_raw(report.report_to_dict(original))
        self.assertEqual(again, original)

    def test_a_minimal_diagnostic_gets_its_fix_from_the_error_table(self):
        [diag] = load_raw({"ok": False, "diagnostics": [structured("type_mismatch", "a.blood", 3, 1)]}).diagnostics
        self.assertEqual((diag.file, diag.line, diag.col, diag.code), ("a.blood", 3, 1, "type_mismatch"))
        self.assertEqual(diag.fix, error_table.fix_for("type_mismatch"))
        self.assertTrue(diag.parsed)

    def test_a_stale_fix_is_replaced_by_the_current_table_entry(self):
        [diag] = load_raw({"ok": False, "diagnostics": [structured("type_mismatch", fix="outdated advice")]}).diagnostics
        self.assertNotEqual(diag.fix, "outdated advice")

    def test_a_diagnostic_without_a_code_keeps_the_fix_it_was_given(self):
        [diag] = load_raw({"ok": False, "diagnostics": [dict(code=None, message="written by hand", fix="hand-written advice")]}).diagnostics
        self.assertEqual((diag.code, diag.fix), (None, "hand-written advice"))

    def test_unknown_fields_are_ignored_and_report_metadata_is_preserved(self):
        obj = report.report_to_dict(load_raw(RAW_MIXED))
        obj["diagnostics"][0]["new_field"] = 1
        obj["blood_version"] = "blood 0.0.26"
        rep = load_raw(obj)
        self.assertEqual(rep.blood_version, "blood 0.0.26")
        self.assertEqual(len(rep.diagnostics), 4)

    def test_wrong_field_types_are_refused(self):
        bad = [
            structured("type_mismatch", line="12"),
            structured("type_mismatch", col=1.5),
            structured("type_mismatch", message=None),
            dict(structured("type_mismatch"), code=7),
            {"code": "type_mismatch"},  # a diagnostic must say something
            None,
            ["nested"],
        ]
        # A bare string is a raw Blood diagnostic, which is always allowed (see RawBloodReportTest).
        for entry in bad:
            with self.subTest(entry=entry), self.assertRaises(ReportError):
                load_raw({"ok": False, "diagnostics": [entry]})


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.mixed = load_raw(RAW_MIXED).diagnostics

    def test_counts_by_code_and_by_file(self):
        summary = report.summarize(self.mixed)
        self.assertEqual(summary["total"], 4)
        self.assertEqual(
            summary["by_code"],
            {"service_wiring": 1, "type_mismatch": 1, "unhandled_failure": 1, "use_after_move": 1},
        )
        self.assertEqual(summary["by_file"], {"src/api.blood": 2, "src/accounts.blood": 1, "src/notify.blood": 1})
        self.assertEqual(summary["unparsed"], 0)

    def test_counts_are_sorted_by_count_then_name(self):
        unparsed = diag_format.parse_diagnostic("[check] something new")
        located = diag_format.parse_diagnostic("[check] rejected type_mismatch: a (x) at src/b.blood:1:1")
        summary = report.summarize([located, unparsed, located, unparsed])
        self.assertEqual(list(summary["by_code"]), ["(unparsed)", "type_mismatch"])
        self.assertEqual(list(summary["by_file"]), ["(unlocated)", "src/b.blood"])
        self.assertEqual(summary["unparsed"], 2)

    def test_an_empty_report_summarises_to_zeros(self):
        self.assertEqual(report.summarize(()), {"total": 0, "by_code": {}, "by_file": {}, "unparsed": 0})

    def test_a_report_with_unparsed_diagnostics_says_so(self):
        rep = load_raw({"ok": False, "diagnostics": ["[check] something new"]})
        self.assertTrue(any("did not match" in warning for warning in rep.warnings))


class ReportFileTest(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(RAW_OK))
        self.addCleanup(os.remove, self.path)

    def test_reads_a_file(self):
        self.assertTrue(report.load_report_file(self.path).ok)

    def test_reads_stdin_when_given_a_dash(self):
        rep = report.load_report_file("-", stdin=io.StringIO(json.dumps(RAW_OK)))
        self.assertTrue(rep.ok)

    def test_unusable_files_are_reported_with_the_path(self):
        bad = [str(Path(self.path).with_name("does-not-exist.json")), str(Path(self.path).parent), ""]
        for path in bad:
            with self.subTest(path=path):
                with self.assertRaises(ReportError) as caught:
                    report.load_report_file(path)
                self.assertEqual(caught.exception.code, "unreadable_input")
                self.assertIn(path, caught.exception.message)

    def test_a_file_that_is_not_utf_8_or_not_json_is_refused(self):
        Path(self.path).write_bytes(b"\xff\xfe\x00bad")
        with self.assertRaises(ReportError):
            report.load_report_file(self.path)
        Path(self.path).write_text("not json", encoding="utf-8")
        with self.assertRaises(ReportError) as caught:
            report.load_report_file(self.path)
        self.assertEqual(caught.exception.code, "invalid_report")


    def test_refusal_and_metadata_fields_must_be_text(self):
        for obj, fragment in (
            ({"ok": False, "error": 7}, "'error' must be text"),
            ({"ok": False, "error": "x", "message": ["detail"]}, "'message' must be text"),
            ({"ok": True, "blood_version": 25}, "'blood_version' must be text or null"),
            ({"ok": True, "captured_at": []}, "'captured_at' must be text or null"),
        ):
            with self.subTest(fragment=fragment):
                with self.assertRaises(ReportError) as caught:
                    load_raw(obj)
                self.assertIn(fragment, caught.exception.message)


if __name__ == "__main__":
    unittest.main()
