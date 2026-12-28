"""Comparing two check reports (blood_doctor.differ)."""
import unittest

from blood_doctor import differ, report
from blood_doctor.diag_format import parse_diagnostic

from .support import fixture_path

FIELDS = ("file", "line", "col", "code", "message")


def diag(code, file="src/a.blood", line=1, col=1, item="pkg.f", message=None, stage="check"):
    detail = message or f"about {code}"
    return parse_diagnostic(f"[{stage}] rejected {code}: {detail} ({item}) at {file}:{line}:{col}")


def make_report(*diags, ok=None, blood_version=None):
    return report.CheckReport(ok=not diags if ok is None else ok, diagnostics=tuple(diags), blood_version=blood_version)


def where(diags):
    return [(d.code, d.file, d.line, d.col) for d in diags]


class RealEditTest(unittest.TestCase):
    """fixtures/before.json and fixtures/after.json are two real checks either side of one edit."""

    @classmethod
    def setUpClass(cls):
        cls.before = report.report_from_json_text(fixture_path("before.json").read_text(encoding="utf-8"))
        cls.after = report.report_from_json_text(fixture_path("after.json").read_text(encoding="utf-8"))
        cls.result = differ.diff_reports(cls.before, cls.after)

    def test_the_edit_introduces_two_errors_and_resolves_two(self):
        self.assertEqual(where(self.result.introduced), [("type_mismatch", "src/main.blood", 9, 22), ("type_mismatch", "src/main.blood", 14, 22)])
        self.assertEqual(
            where(self.result.resolved),
            [("type_mismatch", "src/ledger.blood", 17, 5), ("unhandled_failure", "src/main.blood", 8, 15)],
        )

    def test_an_error_that_only_moved_is_still_the_same_error(self):
        [persisting] = self.result.persisting
        self.assertEqual((persisting.after.code, persisting.after.line), ("service_wiring", 19))
        self.assertTrue(persisting.moved)
        self.assertEqual(persisting.moved_from, ("src/main.blood", 14, 5))

    def test_an_error_revealed_by_a_fix_is_flagged_as_such(self):
        [revealed] = self.result.revealed
        self.assertEqual((revealed.item, revealed.line), ("ledger.describe", 9))
        self.assertEqual(revealed, self.result.introduced[0])
        self.assertNotIn(self.result.introduced[1], self.result.revealed)

    def test_the_first_introduced_error_is_the_one_to_fix_first(self):
        self.assertEqual(self.result.first_to_fix, self.result.introduced[0])

    def test_json_output_shape(self):
        out = differ.diff_to_dict(self.result)
        self.assertEqual(set(out), {"ok", "introduced", "resolved", "persisting", "first_to_fix", "summary", "refusal"})
        self.assertIsNone(out["refusal"])
        self.assertFalse(out["ok"])
        self.assertEqual(out["summary"], {"introduced": 2, "resolved": 2, "persisting": 1, "revealed": 1, "moved": 1})
        self.assertTrue(out["introduced"][0]["revealed"])
        self.assertNotIn("revealed", out["introduced"][1])
        self.assertEqual(out["persisting"][0]["moved_from"], {"file": "src/main.blood", "line": 14, "col": 5})
        # The entry to fix first is the very object listed first, annotation included.
        self.assertEqual(out["first_to_fix"], out["introduced"][0])
        self.assertIn(out["first_to_fix"], out["introduced"])
        self.assertEqual(set(out["introduced"][1]), set(FIELDS) | {"fix", "stage", "item", "hint", "raw"})


class RealChainTest(unittest.TestCase):
    """fixtures/after.json and fixtures/unblocked.json are the next two real checks of one project."""

    def test_fixing_a_function_lets_its_caller_report_the_same_words_as_a_new_error(self):
        after = report.report_from_json_text(fixture_path("after").read_text(encoding="utf-8"))
        unblocked = report.report_from_json_text(fixture_path("unblocked").read_text(encoding="utf-8"))
        result = differ.diff_reports(after, unblocked)
        self.assertEqual(where(result.introduced), [("service_wiring", "src/main.blood", 24, 5)])
        self.assertEqual(result.introduced[0].item, "ledger.main")
        self.assertEqual(len(result.resolved), 3)
        self.assertIn(("service_wiring", "src/main.blood", 19, 5), where(result.resolved))
        self.assertEqual(result.persisting, ())
        self.assertEqual(result.revealed, ())


class MatchingTest(unittest.TestCase):
    def test_identical_reports_have_nothing_new(self):
        before = make_report(diag("type_mismatch", line=3), diag("unbound_name", "src/b.blood", 7))
        result = differ.diff_reports(before, before)
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertEqual(len(result.persisting), 2)
        self.assertFalse(any(p.moved for p in result.persisting))
        # Nothing is new, so the backlog is still ranked: the unresolved name comes first.
        self.assertEqual(result.first_to_fix.code, "unbound_name")
        self.assertIn(result.first_to_fix, [p.after for p in result.persisting])

    def test_a_clean_result_has_nothing_to_fix(self):
        result = differ.diff_reports(make_report(diag("type_mismatch")), make_report())
        self.assertTrue(result.first_to_fix is None)
        self.assertEqual(differ.diff_to_dict(result)["ok"], True)

    def test_everything_is_new_when_there_was_no_baseline(self):
        [d] = [diag("type_mismatch", line=3)]
        result = differ.diff_reports(make_report(), make_report(d))
        self.assertEqual(result.introduced, (d,))
        self.assertEqual(result.revealed, ())

    def test_a_changed_line_number_alone_does_not_make_an_error_new(self):
        before = make_report(diag("type_mismatch", line=10))
        after = make_report(diag("type_mismatch", line=15))
        result = differ.diff_reports(before, after)
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        [persisting] = result.persisting
        self.assertEqual(persisting.moved_from, ("src/a.blood", 10, 1))

    def test_a_changed_file_or_code_does_make_an_error_new(self):
        base = diag("type_mismatch", line=10)
        for changed in (diag("type_mismatch", "src/other.blood", 10), diag("unbound_name", line=10)):
            with self.subTest(code=changed.code, file=changed.file):
                result = differ.diff_reports(make_report(base), make_report(changed))
                self.assertEqual(result.introduced, (changed,))
                self.assertEqual(result.resolved, (base,))

    def test_a_changed_column_alone_is_a_move_too(self):
        # An edit earlier on the same line pushes the expression to the right.
        result = differ.diff_reports(make_report(diag("type_mismatch", line=10)), make_report(diag("type_mismatch", line=10, col=4)))
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertEqual(result.persisting[0].moved_from, ("src/a.blood", 10, 1))

    def test_a_changed_message_makes_an_error_new(self):
        base = diag("type_mismatch", line=10, message="expected `u64`, found `str`")
        changed = diag("type_mismatch", line=10, message="expected `u64`, found `bool`")
        result = differ.diff_reports(make_report(base), make_report(changed))
        self.assertEqual((result.introduced, result.resolved), ((changed,), (base,)))

    def test_when_one_copy_disappears_the_nearest_survivor_is_the_same_error(self):
        # Ten lines were inserted above two identical errors (10 and 20 became 20 and 30) and the
        # first was fixed: the error now at line 30 is the one that was at 20, so line 10 is resolved.
        before = make_report(diag("type_mismatch", "src/a.blood", 10), diag("type_mismatch", "src/a.blood", 20))
        after = make_report(diag("type_mismatch", "src/a.blood", 30))
        result = differ.diff_reports(before, after)
        self.assertEqual(result.introduced, ())
        [persisting] = result.persisting
        self.assertEqual(persisting.moved_from, ("src/a.blood", 20, 1))
        self.assertEqual(where(result.resolved), [("type_mismatch", "src/a.blood", 10, 1)])
        self.assertEqual(
            differ.diff_to_dict(result)["summary"],
            {"introduced": 0, "resolved": 1, "persisting": 1, "revealed": 0, "moved": 1},
        )

    def test_the_same_holds_when_lines_were_removed(self):
        # Ten lines were deleted above two identical errors (20 and 30 became 10 and 20) and the
        # second was fixed: the error now at line 10 is the one that was at 20.
        before = make_report(diag("type_mismatch", "src/a.blood", 20), diag("type_mismatch", "src/a.blood", 30))
        after = make_report(diag("type_mismatch", "src/a.blood", 10))
        result = differ.diff_reports(before, after)
        self.assertEqual(result.persisting[0].moved_from, ("src/a.blood", 20, 1))
        self.assertEqual(where(result.resolved), [("type_mismatch", "src/a.blood", 30, 1)])

    def test_unparsed_diagnostics_are_compared_by_their_raw_text(self):
        same = parse_diagnostic("[check] something new in src/a.blood:3:1")
        result = differ.diff_reports(make_report(same), make_report(same))
        self.assertEqual(len(result.persisting), 1)
        other = parse_diagnostic("[check] something else entirely")
        result = differ.diff_reports(make_report(same), make_report(other))
        self.assertEqual((result.introduced, result.resolved), ((other,), (same,)))


class SameTextDifferentDefinitionTest(unittest.TestCase):
    """Seen with the real compiler: fixing a callee lets its caller report the same words."""

    def test_the_same_message_in_another_definition_is_a_different_error(self):
        callee = diag("service_wiring", line=19, item="pkg.announce", message="this call needs `std.sys.Stdio`")
        caller = diag("service_wiring", line=24, item="pkg.main", message="this call needs `std.sys.Stdio`")
        result = differ.diff_reports(make_report(callee), make_report(caller))
        self.assertEqual((result.introduced, result.resolved), ((caller,), (callee,)))
        self.assertEqual(result.persisting, ())

    def test_an_error_still_counts_as_moved_within_its_definition(self):
        before = diag("service_wiring", line=19, item="pkg.announce", message="this call needs `std.sys.Stdio`")
        after = diag("service_wiring", line=24, item="pkg.announce", message="this call needs `std.sys.Stdio`")
        result = differ.diff_reports(make_report(before), make_report(after))
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertEqual(result.persisting[0].moved_from, ("src/a.blood", 19, 1))


class RevealedTest(unittest.TestCase):
    def test_an_error_in_a_definition_just_fixed_is_flagged_as_revealed(self):
        resolved = diag("unhandled_failure", line=8, item="pkg.describe")
        revealed = diag("type_mismatch", line=9, item="pkg.describe")
        result = differ.diff_reports(make_report(resolved), make_report(revealed))
        self.assertEqual(result.revealed, (revealed,))

    def test_an_error_in_another_definition_is_not(self):
        resolved = diag("unhandled_failure", line=8, item="pkg.describe")
        fresh = diag("type_mismatch", line=9, item="pkg.other")
        result = differ.diff_reports(make_report(resolved), make_report(fresh))
        self.assertEqual(result.revealed, ())

    def test_an_error_in_another_file_is_not(self):
        resolved = diag("unhandled_failure", "src/a.blood", 8, item="pkg.describe")
        fresh = diag("type_mismatch", "src/b.blood", 9, item="pkg.describe")
        self.assertEqual(differ.diff_reports(make_report(resolved), make_report(fresh)).revealed, ())

    def test_diagnostics_without_a_definition_cannot_be_judged(self):
        resolved = parse_diagnostic("[sig] dependency cycle")
        fresh = parse_diagnostic("[check] rejected type_mismatch: x")
        self.assertEqual(differ.diff_reports(make_report(resolved), make_report(fresh)).revealed, ())

    def test_one_fix_can_reveal_several_errors(self):
        resolved = diag("unhandled_failure", line=8, item="pkg.describe")
        shown = [diag("type_mismatch", line=9, item="pkg.describe"), diag("type_mismatch", line=12, item="pkg.describe")]
        result = differ.diff_reports(make_report(resolved), make_report(*shown))
        self.assertEqual(result.revealed, tuple(shown))


class NormalisationTest(unittest.TestCase):
    def test_expression_ids_change_when_unrelated_code_is_edited(self):
        before = diag("use_after_move", line=11, message="use of moved value `body` (moved at expr 4)")
        after = diag("use_after_move", line=11, message="use of moved value `body` (moved at expr 9)")
        result = differ.diff_reports(make_report(before), make_report(after))
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertFalse(result.persisting[0].moved)

    def test_positions_quoted_inside_a_message_do_not_matter(self):
        before = diag("duplicate_definition", line=7, message="pkg.f (first declared at src/a.blood:3:1, duplicate at src/a.blood:7:1)")
        after = diag("duplicate_definition", line=17, message="pkg.f (first declared at src/a.blood:13:1, duplicate at src/a.blood:17:1)")
        result = differ.diff_reports(make_report(before), make_report(after))
        self.assertEqual((result.introduced, result.resolved), ((), ()))

    def test_whitespace_differences_do_not_matter(self):
        before = diag("type_mismatch", message="expected   `u64`,\n found `str`")
        after = diag("type_mismatch", message="expected `u64`, found `str`")
        self.assertEqual(differ.diff_reports(make_report(before), make_report(after)).introduced, ())


class InputSafetyTest(unittest.TestCase):
    def test_input_reports_are_not_mutated(self):
        before = make_report(diag("type_mismatch", line=3))
        after = make_report(diag("type_mismatch", line=3), diag("unbound_name", "src/b.blood", 7))
        snapshot = (list(before.diagnostics), list(after.diagnostics))
        differ.diff_reports(before, after)
        self.assertEqual((list(before.diagnostics), list(after.diagnostics)), snapshot)

    def test_two_empty_reports(self):
        result = differ.diff_reports(make_report(), make_report())
        out = differ.diff_to_dict(result)
        self.assertEqual(out["summary"], {"introduced": 0, "resolved": 0, "persisting": 0, "revealed": 0, "moved": 0})
        self.assertIsNone(out["first_to_fix"])
        self.assertTrue(out["ok"])


class RefusalTest(unittest.TestCase):
    """Blood answers with a refusal, not a report, when it cannot run the check at all."""

    @classmethod
    def setUpClass(cls):
        cls.refusal = report.report_from_json_text(fixture_path("refusal_no_project").read_text(encoding="utf-8"))
        cls.before = report.report_from_json_text(fixture_path("before").read_text(encoding="utf-8"))

    def test_a_refusal_after_the_edit_is_not_a_clean_bill_of_health(self):
        result = differ.diff_reports(self.before, self.refusal)
        self.assertEqual((result.introduced, result.resolved, result.persisting), ((), (), ()))
        self.assertFalse(result.ok)
        self.assertIsNone(result.first_to_fix)
        self.assertEqual(result.refusal.error, "no_project")

    def test_a_refusal_before_the_edit_means_nothing_can_be_called_new(self):
        result = differ.diff_reports(self.refusal, self.before)
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertEqual(len(result.persisting), 3)

    def test_the_json_output_carries_the_refusal_and_zero_counts(self):
        out = differ.diff_to_dict(differ.diff_reports(self.before, self.refusal))
        self.assertEqual(out["refusal"], {"error": "no_project", "message": out["refusal"]["message"]})
        self.assertEqual(out["summary"], {"introduced": 0, "resolved": 0, "persisting": 0, "revealed": 0, "moved": 0})
        self.assertIsNone(out["first_to_fix"])

    def test_a_report_that_fails_without_saying_why_is_treated_the_same_way(self):
        silent = report.report_from_json_text('{"ok": false}')
        result = differ.diff_reports(self.before, silent)
        self.assertEqual((result.introduced, result.resolved), ((), ()))
        self.assertIsNone(result.refusal)


if __name__ == "__main__":
    unittest.main()
