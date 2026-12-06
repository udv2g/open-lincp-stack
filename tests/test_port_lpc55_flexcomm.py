# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the LPC55 FLEXCOMM port's host tests (ports/lpc55-flexcomm/): the classes live in tests/ports/lpc55-flexcomm/ (`fc_port_tests.py`, `fc_port_checks.py`, `fc_port_own.py`, `fc_port_mutations.py`, `fc_port_target.py`; a directory
name with a hyphen cannot be a package, and the files are not named `test_*.py`) and are imported here so that `python3 -m unittest discover -s tests` finds them, as
`tests/test_port_s12_sci.py` does for the S12 SCI port."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "lpc55-flexcomm"))

from fc_port_tests import *  # noqa: E402,F401,F403
from fc_port_checks import *  # noqa: E402,F401,F403
from fc_port_own import *  # noqa: E402,F401,F403
from fc_port_mutations import *  # noqa: E402,F401,F403
from fc_port_target import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
