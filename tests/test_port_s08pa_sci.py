# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the S08PA SCI port's host tests (ports/s08pa-sci/): the classes live in tests/ports/s08pa-sci/s08_model_tests.py (the part's model) and
s08_port_tests.py (the port on it: the lite bench and the port's own cases) (a directory name with a hyphen cannot be a package, and the files are not named
`test_*.py`) and are imported here so that `python3 -m unittest discover -s tests` finds them, as
tests/test_port_s12_sci.py does for the S12 SCI port."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "s08pa-sci"))

from s08_model_tests import *  # noqa: E402,F401,F403
from s08_port_tests import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
