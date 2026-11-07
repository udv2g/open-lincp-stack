# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Errors that always carry a file name and a line number."""

PROFILE_PREFIX = "unsupported (outside the LIN-CP profile): "


class GenError(Exception):
    """A problem in an input file. str() is '<file>:<line>: <message>'."""

    def __init__(self, file, line, message):
        super().__init__(message)
        self.file = file
        self.line = line
        self.message = message

    def __str__(self):
        return "%s:%d: %s" % (self.file, self.line, self.message)


class UnsupportedError(GenError):
    """A construct outside the LIN-CP profile. Never ignored silently."""

    def __init__(self, file, line, construct):
        super().__init__(file, line, PROFILE_PREFIX + construct)
        self.construct = construct
