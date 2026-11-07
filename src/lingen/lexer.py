# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Tokenizer for the LIN description file language (LIN 2.2A, "Configuration Language").

Tokens: identifiers, integers (decimal / 0x hex), real numbers, double-quoted strings, and single-character
punctuation. Comments are // to end of line and /* ... */. Every token carries the line it starts on.
"""
import re
from fractions import Fraction

from .diag import GenError

IDENT, INT, REAL, STRING, PUNCT, EOF = "IDENT", "INT", "REAL", "STRING", "PUNCT", "EOF"

_PUNCT = "{};:,=+-"

_RE_WS = re.compile(r"[ \t\r\f\v]+")
_RE_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_RE_HEX = re.compile(r"0[xX][0-9A-Fa-f]+")
_RE_REAL = re.compile(r"(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+")
_RE_DEC = re.compile(r"[0-9]+")


MAX_NUMBER_CHARS = 40
MAX_EXPONENT = 30


def _check_size(text, line, filename):
    """Numbers in an LDF are small; refuse absurd ones early instead of building huge integers."""
    if len(text) > MAX_NUMBER_CHARS:
        raise GenError(filename, line, "number is out of range (more than %d characters)" % MAX_NUMBER_CHARS)
    m = re.search(r"[eE]([+-]?[0-9]+)$", text)
    if m and not text.lower().startswith("0x") and abs(int(m.group(1))) > MAX_EXPONENT:
        raise GenError(filename, line, "number '%s' is out of range (exponent beyond %d)" % (text, MAX_EXPONENT))


class Token:
    __slots__ = ("kind", "text", "line", "value")

    def __init__(self, kind, text, line, value=None):
        self.kind = kind
        self.text = text
        self.line = line
        self.value = value

    def __repr__(self):
        return "Token(%s, %r, line %d)" % (self.kind, self.text, self.line)


def tokenize(text, filename):
    """Return the list of tokens of an LDF, ending with an EOF token."""
    tokens = []
    pos = 0
    line = 1
    n = len(text)
    while pos < n:
        ch = text[pos]
        if ch == "\n":
            line += 1
            pos += 1
            continue
        m = _RE_WS.match(text, pos)
        if m:
            pos = m.end()
            continue
        if text.startswith("//", pos):
            end = text.find("\n", pos)
            pos = n if end < 0 else end
            continue
        if text.startswith("/*", pos):
            end = text.find("*/", pos + 2)
            if end < 0:
                raise GenError(filename, line, "unterminated comment")
            line += text.count("\n", pos, end)
            pos = end + 2
            continue
        if ch == '"':
            end = pos + 1
            while end < n and text[end] != '"':
                if text[end] == "\n":
                    raise GenError(filename, line, "unterminated string")
                end += 1
            if end >= n:
                raise GenError(filename, line, "unterminated string")
            tokens.append(Token(STRING, text[pos:end + 1], line, text[pos + 1:end]))
            pos = end + 1
            continue
        if "0" <= ch <= "9" or (ch == "." and pos + 1 < n and "0" <= text[pos + 1] <= "9"):      # ASCII digits only (RV-C1-04)
            m = _RE_HEX.match(text, pos)
            if m:
                _check_size(m.group(), line, filename)
                tokens.append(Token(INT, m.group(), line, int(m.group(), 16)))
                pos = m.end()
                continue
            m = _RE_REAL.match(text, pos)
            if m:
                _check_size(m.group(), line, filename)
                tokens.append(Token(REAL, m.group(), line, Fraction(m.group())))
                pos = m.end()
                continue
            m = _RE_DEC.match(text, pos)
            _check_size(m.group(), line, filename)
            tokens.append(Token(INT, m.group(), line, int(m.group())))
            pos = m.end()
            continue
        m = _RE_IDENT.match(text, pos)
        if m:
            tokens.append(Token(IDENT, m.group(), line))
            pos = m.end()
            continue
        if ch in _PUNCT:
            tokens.append(Token(PUNCT, ch, line))
            pos += 1
            continue
        raise GenError(filename, line, "unexpected character %r" % ch)
    tokens.append(Token(EOF, "", line))
    return tokens
