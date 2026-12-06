# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""What the port check knows of a port: its portspec (tests/ports/<port>/portspec.toml), its manifest (ports/<port>/MANIFEST.toml), its vendored tree (the manifest's
[[files]] flattened, which is what an integrator compiles) and the preprocessor's view of its configuration. Every check of tests/ports/common/ takes a Port, so a
check can be run on a scratch copy of the repository (the mutation tests do)."""
import os
import re
import shutil
import subprocess
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
import sys  # noqa: E402
if os.path.join(ROOT, "tests") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "tests"))
import support  # noqa: E402  (tests/support.py: CORE, the vendored open core; STUBS)

COMMENTS = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


def strip_comments(text):
    return COMMENTS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def cc():
    for name in ("cc", "clang", "gcc"):
        p = shutil.which(name)
        if p:
            return p
    return None


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


class Port(object):
    """a port of the repository at `root` (default: this checkout): `name` is a directory of ports/, or `spec` a portspec file of its own"""

    def __init__(self, name=None, root=ROOT, spec=None):
        self.root = root
        spec = spec or os.path.join(root, "tests", "ports", name, "portspec.toml")
        with open(spec, "rb") as fh:
            self.spec = tomllib.load(fh)
        self.spec_path = spec
        self.name = self.spec["name"]
        self.dir = os.path.join(root, "ports", self.spec.get("port_dir", self.name))
        # a second build of a port in a subdirectory (port_dir "<port>/<build>"): its own manifest and portspec; its documents are the port's
        self.top_dir = os.path.join(root, "ports", self.spec.get("port_dir", self.name).split("/")[0])
        mpath = os.path.join(self.dir, "MANIFEST.toml")
        self.manifest_path = mpath
        self.manifest = None
        if os.path.isfile(mpath) and self.spec.get("use_manifest", True):
            with open(mpath, "rb") as fh:
                self.manifest = tomllib.load(fh)

    def get(self, key, default=None):
        """a fact of the port: the manifest's (schema 2) if it has it, else the portspec's"""
        if self.manifest is not None and key in self.manifest:
            return self.manifest[key]
        return self.spec.get(key, default)

    def path(self, rel):
        return os.path.join(self.root, rel)

    def plan(self):
        """(vendored path, repository path) of every [[files]] entry"""
        out = []
        for g in (self.manifest or {}).get("files", []):
            for n in g["names"]:
                out.append(("%s/%s" % (g["to"], n), "%s/%s" % (g["from"], n)))
        return out

    def vendor(self, dest):
        """the vendored tree in dest (port/include, port/src, shims, stubs); returns dest"""
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        for to, frm in self.plan():
            os.makedirs(os.path.dirname(os.path.join(dest, to)), exist_ok=True)
            shutil.copy(self.path(frm), os.path.join(dest, to))
        return dest

    def own_sources(self):
        """the port's own C files (ports/<port>/include and src)"""
        out = []
        for sub in ("include", "src"):
            d = os.path.join(self.dir, sub)
            if os.path.isdir(d):
                out += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith((".c", ".h"))]
        return out

    def defines(self, extra=(), undef=()):
        return ["-D" + d for d in self.spec.get("defines", []) if d.split("=")[0] not in undef] + ["-D" + d for d in extra]

    def macros(self, unit, extra=(), undef=()):
        """the macros in force at the end of one of the vendored tree's units (cc -dM -E), as {name: body}; raises on a preprocessor error"""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            tree = self.vendor(os.path.join(d, "tree"))
            incs = ["-I" + os.path.join(tree, "port", "include"), "-I" + os.path.join(tree, "port", "src"), "-I" + self.path(self.spec["model"]),
                    "-I" + os.path.join(support.CORE, "include"), "-I" + support.STUBS]      # the core and its stand-ins are not the port: this checkout's
            r = run([cc(), "-dM", "-E"] + self.defines(extra, undef) + incs + [os.path.join(tree, "port", "src", unit)])
        if r.returncode != 0:
            raise RuntimeError("%s: %s" % (unit, r.stderr[:2000]))
        out = {}
        for line in r.stdout.splitlines():
            m = re.match(r"#define (\w+)(?:\([^)]*\))? ?(.*)$", line)
            if m:
                out[m.group(1)] = m.group(2).strip()
        return out


def resolve(macros, name, depth=8):
    """the body of a macro with object-like macros of its body replaced, as far as they go"""
    body = macros.get(name, "")
    for _ in range(depth):
        new = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: macros.get(m.group(0), m.group(0)) if m.group(0) != name else m.group(0), body)
        if new == body:
            break
        body = new
    return body
