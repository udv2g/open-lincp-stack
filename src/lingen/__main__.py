# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Command line:  python3 -m lingen --ldf FILE --config FILE --out DIR"""
import argparse
import sys

from . import __version__
from .diag import GenError
from .generate import generate


EXIT_INTERNAL = 70


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lingen", description="LIN-CP profile configuration generator")
    ap.add_argument("--ldf", action="append", default=[], metavar="FILE",
                    help="LDF (repeat when the interfaces use different LDFs; the config's 'ldf' key selects by file name)")
    ap.add_argument("--config", required=True, metavar="FILE", help="generator configuration (TOML)")
    ap.add_argument("--out", required=True, metavar="DIR", help="output directory")
    ap.add_argument("--verbose", action="store_true", help="also print informational lines (accepted deviations, model.md I)")
    ap.add_argument("--version", action="version", version="lin-tools " + __version__)
    args = ap.parse_args(argv)
    try:
        result = generate(args.ldf, args.config, args.out)
    except GenError as exc:
        print(exc, file=sys.stderr)
        return 1
    except Exception as exc:                     # a bug in the generator: one line, exit status 70 (spec/config.md section 6)
        print("internal error: %s: %s" % (type(exc).__name__, str(exc).replace("\n", " ")[:300]), file=sys.stderr)
        return EXIT_INTERNAL
    for text in result.warnings:
        print("warning: " + text, file=sys.stderr)
    if args.verbose:
        for text in result.infos:
            print("info: " + text, file=sys.stderr)
    for name in result.files:
        print("wrote %s/%s" % (args.out.rstrip("/"), name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
