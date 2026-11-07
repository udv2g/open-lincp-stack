#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-09 (MINOR, patch/generator): core.patches is an unchecked claim: a build that lists the patch but links the stock core is silent

Claim: the generator takes core.patches = ["commander-no-idle-sleep"] on trust (spec/config.md, V-19 is not reported) and emits nothing the core could check:
lin_cfg.h carries no marker of the patch and lowlevel/lin.c cannot refuse a configuration that says 'patched'. A build that lists the patch and links the
stock core (a forgotten patch step in a build script, or a core update that dropped it) therefore has no warning anywhere, and the SE's
commander goes to bus sleep 32.8 s after it is parked in LIN_NULL_SCHEDULE (LP-8.4, G-9). The reproducer generates with the key present, links the stock core,
and parks the commander.
Reference: spec/config.md core.patches; patches/README.md; spec/lincp-profile.md LP-8.4
Run from the repository root: python3 -I tests/review/repro_RV-D1-09.py   (exit 1 while present; about 8 s)
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d1"))
import d1lib  # noqa: E402


def main():
    print(__doc__.splitlines()[2])
    base = d1lib.scratch()
    try:
        text = d1lib.read(d1lib.PAIR_TOML)
        assert "commander-no-idle-sleep" in text and "patches" in text      # the fixture's patch claim (later revisions list more patches)
        cfg = d1lib.write(base, "probe.toml", text)
        res = d1lib.generate_into(d1lib.BUS_LDF, cfg, os.path.join(base, "probe_gen"))
        print("generator warnings with the patch key present: %s" % (res.warnings or "none"))
        try:
            exe, _, _ = d1lib.build(os.path.join(base, "b"), text, [os.path.join(d1lib.HERE, "d1_pair.c")], patches=False, keep_patch_key=True, opt="-O2")
        except (AssertionError, SystemExit, OSError) as e:
            msg = str(e)
            print("build with a patch claim and the stock core: %s" % msg[-400:])
            if "claim" in msg.lower() or "patch" in msg.lower():
                print("fixed (exit 0): the build refuses a configuration that claims a patch the core lacks")
                return 0
            print("cannot build for another reason")
            return 2
        rc, out = d1lib.run_scenario(exe, "commander_parked_long", (40,))
        print("stock core linked, configuration claims the patch: commander_parked_long 40 -> exit %d" % rc)
        print(out.strip())
        if rc != 0 and not [w for w in res.warnings if "V-19" in w]:
            print("DEFECT PRESENT: the commander slept on the stock core and nothing said so (exit 1)")
            return 1
        print("fixed (exit 0)")
        return 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
