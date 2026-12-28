"""The errors blood-doctor raises when it cannot produce a result.

Each carries a `code`: a short, stable name an agent can branch on (see README, "Exit codes").
Every one of them exits with status 2, which separates "blood-doctor could not run" from
"the check failed".
"""


class DoctorError(Exception):
    """Something blood-doctor could not do. `code` is machine-readable, `message` is for humans."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self):
        return {"code": self.code, "message": self.message}


class ReportError(DoctorError):
    """A check report could not be read or understood."""

    def __init__(self, message, code="invalid_report"):
        super().__init__(code, message)


class ToolError(DoctorError):
    """blood-doctor itself could not do what was asked: bad usage, a missing binary, a timeout."""


class UsageError(ToolError):
    """The command line itself was wrong; carries the usage text to print with it."""

    def __init__(self, parser, message):
        super().__init__("usage", message)
        self.usage = f"{parser.format_usage()}{parser.prog}: error: {message}\n"
