"""Which diagnostic to fix first.

Blood lists the root causes it found in source order, one per definition. They are usually
independent, so the order is mostly a matter of not wasting an agent's time. blood-doctor
ranks them by three rules, in this order:

1. A blocked caller comes last. `needs callee` means the fault is in another definition that
   was rejected earlier; nothing can be done at the caller until that one is fixed.
2. A fault that hides or blocks other diagnostics comes first, in two ranks:
   - a file that could not be read (anything reported at the `load` stage), because it hides
     every other fault in that file;
   - a fault that leaves a name, call, member or literal unresolved, or whose fix changes a
     definition's signature or wiring (`unhandled_failure`, `service_wiring`, ...). The
     compiler's later answers about that expression are guesses until it is fixed.
3. Otherwise the earliest by file, then line, then column. Faults with no location go last.

This is an ordering heuristic, not a dependency analysis: it cannot see that one fault causes
another, only which kind tends to. `gate` prints the whole ranked list when asked, so an agent
is never limited to the first choice.
"""

BLOCKED_CALLER_CODES = frozenset({"needs_callee"})

LOAD_STAGE = "load"

# Codes whose fix changes a definition's signature or wiring, or that leave a name, call,
# member or literal unresolved. Extend this set when a new Blood code fits that description.
BLOCKS_DOWNSTREAM_CODES = frozenset(
    {
        "argument_arity_mismatch",
        "ambiguous_provider",
        "convention_mismatch",
        "dot_call",
        "effect_kind_mismatch",
        "extern_signature",
        "invalid_error_type",
        "invalid_operator",
        "layer_service_mismatch",
        "missing_provider",
        "privacy_violation",
        "provider_cycle",
        "sealed_field_read",
        "second_class_closure",
        "service_wiring",
        "trait_impl",
        "type_argument",
        "typed_hole",
        "undeclared_dep",
        "undeclared_failure",
        "unknown_field",
        "unhandled_failure",
        "unbound_name",
        "untyped_literal",
    }
)

RANK_FILE_UNREADABLE = 0
RANK_BLOCKS_LATER = 1
RANK_OTHER = 2


def rank(diag):
    """How urgent a diagnostic's kind is, before its position is considered."""
    if not diag.parsed:
        return RANK_OTHER
    if diag.stage == LOAD_STAGE:
        return RANK_FILE_UNREADABLE
    return RANK_BLOCKS_LATER if diag.code in BLOCKS_DOWNSTREAM_CODES else RANK_OTHER


def priority_key(diag):
    """Sort key: smaller is more urgent. Diagnostics that compare equal keep their input order."""
    return (
        diag.code in BLOCKED_CALLER_CODES,
        rank(diag),
        diag.file is None,
        diag.file or "",
        diag.line or 0,
        diag.col or 0,
        diag.message,
    )


def sort_by_priority(diagnostics):
    """A new list, most urgent first. The input sequence is left as it is."""
    return sorted(diagnostics, key=priority_key)


def first_to_fix(diagnostics):
    """The diagnostic an agent should address first, or None when there is nothing to fix."""
    ranked = sort_by_priority(diagnostics)
    return ranked[0] if ranked else None
