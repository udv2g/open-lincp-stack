# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Entry point for the host tests of the S12 SCI port's lite build (ports/s12-sci/lite/, ports/s12-sci/LITE.md): the classes live in tests/ports/s12-sci/
(`sci_lite_tests.py`) and are imported here so that `python3 -m unittest discover -s tests` finds them. The open-core build's suite is
tests/test_port_s12_sci.py."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ports", "s12-sci"))

from sci_lite_tests import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    import unittest
    unittest.main()
