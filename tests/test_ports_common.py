# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the tests of the shared port skeleton (ports/common/): the classes live in tests/ports/common/ (a directory of the port suites, not a package),
and are imported here so that `python3 -m unittest discover -s tests` finds them."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "common"))

from engine_switches import *  # noqa: E402,F401,F403
from gcc_build import *  # noqa: E402,F401,F403
from lite_dc import *  # noqa: E402,F401,F403
from lite_two import *  # noqa: E402,F401,F403
from port_check_mutants import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
