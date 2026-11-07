# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Part 3 of the generator review: run the generator over real-world LDFs (read only, never copied into the repository)
with plausible configurations, and print what it refuses or warns about.

    python3 -I tests/review/c1/real_ldfs.py [DIRECTORY-WITH-THE-LDFS]

The directory is the argument or the environment variable LINTOOLS_APP_DIR (a directory holding J3068-1.ldf, J3068-1B.ldf, J3068-2-osb-LI0.ldf, J3068-2-osb-LI1.ldf,
J3068_20kbpsVer11_3.ldf, J3068_20kbpsVer11_3B.ldf: whichever of them exist are used). Without it the script prints SKIP and exits 3. Nothing is written except to a temporary directory.
"""
import glob
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("C1_LINGEN_SRC") or os.path.join(ROOT, "src")
sys.path.insert(0, SRC)

from lingen.diag import GenError  # noqa: E402
from lingen.generate import generate  # noqa: E402

DEFAULT_DIR = os.environ.get("LINTOOLS_APP_DIR")


def toml(li0=None, li1=None, core=""):
    t = core
    for name, spec in (("LI0", li0), ("LI1", li1)):
        if spec:
            t += "[interface.%s]\n%s\n" % (name, spec)
    return t


M, EV, CABLE = "EVSE_Master", "VehicleAC_charger_slave", "Cable_Slave"


def cmd(hw, extra="", ldf=None):
    return 'node = "%s"\nrole = "commander"\nhardware = %d\n%s%s' % (M, hw, extra, ('ldf = "%s"\n' % ldf) if ldf else "")


def rsp(node, hw, extra="", ldf=None):
    return 'node = "%s"\nrole = "responder"\nhardware = %d\n%s%s' % (node, hw, extra, ('ldf = "%s"\n' % ldf) if ldf else "")


def inert(node, role, ldf=None):
    return 'node = "%s"\nrole = "%s"\ninert = true\n%s' % (node, role, ('ldf = "%s"\n' % ldf) if ldf else "")


def cases(d):
    L = {n: os.path.join(d, n) for n in ("J3068-1.ldf", "J3068-1B.ldf", "J3068-2-osb-LI0.ldf", "J3068-2-osb-LI1.ldf",
                                         "J3068_20kbpsVer11_3.ldf", "J3068_20kbpsVer11_3B.ldf") if os.path.exists(os.path.join(d, n))}
    out = []
    for name, path in L.items():
        out.append((name, "commander, time base = declared 1 ms", [path], toml(cmd(0))))
        out.append((name, "commander, time_base_ms = 1.0833 (an application's timer tick)", [path], toml(cmd(0, "time_base_ms = 1.0833\n"))))
        out.append((name, "commander, time_base_ms = 1.08", [path], toml(cmd(0, "time_base_ms = 1.08\n"))))
        out.append((name, "responder EV (VehicleAC_charger_slave)", [path], toml(rsp(EV, 0))))
        out.append((name, "responder cable slave", [path], toml(rsp(CABLE, 0))))
        out.append((name, "two commanders on one LDF, 1.0833", [path], toml(cmd(0, "time_base_ms = 1.0833\n"), cmd(1, "time_base_ms = 1.0833\n"))))
        out.append((name, "two responders on one LDF", [path], toml(rsp(EV, 0), rsp(EV, 1))))
        out.append((name, "commander + inert commander (single channel)", [path], toml(cmd(0), inert(M, "commander"))))
        out.append((name, "commander + inert, patch declared, 1.0833", [path],
                    toml(cmd(0, "time_base_ms = 1.0833\n"), inert(M, "commander"), core='[core]\npatches = ["commander-no-idle-sleep"]\nprofile_checks = "warn"\n')))
        out.append((name, "mixed: commander LI0, responder LI1", [path], toml(cmd(0), rsp(EV, 1))))
        out.append((name, "mixed: responder LI0, commander LI1", [path], toml(rsp(EV, 0), cmd(1))))
    if "J3068-2-osb-LI0.ldf" in L and "J3068-2-osb-LI1.ldf" in L:
        a, b = os.path.basename(L["J3068-2-osb-LI0.ldf"]), os.path.basename(L["J3068-2-osb-LI1.ldf"])
        out.append(("J3068-2-osb-LI0/LI1", "two commanders, one LDF per interface, 1.0833",
                    [L["J3068-2-osb-LI0.ldf"], L["J3068-2-osb-LI1.ldf"]],
                    toml(cmd(0, "time_base_ms = 1.0833\n", ldf=a), cmd(1, "time_base_ms = 1.0833\n", ldf=b))))
        out.append(("J3068-2-osb-LI0/LI1", "two commanders, one LDF per interface, declared base",
                    [L["J3068-2-osb-LI0.ldf"], L["J3068-2-osb-LI1.ldf"]], toml(cmd(0, ldf=a), cmd(1, ldf=b))))
    return out


def main(argv):
    d = argv[1] if len(argv) > 1 else DEFAULT_DIR
    if not d or not os.path.isdir(d) or not cases(d):
        print("SKIP: no real-world LDFs (give the directory as the argument or in LINTOOLS_APP_DIR)")
        return 3
    n = 0
    for (name, label, ldfs, tml) in cases(d):
        n += 1
        with tempfile.TemporaryDirectory(prefix="c1real-") as t:
            cfg = os.path.join(t, "gen.toml")
            with open(cfg, "w") as fh:
                fh.write(tml)
            try:
                res = generate(ldfs, cfg, os.path.join(t, "out"))
                msg = "ok  warnings=%d infos=%d" % (len(res.warnings), len(res.infos))
                for w in res.warnings:
                    msg += "\n        W: " + w.replace(t, "<tmp>").replace(d, "<ldfs>")[:260]
            except GenError as exc:
                msg = "REFUSED: " + str(exc).replace(t, "<tmp>").replace(d, "<ldfs>")[:400]
        print("%-22s %-62s %s" % (name, label, msg))
    print("%d runs" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
