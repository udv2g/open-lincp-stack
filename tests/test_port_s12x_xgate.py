# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the S12X port's host tests (ports/s12x-xgate/): the classes live in tests/ports/s12x-xgate/port_tests.py (a directory name with a
hyphen cannot be a package), and are imported here so that `python3 -m unittest discover -s tests` finds them."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "s12x-xgate"))

from port_tests import *  # noqa: E402,F401,F403
from port_checks import *  # noqa: E402,F401,F403
from port_own import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
