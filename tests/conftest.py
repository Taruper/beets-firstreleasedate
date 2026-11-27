"""Isolate the tests from any real beets setup.

beets reads its configuration (and library path) from ``BEETSDIR`` or the user's default config directory.
Point it at a fresh, empty temporary directory before beets is imported, so the tests never touch a real
``config.yaml`` or library database.
"""

import os
import shutil
import tempfile

_BEETSDIR = tempfile.mkdtemp(prefix="beets-firstreleasedate-tests-")
os.environ["BEETSDIR"] = _BEETSDIR


def pytest_unconfigure(config):
    shutil.rmtree(_BEETSDIR, ignore_errors=True)
