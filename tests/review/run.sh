#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# Run every reproducer and print a table.   sh tests/review/run.sh [--strict] [ID ...]
cd "$(dirname "$0")/../.." && exec python3 -I tests/review/run_repros.py "$@"
