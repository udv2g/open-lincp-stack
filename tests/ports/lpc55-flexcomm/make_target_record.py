# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Writes the raw logs of the LPC55 FLEXCOMM port's target build (tests/results/lpc55-flexcomm/<date>-<target>/, format in tests/results/README.md): the tool versions, the build log of every
configuration of fc_port_target.py with its linker map, the sizes, the vector table and the critical section as the image has them, what each object needs, the stack figures, and the image hashes.
RECORD.md is written by hand from them and SHA256SUMS by `sha256sum`. Run from the repository root on a machine with arm-none-eabi-gcc:

    python3 -I tests/ports/lpc55-flexcomm/make_target_record.py <empty output directory>

Nothing is flashed and no board is touched."""
import os
import platform
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import target_build as tb  # noqa: E402
from fc_port_target import CONFIGS  # noqa: E402


def write(out, name, text):
    with open(os.path.join(out, name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def shell(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return "$ %s\n%s%s[exit %d]\n" % (" ".join(cmd), r.stdout, r.stderr, r.returncode)


def main(out):
    assert tb.available(), "no arm-none-eabi-gcc"
    os.makedirs(out, exist_ok=True)
    assert not os.listdir(out), "the output directory must be empty"
    write(out, "tools.log", shell([tb.PREFIX + "gcc", "--version"]) + shell([tb.PREFIX + "gcc"] + tb.CPU + ["-print-multi-directory"]) + shell([tb.PREFIX + "ld", "--version"]) +
          shell([tb.PREFIX + "size", "--version"]) + shell([sys.executable, "--version"]) + "$ platform\n%s\n" % platform.platform())
    work = tempfile.mkdtemp(prefix="lpc55-record-")
    sizes_log = []
    results = []
    for i, (name, defs, opt, c90) in enumerate(CONFIGS):
        res = tb.build(os.path.join(work, "c%d" % i), port_defines=defs, opt=opt, c90_own=c90)
        results.append(res)
        write(out, "build-c%d.log" % i, "configuration %d: %s\ndefinitions: %s\noptimisation: %s, port's own files also as C90: %s\n\n%s\n" % (i, name, " ".join(res.defs), opt, c90, "\n".join(res.log)))
        text, data, bss = tb.sizes(res.elf)
        sizes_log.append("c%d  %-80s text %6d  data %4d  bss %5d  elf sha256 %s  bin sha256 %s\n" % (i, name, text, data, bss, tb.sha256(res.elf), tb.sha256(res.bin)))
    write(out, "sizes.log", "".join(sizes_log) + "\n(text = code and constants in flash, data = initialised data in flash and RAM, bss = RAM; flash budget %d bytes, RAM %d bytes)\n\n" % (tb.FLASH_BYTES, tb.RAM_BYTES) +
          shell([tb.PREFIX + "size", "-A", results[0].elf]))
    default = results[0]
    with open(default.map, encoding="utf-8") as fh:
        write(out, "image-c0.map.log", fh.read())
    write(out, "objects-c0.log", "\n".join("%-28s text %6d data %4d bss %5d" % (k, *v) for k, v in tb.object_sizes(default).items()) + "\n")
    sym = tb.symbols(default.elf)
    words = tb.vector_words(default)
    lines = ["vector table of the default image (configuration c0), read from image.bin; expected from the manual's numbers: %s" % default.expected, ""]
    for idx, w in enumerate(words):
        name = [n for n, a in sym.items() if (a | 1) == w and n not in ("vectors",)]
        lines.append("%3d  0x%08x  %s" % (idx, w, ",".join(name) if idx > 1 or idx == 1 else "initial stack pointer"))
    write(out, "vectors-c0.log", "\n".join(lines) + "\n")
    hal = tb.disassemble(default.objs["linp_hal_flexcomm.c"])
    write(out, "critical-section-c0.log", "\n".join(["linp_hal_irq_save:"] + tb.function_text(hal, "linp_hal_irq_save") + ["", "linp_hal_irq_restore:"] + tb.function_text(hal, "linp_hal_irq_restore")) + "\n")
    write(out, "needs-c0.log", "\n".join("%s: %s" % (n, " ".join(tb.undefined(default.objs[n]))) for n in tb.PORT_SOURCES) + "\n")
    rows = sorted(tb.stack_usage(default.out), key=lambda r: -r[1])
    chains = ["%s: %d bytes" % (r, tb.stack_chain(default.out, r)[0]) for r in ("LINP_isr_tick", "LINP_isr_fc0", "CallbackHandler")]
    write(out, "stack-c0.log", "static stack frames of the default image, largest first (function, bytes, kind, file):\n" + "\n".join("%s\t%d\t%s\t%s" % r for r in rows[:40]) + "\n\ndeepest chains over the resolved calls:\n" + "\n".join(chains) + "\n")
    write(out, "images.log", "".join("c%d  %s  image.elf %s\n    image.bin %s\n" % (i, CONFIGS[i][0], tb.sha256(r.elf), tb.sha256(r.bin)) for i, r in enumerate(results)))
    print("written to", out)


if __name__ == "__main__":
    main(sys.argv[1])
