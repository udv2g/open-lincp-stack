# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Shared helpers for the tests."""
import glob
import os
import re
import shutil
import subprocess
import tempfile

import _bootstrap  # noqa: F401  (side effect: sys.path)

HERE = _bootstrap.HERE
ROOT = _bootstrap.ROOT
FIXTURES = os.path.join(HERE, "fixtures")
BUS_LDF = os.path.join(FIXTURES, "bus.ldf")
DUAL_TOML = os.path.join(FIXTURES, "dual.toml")
SINGLE_TOML = os.path.join(FIXTURES, "single.toml")
CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")
STUBS = os.path.join(HERE, "stubs")
PATCHES = os.path.join(ROOT, "patches")
CDIR = os.path.join(HERE, "c")

from lingen.generate import generate  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(directory, name, text):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def line_of(text, needle, nth=1):
    """1-based line number of the nth line containing needle."""
    count = 0
    for i, line in enumerate(text.split("\n"), start=1):
        if needle in line:
            count += 1
            if count == nth:
                return i
    raise AssertionError("%r not found" % needle)


def generate_into(ldf_path, config_path, out_dir):
    return generate([ldf_path], config_path, out_dir)


def compilers():
    """C compilers found on this machine (names), in a stable order."""
    found = []
    for name in ("gcc", "clang"):
        path = shutil.which(name)
        if path:
            found.append(name)
    return found


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


class TempDir:
    def __enter__(self):
        self._td = tempfile.TemporaryDirectory(prefix="lingen-test-")
        return self._td.name

    def __exit__(self, *exc):
        self._td.cleanup()


_SAN_CACHE = {}


def sanitizer_flags(cc):
    """AddressSanitizer + UndefinedBehaviorSanitizer flags if this compiler can build and run with them, else []."""
    if cc not in _SAN_CACHE:
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer", "-g", "-O1"]
        with tempfile.TemporaryDirectory(prefix="lingen-san-") as d:
            src = os.path.join(d, "t.c")
            with open(src, "w") as fh:
                fh.write("int main(void) { volatile int a[2] = {0, 0}; return a[1]; }\n")
            exe = os.path.join(d, "t")
            ok = run([cc] + flags + [src, "-o", exe]).returncode == 0 and run([exe]).returncode == 0
        _SAN_CACHE[cc] = flags if ok else []
    return _SAN_CACHE[cc]


def patch_files():
    """The patches to the vendored core (patches/*.patch), in name order."""
    return sorted(glob.glob(os.path.join(PATCHES, "*.patch")))


def patch_names():
    """Names of the patches in patches/ as core.patches spells them (0003-s12-build-adaptations.patch is s12-build-adaptations)."""
    return [re.sub(r"^\d+-", "", os.path.basename(p))[: -len(".patch")] for p in patch_files()]


def patch_claim():
    """The core.patches line a configuration needs to build against a core with every patch applied (RV-D1-09)."""
    return "patches = [%s]\n" % ", ".join('"%s"' % n for n in patch_names())


def patch_macros():
    """-D flags telling C code which patches the core carries: 0001-commander-no-idle-sleep.patch becomes
    -DLIN_CORE_PATCH_COMMANDER_NO_IDLE_SLEEP=1 (so a bench scenario is a strict expected failure only on a stock core)."""
    out = []
    for p in patch_files():
        name = re.sub(r"^\d+-", "", os.path.basename(p))[: -len(".patch")]
        out.append("-DLIN_CORE_PATCH_%s=1" % name.upper().replace("-", "_"))
    return out


def core_copy(dest, patches=True):
    """Copy the vendored core's sources into dest (a build directory; upstream/ is never edited) and apply patches/*.patch.
    patches: True (all), False (none), or a list of number prefixes such as ["0001", "0003"] (those, in name order).
    Returns dest."""
    for sub in ("include", "coreapi", "transport", "diagnostic", "lowlevel"):
        shutil.copytree(os.path.join(CORE, sub), os.path.join(dest, sub))
    shutil.copyfile(os.path.join(CORE, "LICENSE"), os.path.join(dest, "LICENSE"))
    if patches:
        chosen = [p for p in patch_files() if patches is True or os.path.basename(p)[:4] in patches]
        for p in chosen:
            r = run(["patch", "-p1", "-s", "-d", dest, "-i", p])
            if r.returncode != 0:
                raise AssertionError("patch %s does not apply:\n%s%s" % (os.path.basename(p), r.stdout, r.stderr))
    return dest


def with_signal_flags(toml_text, mode):
    """The same configuration with signal_flags = mode on every real interface (default is "none", spec/config.md)."""
    import re as _re
    return _re.sub(r'(role\s*=\s*"\w+")', r'\1\nsignal_flags = "%s"' % mode, toml_text)
