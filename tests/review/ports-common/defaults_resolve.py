# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review check, independent of identity.py: resolve only the new switches of the shared engine to their defaults (unifdef), expand the new default macros
by token, drop comments, and compare each shared file's tokens with its base copy. What is left is every change a configuration outside identity.py's list
could still see.

    python3 -I tests/review/ports-common/defaults_resolve.py BASE [TIP] [--repo DIR]

Prints, per shared file, the remaining token differences (difflib opcodes) of the C code and, apart, of the preprocessor directives. Exit 0 when the C code
(every line that is not a directive) is token for token the base's, 1 otherwise; the directives left over (new macro definitions, and #if/#error lines that test
macros a port defines) are listed for the reader."""
import difflib
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
PAIRS = [("ports/s12x-xgate/include/" + f, "ports/common/engine/include/" + f) for f in ("linp_config.h", "linp_shared.h", "linp_engine.h", "linp_diag.h", "linp_proto.h")] + \
        [("ports/s12x-xgate/src/" + f, "ports/common/engine/src/" + f) for f in ("linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c")] + \
        [("ports/s12x-xgate/include/linp_sci_v5.h", "ports/common/hal/linp_sci_v5.h")]
DEFAULTS = ["LINP_DIRECT_CALL=0", "LINP_ROLES_RESPONDER=1", "LINP_ROLES_BOTH=3", "LINP_ROLE_SET=3", "LINP_ONE_INSTANCE=0", "LINP_COUNTERS=2",
            "LINP_HAS_BIT_ERROR=1", "LINP_HAS_BREAK_WINDOW=0", "LINP_CUT_DETECTOR=0", "LINP_CUT_RELOCK=1", "LINP_CUT_FE00=2", "LINP_CUT_FRAME=0",
            "LINP_EDGE_ACTIVITY=0", "LINP_IRQ_ONE_LEVEL=1", "LINP_IRQ_RAISED_DOORBELL=2"]
EXPAND = [(r"LINP_SCI_ACK\s*\(\s*p\s*,\s*([A-Z0-9_]+)\s*\)", r"LINP_WR(p, LINP_SCI_ASR1, \1)"), (r"LINP_SCI_SEQ_PUT\s*\(\s*p\s*,\s*b\s*\)", "LINP_WR(p, LINP_SCI_DRL, b)"),
          (r"LINP_TXB\s*\(\s*p\s*\)", "p->txb"), (r"LINP_RXB\s*\(\s*p\s*\)", "p->pend"), (r"LINP_SAT_INC2\b", "LINP_SAT_INC"), (r"LINP_SLOT_OF\s*\(\s*p\s*\)", "p->slot"),
          (r"LINP_NO_ID\b", "0U")]
TOKEN = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|\.?\d(?:[eEpP][+-]|[\w.])*|[A-Za-z_]\w*|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||##|\S')
COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*', re.S)


REPO = [ROOT]


def show(rev, path):
    return subprocess.run(["git", "-C", REPO[0], "show", "%s:%s" % (rev, path)], capture_output=True, text=True, check=True).stdout


def strip(text):
    return COMMENT.sub(lambda m: m.group(0) if m.group(0).startswith('"') else " ", text)


def part(text, directives):
    """the directive lines (with their continuations) or every other line"""
    lines = text.replace("\\\n", " ").splitlines()
    return "\n".join(l for l in lines if l.lstrip().startswith("#") == directives)


def main(argv):
    if "--repo" in argv:
        i = argv.index("--repo")
        REPO[0] = os.path.abspath(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    base, tip = argv[0], (argv[1] if len(argv) > 1 else "HEAD")
    left = 0
    for old, new in PAIRS:
        b = show(base, old)
        t = show(tip, new)
        r = subprocess.run(["unifdef", "-b"] + ["-D" + d for d in DEFAULTS] + ["-UNOTHING"], input=t, capture_output=True, text=True)
        if r.returncode not in (0, 1):
            print("%s: unifdef failed: %s" % (new, r.stderr))
            return 2
        t2 = strip(r.stdout)
        for pat, rep in EXPAND:
            t2 = re.sub(pat, rep, t2)
        for kind, keep in (("code", False), ("directives", True)):
            sb, st = part(strip(b), keep), part(t2, keep)
            tb, tt = TOKEN.findall(sb), TOKEN.findall(st)
            ops = [o for o in difflib.SequenceMatcher(None, tb, tt, autojunk=False).get_opcodes() if o[0] != "equal"]
            print("%s: %s: %d remaining difference(s)" % (new, kind, len(ops)))
            for tag, i1, i2, j1, j2 in ops:
                if kind == "code":
                    left += 1
                print("   %s base[%d:%d] %r -> tip %r" % (tag, i1, i2, " ".join(tb[i1:i2])[:200], " ".join(tt[j1:j2])[:400]))
    return 0 if left == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
