#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# One command for CI or a pre-push check, from the repository root:  sh tools/ci/run_all.sh
# The whole test suite: parser, validators, generator output, packing property test, fuzzing, compile tests, host bench, and the host suites
# of the four ports and the shared skeleton (tests/test_port_s12x_xgate.py, tests/test_port_s12_sci.py, tests/test_port_s12_sci_lite.py, tests/test_port_lpc55_flexcomm.py,
# tests/test_port_s08pa_sci.py and tests/test_ports_common.py are the entry points of the port suites).
set -e
cd "$(dirname "$0")/../.."
python3 -I -W error::ResourceWarning -m unittest discover -s tests "$@"
