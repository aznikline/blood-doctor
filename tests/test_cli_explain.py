"""`blood-doctor explain` end to end."""
import unittest

from blood_doctor import error_table

from .cli_support import run, run_json


class ExplainTest(unittest.TestCase):
    def test_a_known_code_prints_its_meaning_and_fix_and_exits_zero(self):
        code, out, err = run(["explain", "type_mismatch"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("type_mismatch", out)
        self.assertIn("two types in one place disagree", out)
        self.assertIn("make both sides one type", out)
        self.assertFalse(out.lstrip().startswith("{"))

    def test_every_code_in_the_vendored_table_explains_cleanly(self):
        for code in error_table.all_codes():
            with self.subTest(code=code):
                status, out, err = run(["explain", code])
                self.assertEqual((status, err), (0, ""))
                self.assertIn(code, out)
                row = error_table.lookup(code)
                self.assertIn(row["raised_when"], out)
                self.assertIn(row["fix"], out)

    def test_an_unknown_code_exits_one_and_says_so(self):
        code, out, err = run(["explain", "no_such_code"])
        self.assertEqual(code, 1)
        self.assertIn("no_such_code", err + out)
        self.assertIn("unknown", (err + out).lower())

    def test_a_misspelled_code_is_corrected(self):
        code, out, err = run(["explain", "type_mismach"])
        self.assertEqual(code, 1)
        self.assertIn("type_mismatch", err + out)

    def test_json_output_names_the_vendored_table(self):
        code, out = run_json(["explain", "unhandled_failure", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(set(out), {"code", "raised_when", "fix", "source"})
        self.assertEqual(out["code"], "unhandled_failure")
        self.assertEqual(out["fix"], "catch it, or add it to `fails`")
        self.assertEqual(out["source"]["ref"], error_table.SOURCE_REF)

    def test_json_output_for_an_unknown_code_is_explicit_and_still_exits_one(self):
        code, out = run_json(["explain", "no_such_code", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, {"code": "no_such_code", "raised_when": None, "fix": None, "source": out["source"]})

    def test_exactly_one_code_is_required(self):
        for args in (["explain"], ["explain", "a", "b"]):
            with self.subTest(args=args):
                code, _, err = run(args)
                self.assertEqual(code, 2)
                self.assertIn("usage", err)


    def test_a_fault_kind_is_explained_and_not_confused_with_a_similar_code(self):
        code, _, err = run(["explain", "unsupported"])
        self.assertEqual(code, 1)
        self.assertIn("kind of fault", err)
        self.assertNotIn("unsupported_type", err)


if __name__ == "__main__":
    unittest.main()
