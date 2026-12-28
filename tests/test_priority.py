"""Choosing what to fix first (blood_doctor.priority)."""
import unittest

from blood_doctor import priority
from blood_doctor.diag_format import parse_diagnostic


def diag(code, file="src/a.blood", line=1, col=1, stage="check", item="pkg.f", message=None):
    """A located diagnostic the way Blood renders it."""
    detail = message or f"about {code}"
    return parse_diagnostic(f"[{stage}] rejected {code}: {detail} ({item}) at {file}:{line}:{col}")


def codes(diags):
    return [d.code for d in diags]


class OrderingTest(unittest.TestCase):
    def test_an_unresolved_call_or_signature_error_comes_before_a_type_mismatch(self):
        ordered = priority.sort_by_priority([diag("type_mismatch", "src/a.blood", 3), diag("service_wiring", "src/z.blood", 90)])
        self.assertEqual(codes(ordered), ["service_wiring", "type_mismatch"])

    def test_parse_errors_come_before_everything_in_later_stages(self):
        ordered = priority.sort_by_priority([diag("unhandled_failure", "src/a.blood", 3), diag("syntax_error", "src/z.blood", 90, stage="load")])
        self.assertEqual(codes(ordered), ["syntax_error", "unhandled_failure"])

    def test_within_one_class_the_earliest_file_and_line_wins(self):
        ordered = priority.sort_by_priority(
            [diag("type_mismatch", "src/b.blood", 1), diag("type_mismatch", "src/a.blood", 30), diag("type_mismatch", "src/a.blood", 4, col=9)]
        )
        self.assertEqual([(d.file, d.line) for d in ordered], [("src/a.blood", 4), ("src/a.blood", 30), ("src/b.blood", 1)])

    def test_a_blocked_caller_is_left_until_last(self):
        blocked = parse_diagnostic("[check] needs callee pkg.callee (pkg.caller) at src/a.blood:1:1")
        ordered = priority.sort_by_priority([blocked, diag("type_mismatch", "src/z.blood", 90)])
        self.assertEqual(codes(ordered), ["type_mismatch", "needs_callee"])

    def test_unlocated_diagnostics_sort_after_located_ones_of_the_same_class(self):
        loose = parse_diagnostic("[check] rejected type_mismatch: no position (pkg.f)")
        ordered = priority.sort_by_priority([loose, diag("type_mismatch", "src/z.blood", 90)])
        self.assertEqual(ordered[-1], loose)

    def test_ordering_is_stable_for_diagnostics_that_compare_equal(self):
        first = parse_diagnostic("[check] rejected type_mismatch: same (pkg.f) at src/a.blood:1:1")
        second = parse_diagnostic("[check] rejected type_mismatch: same (pkg.f) at src/a.blood:1:1 (expr 7)")
        self.assertEqual(priority.sort_by_priority([second, first]), [second, first])

    def test_input_is_not_mutated(self):
        diags = [diag("type_mismatch", "src/a.blood", 3), diag("service_wiring", "src/z.blood", 90)]
        before = list(diags)
        priority.sort_by_priority(diags)
        self.assertEqual(diags, before)

    def test_empty_and_single_lists(self):
        self.assertEqual(priority.sort_by_priority([]), [])
        self.assertIsNone(priority.first_to_fix([]))
        [only] = [diag("type_mismatch")]
        self.assertEqual(priority.first_to_fix([only]), only)


class RealCapturesTest(unittest.TestCase):
    def test_mixed_report_prefers_the_error_that_blocks_later_ones(self):
        from .support import raw_diagnostics

        diags = [parse_diagnostic(text) for text in raw_diagnostics("mixed")]
        # First by position is the type_mismatch in src/accounts.blood:14:5; it is not first by priority.
        first = priority.first_to_fix(diags)
        self.assertEqual((first.code, first.file, first.line, first.col), ("unhandled_failure", "src/api.blood", 4, 18))
        self.assertEqual(
            [(d.code, d.file, d.line) for d in priority.sort_by_priority(diags)],
            [
                ("unhandled_failure", "src/api.blood", 4),
                ("service_wiring", "src/api.blood", 9),
                ("type_mismatch", "src/accounts.blood", 14),
                ("use_after_move", "src/notify.blood", 11),
            ],
        )


if __name__ == "__main__":
    unittest.main()
