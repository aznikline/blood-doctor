"""blood-doctor: a diagnostic loop companion for coding agents working with Blood.

Blood's `blood --json check` reports diagnostics as rendered strings. blood-doctor turns them
into structured data, tells an agent which error is new and which to fix first, and gates on
the result. It is a parsing and workflow layer: not a compiler, and not a correctness check.
"""

__version__ = "0.1.0"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_TOOL_ERROR = 2

__all__ = ["EXIT_FAILED", "EXIT_OK", "EXIT_TOOL_ERROR", "__version__"]
