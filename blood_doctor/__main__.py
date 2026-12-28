"""Run blood-doctor with `python -m blood_doctor`."""

import sys

if sys.version_info < (3, 11):  # the rest of the package uses syntax and names this Python lacks
    version = ".".join(str(part) for part in sys.version_info[:3])
    sys.exit(f"blood-doctor: needs Python 3.11 or newer, and this is Python {version}")

from .cli import main

sys.exit(main())
