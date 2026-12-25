"""What only POSIX can do, for the tests that need it: the reason a test is skipped on Windows."""

import sys

import pytest

NO_SIGNALS = "needs POSIX signals: on Windows os.kill with SIGINT or SIGTERM ends the process"
needs_signals = pytest.mark.skipif(sys.platform == "win32", reason=NO_SIGNALS)
