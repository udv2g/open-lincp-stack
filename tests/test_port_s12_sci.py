# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the S12 SCI port's host tests (ports/s12-sci/): the classes live in tests/ports/s12-sci/ (`sci_port_tests.py`, `sci_port_checks.py`,
`sci_port_own.py`; a directory name with a hyphen cannot be a package, and the files are not named `test_*.py`) and are imported here so that
`python3 -m unittest discover -s tests` finds them, as `tests/test_port_s12x_xgate.py` does for the XGATE port."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "s12-sci"))

from sci_port_tests import *  # noqa: E402,F401,F403
from sci_port_checks import *  # noqa: E402,F401,F403
from sci_port_own import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
