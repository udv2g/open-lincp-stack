# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Run one long review job and write its verdict file: command, base commit, start and end UTC, counts, exit code, log path.

    python3 -I tests/review/lite/verdict_run.py --verdict VERDICT.json --log LOG [--counts JSON] -- COMMAND...

--counts names a JSON file the job writes (its pass / skip / fail counts or its summary); it is copied into the verdict when it exists."""
import datetime
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True


def utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv):
    i = argv.index("--")
    opts, cmd = argv[:i], argv[i + 1:]
    o = dict(zip(opts[0::2], opts[1::2]))
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    base = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    start = utc()
    with open(o["--log"], "w", encoding="utf-8") as log:
        rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=root).returncode
    doc = {"command": " ".join(cmd), "base_commit": base, "start_utc": start, "end_utc": utc(), "exit_code": rc, "log": os.path.abspath(o["--log"])}
    c = o.get("--counts")
    if c and os.path.exists(c):
        with open(c, encoding="utf-8") as fh:
            doc["counts"] = json.load(fh)
    os.makedirs(os.path.dirname(os.path.abspath(o["--verdict"])), exist_ok=True)
    with open(o["--verdict"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
