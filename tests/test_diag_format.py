"""Parsing Blood's compact rendered diagnostic strings (blood_doctor.diag_format)."""
import json
import random
import unittest

from blood_doctor import diag_format, error_table
from blood_doctor.failure import ReportError

from .support import REPO, raw_diagnostics

# (stage, code, file, line, col, item) for every diagnostic in the real captures, written out by
# hand from the fixture files so the expectations do not depend on the parser under test.
EXPECTED = {
    "type_mismatch": [
        ("check", "type_mismatch", "src/main.blood", 12, 5, "typemismatch.receipt"),
    ],
    "unhandled_failure": [
        ("check", "unhandled_failure", "src/app.blood", 4, 17, "unhandledfail.app.greeting"),
        ("check", "unsupported_type", "src/store.blood", 4, 5, "unhandledfail.store.load"),
    ],
    "service_wiring": [
        ("check", "service_wiring", "src/report.blood", 4, 5, "servicewiring.report.emit"),
    ],
    "use_after_move": [
        ("access", "use_after_move", "src/mail.blood", 11, 5, "useaftermove:useaftermove.mail.dispatch"),
    ],
    "linear_not_consumed": [
        ("access", "linear_not_consumed", "src/queue.blood", 18, 5, "linearconsumed:linearconsumed.queue.peek"),
    ],
    "mixed": [
        ("check", "type_mismatch", "src/accounts.blood", 14, 5, "billing.accounts.label"),
        ("check", "unhandled_failure", "src/api.blood", 4, 18, "billing.api.describe"),
        ("check", "service_wiring", "src/api.blood", 9, 5, "billing.api.announce"),
        ("access", "use_after_move", "src/notify.blood", 11, 5, "billing:billing.notify.notify"),
    ],
    "parse_error": [
        ("load", "unclosed_delimiter", "src/broken.blood", 4, 17, "src/broken.blood"),
    ],
    "multiline": [
        ("check", "type_mismatch", "src/extra.blood", 4, 19, "multiline.extra.greeting"),
        ("check", "type_mismatch", "src/extra.blood", 31, 9, "multiline.extra.uses_long"),
        ("check", "type_mismatch", "src/report.blood", 9, 9, "multiline.report.summary"),
    ],
    "duplicate": [
        ("load", "duplicate_definition", "src/main.blood", 7, 1, "src/main.blood"),
    ],
    "before": [
        ("check", "type_mismatch", "src/ledger.blood", 17, 5, "ledger.ledger.label"),
        ("check", "unhandled_failure", "src/main.blood", 8, 15, "ledger.describe"),
        ("check", "service_wiring", "src/main.blood", 14, 5, "ledger.announce"),
    ],
    "after": [
        ("check", "type_mismatch", "src/main.blood", 9, 22, "ledger.describe"),
        ("check", "type_mismatch", "src/main.blood", 14, 22, "ledger.banner"),
        ("check", "service_wiring", "src/main.blood", 19, 5, "ledger.announce"),
    ],
    "unblocked": [
        ("check", "service_wiring", "src/main.blood", 24, 5, "ledger.main"),
    ],
    "test_block": [
        ("check", "type_mismatch", "main.blood", 12, 20, "testblock.the total of an empty basket is zero"),
    ],
    "space_in_path": [
        ("load", "syntax_error", "my dir/main.blood", 4, 9, "my dir/main.blood"),
    ],
    "unsupported": [
        ("check", "unsupported", "main.blood", 4, 15, "unsupported.make_adder"),
    ],
    "ok": [],
}

FIELDS = ("file", "line", "col", "code", "message", "fix", "stage", "item", "hint", "raw")


def parse_fixture(name):
    return diag_format.parse_diagnostics(raw_diagnostics(name))


def located(diag):
    return (diag.stage, diag.code, diag.file, diag.line, diag.col, diag.item)


class RealCapturesTest(unittest.TestCase):
    def test_every_real_capture_parses_completely(self):
        for name, expected in EXPECTED.items():
            with self.subTest(fixture=name):
                raw = raw_diagnostics(name)
                diags = diag_format.parse_diagnostics(raw)
                self.assertEqual(len(diags), len(expected))
                self.assertEqual([located(d) for d in diags], expected)
                self.assertTrue(all(d.parsed for d in diags))

    def test_the_raw_string_is_kept_verbatim(self):
        for name in EXPECTED:
            with self.subTest(fixture=name):
                raw = raw_diagnostics(name)
                self.assertEqual([d.raw for d in diag_format.parse_diagnostics(raw)], raw)

    def test_structured_object_carries_the_documented_fields(self):
        for diag in parse_fixture("mixed"):
            self.assertEqual(set(diag.to_dict()), set(FIELDS))

    def test_message_is_the_detail_without_the_code_prefix(self):
        diags = parse_fixture("mixed")
        self.assertEqual(diags[0].message, "expected `u64`, found `str`")
        self.assertTrue(diags[1].message.startswith("`billing.store.find` raises `std.NotFound`, which is not handled here"))

    def test_fix_is_looked_up_in_the_error_table(self):
        for diag in parse_fixture("mixed"):
            with self.subTest(code=diag.code):
                self.assertEqual(diag.fix, error_table.fix_for(diag.code))
                self.assertIsNotNone(diag.fix)

    def test_hint_line_is_extracted(self):
        diags = parse_fixture("mixed")
        self.assertIsNone(diags[0].hint)
        self.assertTrue(diags[1].hint.startswith("propagate it with `expr?`"))
        self.assertTrue(diags[2].hint.startswith("add `needs { std.sys.Stdio }` after the return type"))
        self.assertTrue(parse_fixture("linear_not_consumed")[0].hint.startswith("consume `s` on every exit path"))

    def test_a_causal_location_does_not_replace_the_primary_one(self):
        [diag] = parse_fixture("use_after_move")
        self.assertEqual((diag.file, diag.line, diag.col), ("src/mail.blood", 11, 5))
        # The second `-->` line points at the move, four lines up, and must stay secondary.
        self.assertIn("\n at src/mail.blood:10:21 (expr 4): `body` moved here\n  --> src/mail.blood:10:21", diag.raw)

    def test_snippet_lines_are_not_mistaken_for_locations(self):
        [first, _, _] = parse_fixture("multiline")
        self.assertEqual((first.file, first.line, first.col), ("src/extra.blood", 4, 19))
        self.assertIn("\n5 |         [\"hello\",\n6 |          name],", first.raw)

    def test_locations_inside_a_message_do_not_confuse_the_parser(self):
        [diag] = parse_fixture("duplicate")
        self.assertEqual((diag.file, diag.line, diag.col), ("src/main.blood", 7, 1))
        self.assertEqual(
            diag.message,
            "kinds.duplicate (first declared at src/main.blood:3:1, duplicate at src/main.blood:7:1)",
        )

    def test_a_clean_report_has_no_diagnostics(self):
        self.assertEqual(parse_fixture("ok"), [])


class SyntheticShapesTest(unittest.TestCase):
    """Fault kinds the released compiler did not emit; see the _note in the data file."""

    @classmethod
    def setUpClass(cls):
        with (REPO / "tests" / "data" / "synthetic_diagnostics.json").open(encoding="utf-8") as handle:
            cls.cases = json.load(handle)["cases"]

    def test_every_case_parses_as_expected(self):
        self.assertGreaterEqual(len(self.cases), 15)
        for case in self.cases:
            with self.subTest(case=case["name"]):
                diag = diag_format.parse_diagnostic(case["text"])
                expected = case["expect"]
                for field in ("stage", "code", "message", "file", "line", "col", "item", "hint"):
                    self.assertEqual(getattr(diag, field), expected[field], f"{field} differs")
                self.assertEqual(diag.parsed, expected.get("parsed", True))
                self.assertEqual(diag.raw, case["text"])

    def test_unparsed_diagnostics_have_no_fix_and_keep_the_whole_text(self):
        for case in self.cases:
            if case["expect"].get("parsed", True):
                continue
            with self.subTest(case=case["name"]):
                diag = diag_format.parse_diagnostic(case["text"])
                self.assertFalse(diag.parsed)
                self.assertIsNone(diag.fix)
                self.assertIn(case["expect"]["message"], diag.raw)


class ParserRobustnessTest(unittest.TestCase):
    HOSTILE = [
        "",
        "\n",
        "[check]",
        "[] rejected x",
        "[check] rejected " + "x" * 100000,
        "[check] rejected at at at 1:2:3",
        "[check] rejected type_mismatch: (a) at b:1:1 at c:2:2",
        "--> src/a.blood:1:1",
        "[check] rejected x: y (item) at :1:1",
        "[check] rejected x: y (item) at a.blood:0:0",
        "[check] rejected x: y (item with spaces) at a.blood:3:4",
        "[check] rejected x: y () at a.blood:3:4",
        "[check] rejected x: y (item) at a.blood:999999999999999999999:1",
        "[check] rejected x: y (item) at a.blood:" + "9" * 5000 + ":1",
        "[check] rejected x: y (item) at a.blood:1:" + "7" * 9000,
        "[check] rejected x: y (item) at a.blood:00000000000000000000000000000012:3",
        "[check] rejected x: y (item) at a.blood:1:1\n --> not a location\n --> a.blood:2:2",
        "[check] rejected x: y (item) at a.blood:1:1\n  hint: first\n  hint: second",
        "[\u00e9] rejected x: y",
        "\x00[check] rejected x: y",
        "[check] rejected type_mismatch: y (item) at ../up/a.blood:12:34",
        "[check] rejected type_mismatch: y (item) at C:\\src\\a.blood:12:34",
    ]

    def test_never_raises_and_never_loses_text(self):
        for text in self.HOSTILE:
            with self.subTest(text=text[:60]):
                diag = diag_format.parse_diagnostic(text)
                self.assertEqual(diag.raw, text)

    def test_zero_line_or_column_means_the_file_is_known_but_not_the_position(self):
        # Blood's own span model treats line 0 and col 0 as absent, so blood-doctor does too.
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:0:0")
        self.assertEqual((diag.file, diag.line, diag.col), ("a.blood", None, None))

    def test_absolute_and_windows_paths_are_kept_as_blood_spelled_them(self):
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at ../up/a.blood:12:34")
        self.assertEqual((diag.file, diag.line, diag.col), ("../up/a.blood", 12, 34))

    def test_several_hints_are_joined_in_order(self):
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:1:1\n  hint: first\n  hint: second")
        self.assertEqual(diag.hint, "first\nsecond")

    def test_the_first_arrow_line_wins_when_several_follow_the_header(self):
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:1:1\n --> not a location\n --> a.blood:2:2")
        self.assertEqual((diag.line, diag.col), (1, 1))

    def test_non_string_entries_are_refused_rather_than_dropped(self):
        for entries in (["ok", 5], [None], [{"code": "x"}], "not-a-list"):
            with self.subTest(entries=entries):
                with self.assertRaises(ReportError):
                    diag_format.parse_diagnostics(entries)

    def test_an_absurdly_long_number_never_crashes_the_parser(self):
        # Python refuses to convert integers of more than 4300 digits; this used to raise.
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:" + "9" * 5000 + ":1")
        self.assertEqual((diag.file, diag.line, diag.col), ("a.blood", None, None))
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:1:" + "7" * 9000)
        self.assertEqual((diag.line, diag.col), (1, None))

    def test_leading_zeros_do_not_hide_a_position(self):
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:00000000000000000000000000000012:3")
        self.assertEqual((diag.line, diag.col), (12, 3))

    def test_no_text_ever_makes_the_parser_raise_or_lose_its_input(self):
        randomizer = random.Random(20261228)
        pieces = ["[check] ", "[load]", " rejected ", "type_mismatch", " at ", "src/a.blood", ":", "12", " (", ")", "x y", "\n", "  --> ", "-->", "hint: ", "expr 3", "\x1b[31m", "é", "`", "(", "}", "[", "needs callee f", "9" * 50]
        for _ in range(3000):
            text = "".join(randomizer.choice(pieces) for _ in range(randomizer.randint(0, 14)))
            with self.subTest(text=text):
                diag = diag_format.parse_diagnostic(text)
                self.assertEqual(diag.raw, text)

    def test_line_numbers_outside_the_json_integer_range_are_dropped(self):
        diag = diag_format.parse_diagnostic("[check] rejected x: y (item) at a.blood:999999999999999999999:1")
        self.assertIsNone(diag.line)
        self.assertEqual(diag.file, "a.blood")


class FormatDriftTest(unittest.TestCase):
    """What happens when a newer Blood prints something this parser was not written for."""

    def test_an_unfamiliar_headline_starting_with_a_known_code_is_still_understood(self):
        # Blood dropping the word `rejected` must not cost the code, the message or the position.
        diag = diag_format.parse_diagnostic("[check] type_mismatch: expected `u64`, found `str` (pkg.f) at src/a.blood:3:1")
        self.assertTrue(diag.parsed)
        self.assertEqual((diag.code, diag.message, diag.file, diag.line, diag.col, diag.item), ("type_mismatch", "expected `u64`, found `str`", "src/a.blood", 3, 1, "pkg.f"))
        self.assertEqual(diag.fix, error_table.fix_for("type_mismatch"))

    def test_a_wholly_new_shape_is_kept_and_counted_as_unparsed(self):
        diag = diag_format.parse_diagnostic("[check] a shape never seen before (pkg.f) at src/a.blood:3:1")
        self.assertFalse(diag.parsed)
        self.assertEqual((diag.code, diag.file, diag.line), (None, "src/a.blood", 3))
        self.assertEqual(diag.to_dict()["raw"], diag.raw)

    def test_saved_diagnostic_fields_are_type_checked(self):
        for obj, fragment in (
            (dict(code="x", message="m", raw=5), "raw must be text"),
            (dict(code="x", message="m", parsed="yes"), "parsed must be true or false"),
            (dict(code="x", message="m", file=3), "file must be text or null"),
        ):
            with self.subTest(fragment=fragment):
                with self.assertRaises(ReportError) as caught:
                    diag_format.Diagnostic.from_dict(obj, "diagnostics[0]")
                self.assertIn("diagnostics[0]." + fragment, caught.exception.message)


class DefinitionNamesTest(unittest.TestCase):
    """Definitions are not only functions: a test block is one too, and its name is free text."""

    def test_a_test_block_with_spaces_in_its_name_is_a_definition(self):
        [diag] = parse_fixture("test_block")
        self.assertEqual(diag.item, "testblock.the total of an empty basket is zero")
        self.assertEqual(diag.message, "expected `u64`, found `str`")

    def test_a_path_with_spaces_is_a_definition_for_a_load_fault(self):
        [diag] = parse_fixture("space_in_path")
        self.assertEqual((diag.item, diag.file), ("my dir/main.blood", "my dir/main.blood"))
        self.assertEqual(diag.message, "expected an unescaped identifier (1 to 128 bytes)")

    def test_a_definition_name_may_contain_parentheses(self):
        diag = diag_format.parse_diagnostic('[check] rejected type_mismatch: a (b) (pkg.handles (odd) input)')
        self.assertEqual((diag.message, diag.item), ("a (b)", "pkg.handles (odd) input"))

    def test_parenthesised_words_at_the_end_of_a_message_are_not_a_definition(self):
        # Advice that happens to end with a parenthesis must stay part of the message.
        for text in (
            "[check] rejected type_mismatch: use the suffix form (`u64`)",  # a backtick: advice, not a name
            "[check] rejected type_mismatch: trailing text ()",  # empty
            "[check] rejected type_mismatch: trailing text (   )",  # blank
        ):
            with self.subTest(text=text):
                diag = diag_format.parse_diagnostic(text)
                self.assertIsNone(diag.item)
                self.assertTrue(diag.message.endswith(")"))

    def test_an_unknown_headline_keeps_its_whole_text_as_the_message(self):
        diag = diag_format.parse_diagnostic("[check] a shape never seen before (some words)")
        self.assertIsNone(diag.item)
        self.assertEqual(diag.message, "a shape never seen before (some words)")


class FaultKindsTest(unittest.TestCase):
    def test_the_kinds_that_are_not_error_codes_are_listed(self):
        self.assertEqual(
            sorted(diag_format.KIND_CODES),
            ["cycle", "malformed", "missing_def", "needs_callee", "unknown_intrinsic", "unsupported"],
        )
        for kind in diag_format.KIND_CODES:
            self.assertIsNone(error_table.lookup(kind))

    def test_an_unsupported_fault_names_what_was_unsupported(self):
        [diag] = parse_fixture("unsupported")
        self.assertEqual(diag.code, "unsupported")
        self.assertTrue(diag.message.startswith("closure: a closure or function can be stored"))
        self.assertIsNone(diag.fix)


if __name__ == "__main__":
    unittest.main()
