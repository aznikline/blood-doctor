"""The plain-text blocks that `check` and `gate` print."""
import json
import re
import unittest

from blood_doctor import report, text
from blood_doctor.diag_format import parse_diagnostic

UNHANDLED = (
    "[check] rejected unhandled_failure: `billing.store.find` raises `std.NotFound`, "
    "which is not handled here (billing.api.describe) at src/api.blood:4:18 (expr 1)\n  hint: write `try ...`"
)
MIXED_LINES = [
    "[check] rejected type_mismatch: expected `u64`, found `str` (billing.accounts.label) at src/accounts.blood:14:5 (expr 0)",
    UNHANDLED,
    "[check] rejected service_wiring: this call needs `std.sys.Stdio` (billing.api.announce) at src/api.blood:9:5 (expr 1)",
]


def mixed_report():
    return report.report_from_json_text(json.dumps({"ok": False, "diagnostics": MIXED_LINES}))


def block(diags):
    return "\n".join(line for index, diag in enumerate(diags, start=1) for line in text.diagnostic_lines(index, diag))


class DiagnosticLinesTest(unittest.TestCase):
    def test_each_diagnostic_is_a_numbered_entry_with_its_advice(self):
        diag = mixed_report().diagnostics[1]
        self.assertEqual(
            text.diagnostic_lines(2, diag),
            [
                "[2] unhandled_failure at src/api.blood:4:18 in billing.api.describe",
                "    `billing.store.find` raises `std.NotFound`, which is not handled here",
                "    hint: write `try ...`",
                "    fix: catch it, or add it to `fails`",
            ],
        )

    def test_hint_comes_before_fix_and_absent_parts_are_omitted(self):
        [diag] = mixed_report().diagnostics[0:1]
        self.assertEqual(
            text.diagnostic_lines(1, diag),
            [
                "[1] type_mismatch at src/accounts.blood:14:5 in billing.accounts.label",
                "    expected `u64`, found `str`",
                "    fix: make both sides one type, and give a literal a typed slot",
            ],
        )

    def test_a_diagnostic_without_a_location_or_definition_says_so(self):
        diag = parse_diagnostic("[sig] missing definition pkg.gone (pkg.f)")
        self.assertEqual(block([diag]), "[1] missing_def (no location) in pkg.f\n    pkg.gone")
        bare = parse_diagnostic("[check] something entirely new")
        self.assertEqual(block([bare]), "[1] (unparsed) (no location)\n    something entirely new")

    def test_a_multi_line_message_is_indented_as_a_block(self):
        diag = parse_diagnostic(
            "[check] rejected typed_hole: $x : u64\n  move y : str (pkg.f) at src/a.blood:3:1\n --> src/a.blood:3:1\n  |\n3 |     ?"
        )
        self.assertEqual(
            text.diagnostic_lines(1, diag),
            [
                "[1] typed_hole at src/a.blood:3:1 in pkg.f",
                "    $x : u64",
                "    move y : str",
                "    fix: write the value the hole stands for, or run `blood check FILE`",
            ],
        )


class CheckSummaryTest(unittest.TestCase):
    def test_a_failed_check_announces_the_count_and_the_first_error(self):
        header = text.check_header(mixed_report())
        self.assertIn("FAILED", header)
        self.assertIn("3 diagnostic", header)
        self.assertIn("in 2 file(s)", header)
        self.assertIn("unhandled_failure at src/api.blood:4:18", header)

    def test_a_clean_check_announces_ok(self):
        clean = report.CheckReport(ok=True)
        self.assertIn("check ok", text.check_header(clean))
        self.assertNotIn("FAILED", text.check_header(clean))

    def test_the_blood_version_is_named_when_known(self):
        rep = report.CheckReport(ok=False, diagnostics=mixed_report().diagnostics, blood_version="blood 0.0.25 (store vintage #abc)")
        self.assertIn("blood 0.0.25 (store vintage #abc)", text.check_header(rep))

    def test_file_count_ignores_diagnostics_without_a_file(self):
        rep = report.report_from_json_text('{"ok": false, "diagnostics": ["[sig] dependency cycle (pkg.a)"]}')
        self.assertIn("0 file", text.check_header(rep))


class GateBlockTest(unittest.TestCase):
    @staticmethod
    def entries(block):
        return re.findall(r"(?m)^\[\d+\] ", block)

    def test_the_block_says_how_many_are_hidden(self):
        block = text.gate_block(mixed_report(), max_shown=1)
        self.assertIn("3 diagnostic", block)
        self.assertIn("showing 1", block)
        self.assertIn("--max", block)
        self.assertEqual(len(self.entries(block)), 1)
        self.assertIn("unhandled_failure", block)

    def test_nothing_is_said_to_be_hidden_when_everything_is_shown(self):
        block = text.gate_block(mixed_report(), max_shown=10)
        self.assertNotIn("showing", block)
        self.assertEqual(len(self.entries(block)), 3)

    def test_unparsed_diagnostics_are_pointed_out(self):
        rep = report.report_from_json_text('{"ok": false, "diagnostics": ["[check] a new shape"]}')
        self.assertIn("did not match", text.gate_block(rep, max_shown=5))

    def test_a_report_that_fails_without_diagnostics_explains_that(self):
        refusal = report.report_from_json_text('{"ok": false, "error": "no_project", "message": "no Blood workspace found"}')
        block = text.gate_block(refusal, max_shown=5)
        self.assertIn("no_project", block)
        self.assertIn("no Blood workspace found", block)
        silent = text.gate_block(report.report_from_json_text('{"ok": false}'), max_shown=5)
        self.assertIn("no diagnostics", silent)


    def test_a_failed_check_with_nothing_to_show_says_that(self):
        rep = report.CheckReport(ok=False, blood_version="blood 0.0.25")
        self.assertIn("check FAILED", text.check_header(rep))
        self.assertIn("no diagnostics and no error", text.check_header(rep))
        self.assertIn("no diagnostics and no error", text.check_text(rep))

    def test_nothing_is_printed_for_a_check_that_passed(self):
        self.assertEqual(text.gate_block(report.CheckReport(ok=True), 5), "")


if __name__ == "__main__":
    unittest.main()
