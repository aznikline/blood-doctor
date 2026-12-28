"""The vendored error-code table: integrity, lookup behaviour, and the script that regenerates it."""
import importlib.util
import json
import os
import re
import unittest
from pathlib import Path

from blood_doctor import error_table

REPO = Path(__file__).resolve().parents[1]
TABLE_PATH = REPO / "blood_doctor" / "data" / "errors.json"
CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# Codes seen in real `blood --json check` output from v0.0.25 (see fixtures/).
CODES_SEEN_IN_FIXTURES = (
    "type_mismatch",
    "unhandled_failure",
    "service_wiring",
    "use_after_move",
    "linear_not_consumed",
    "unclosed_delimiter",
    "syntax_error",
    "duplicate_definition",
)


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VendoredTableTest(unittest.TestCase):
    def setUp(self):
        with TABLE_PATH.open(encoding="utf-8") as handle:
            self.data = json.load(handle)

    def test_records_where_it_came_from(self):
        source = self.data["source"]
        for key in ("project", "path", "ref", "commit", "url", "license", "copyright"):
            self.assertIn(key, source, f"source.{key} is missing")
        self.assertEqual(source["project"], "anomalyco/blood")
        self.assertTrue(source["url"].startswith("https://github.com/anomalyco/blood/"))
        self.assertEqual(source["license"], "MIT")

    def test_every_code_has_non_empty_meaning_and_fix(self):
        codes = self.data["codes"]
        self.assertGreaterEqual(len(codes), 90)
        for code, row in codes.items():
            with self.subTest(code=code):
                self.assertRegex(code, CODE_PATTERN)
                self.assertEqual(set(row), {"raised_when", "fix"})
                self.assertTrue(row["raised_when"].strip())
                self.assertTrue(row["fix"].strip())

    def test_codes_observed_in_real_output_are_covered(self):
        for code in CODES_SEEN_IN_FIXTURES:
            with self.subTest(code=code):
                self.assertIn(code, self.data["codes"])

    def test_table_is_in_declaration_order(self):
        codes = list(self.data["codes"])
        self.assertEqual(codes[:4], ["store_error", "internal_error", "unsupported_def_kind", "unsupported_type"])


class ErrorTableLookupTest(unittest.TestCase):
    def test_lookup_returns_the_meaning_and_fix(self):
        row = error_table.lookup("type_mismatch")
        self.assertEqual(row["code"], "type_mismatch")
        self.assertTrue(row["raised_when"])
        self.assertIn("one type", row["fix"])

    def test_fix_for_unknown_code_is_none(self):
        self.assertIsNone(error_table.fix_for("no_such_code"))
        self.assertIsNone(error_table.fix_for(None))
        self.assertIsNone(error_table.fix_for("unsupported"))  # a fault kind, not a table code

    def test_lookup_is_case_sensitive_but_tolerates_surrounding_whitespace(self):
        self.assertIsNone(error_table.lookup("TYPE_MISMATCH"))
        self.assertEqual(error_table.lookup("  type_mismatch\n")["code"], "type_mismatch")

    def test_suggests_the_closest_code(self):
        self.assertEqual(error_table.suggest("type_mismach"), "type_mismatch")
        self.assertEqual(error_table.suggest("unhandledfailure"), "unhandled_failure")
        self.assertIsNone(error_table.suggest("zzzzzzzz"))

    def test_lookup_returns_a_copy_that_callers_cannot_mutate(self):
        row = error_table.lookup("type_mismatch")
        row["fix"] = "edited"
        self.assertNotEqual(error_table.lookup("type_mismatch")["fix"], "edited")


class VendorErrorsScriptTest(unittest.TestCase):
    """Exercise the markdown parser on a table with the shapes the upstream file uses."""

    @classmethod
    def setUpClass(cls):
        cls.vendor = load_script("vendor_errors")

    def test_parses_rows_and_ignores_the_rest_of_the_document(self):
        markdown = "\n".join(
            [
                "# Checker diagnostics",
                "",
                "Prose with a `code` and a | pipe.",
                "",
                "| Code | Raised when | Fix |",
                "|---|---|---|",
                "| `type_mismatch` | two types in one place disagree | make both sides one type |",
                "| `weird_code` | a `|` inside a code span and `a|b` | use `x | y` |",
                "| `blank_fix` | something | |",
                "",
                "Trailing prose.",
            ]
        )
        rows = self.vendor.parse_errors_md(markdown)
        self.assertEqual(
            rows,
            {
                "type_mismatch": {"raised_when": "two types in one place disagree", "fix": "make both sides one type"},
                "weird_code": {"raised_when": "a `|` inside a code span and `a|b`", "fix": "use `x | y`"},
                "blank_fix": {"raised_when": "something", "fix": ""},
            },
        )
        self.assertEqual(list(rows), ["type_mismatch", "weird_code", "blank_fix"])

    def test_a_table_without_a_code_column_header_is_refused(self):
        with self.assertRaises(ValueError):
            self.vendor.parse_errors_md("| a | b |\n|---|---|\n| `x` | y | z |\n")

    def test_vendoring_the_upstream_file_reproduces_the_shipped_table(self):
        """Opt in with BLOOD_DOCTOR_ERRORS_MD=<path to skills/blood/references/errors.md>."""
        source = os.environ.get("BLOOD_DOCTOR_ERRORS_MD")
        if not source:
            self.skipTest("set BLOOD_DOCTOR_ERRORS_MD to the upstream errors.md to run this check")
        shipped = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
        rows = self.vendor.parse_errors_md(Path(source).read_text(encoding="utf-8"))
        self.assertEqual(rows, shipped["codes"])


class NonTextInputTest(unittest.TestCase):
    def test_lookup_and_suggestion_accept_anything_without_raising(self):
        for value in (None, 5, [], {"code": "type_mismatch"}):
            with self.subTest(value=value):
                self.assertIsNone(error_table.lookup(value))
                self.assertIsNone(error_table.suggest(value))
                self.assertIsNone(error_table.fix_for(value))


if __name__ == "__main__":
    unittest.main()
