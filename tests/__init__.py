"""Test-suite package for blood-doctor.

Importing it points the saved-baseline store at a throwaway directory, so that no test can
write into the real one under the user's cache, whatever environment it runs in.
"""

import os
import tempfile

os.environ["BLOOD_DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="blood-doctor-tests-")
