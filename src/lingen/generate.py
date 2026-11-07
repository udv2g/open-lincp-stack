# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Orchestration: read LDF(s) + config, validate, emit lin_cfg.h/.c, lin_app_names.h and frames.json."""
import hashlib
import os
import tempfile
from dataclasses import dataclass

from .config import parse_config_text
from .diag import GenError
from .emit_core import emit_header, emit_source
from .emit_json import build_frames_json
from .emit_names import emit_app_names
from . import emit_lite
from .ldf import parse_ldf_text
from .model import build_bus, build_design


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


# A test hook: called after validation and before anything is written. tests/test_round5.py sets it to force an internal error
# (T:exit_status_internal_error); it is None in every real run.
_HOOK_BEFORE_WRITE = None


def input_digest(ldf_raws, config_raw):
    """sha256 over the LDF bytes (in interface order) and the config bytes, length-prefixed; paths are not hashed."""
    h = hashlib.sha256()
    for raw in list(ldf_raws) + [config_raw]:
        h.update(len(raw).to_bytes(8, "big"))
        h.update(raw)
    return h.hexdigest()


def resolve_ldfs(config, ldf_paths):
    """Return (one LDF path per interface, warnings). ldf_paths are the --ldf arguments (possibly empty)."""
    out = []
    warnings = []
    cfg_dir = os.path.dirname(os.path.abspath(config.path))
    by_base = {}
    for p in ldf_paths:
        base = os.path.basename(p)
        if base in by_base and os.path.abspath(by_base[base]) != os.path.abspath(p):
            raise GenError(p, 1, "two --ldf files have the base name '%s' (%s and %s): the base name is what an interface's 'ldf' key selects, "
                                 "so it must be unique" % (base, by_base[base], p))
        by_base.setdefault(base, p)
    used = set()
    for ic in config.interfaces:
        key_line = ic.lines.get("ldf", ic.lines[""])
        if ic.ldf is None:
            if len(ldf_paths) == 1:
                out.append(ldf_paths[0])
                used.add(os.path.abspath(ldf_paths[0]))
                continue
            raise GenError(config.path, ic.lines[""],
                           "[interface.%s] has no 'ldf' key and %d --ldf files were given" % (ic.name, len(ldf_paths)))
        if ldf_paths:
            hit = by_base.get(os.path.basename(ic.ldf))
            if hit is None:
                raise GenError(config.path, key_line, "ldf '%s' is not among the --ldf files" % ic.ldf)
            out.append(hit)
            used.add(os.path.abspath(hit))
        else:
            out.append(os.path.join(cfg_dir, ic.ldf))
    for p in ldf_paths:
        if os.path.abspath(p) not in used:
            warnings.append("%s:1: this --ldf file is not selected by any interface of %s and is not used" % (p, config.path))
    return out, warnings


@dataclass
class Result:
    files: list
    warnings: list      # printed always
    infos: list         # printed only with --verbose (model.md severity I)


def _stage(out_dir, files):
    """Write every file under a temporary name in out_dir, then rename them all: on any failure no file of this run remains and the files of an
    earlier run are untouched; a reader never sees an empty or truncated file (RV-C2-02)."""
    try:
        os.makedirs(out_dir, exist_ok=True)
    except (OSError, ValueError) as exc:
        raise GenError(out_dir, 1, "cannot create the output directory: %s" % (getattr(exc, "strerror", None) or exc))
    staged = []
    try:
        for name, text in files.items():
            try:
                fd, tmp = tempfile.mkstemp(prefix="." + name + ".", suffix=".tmp", dir=out_dir)
            except (OSError, ValueError) as exc:
                raise GenError(os.path.join(out_dir, name), 1, "cannot write the output: %s" % (getattr(exc, "strerror", None) or exc))
            staged.append((tmp, os.path.join(out_dir, name)))
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        for _tmp, final in staged:                  # a target that cannot be replaced is found before anything is replaced
            if os.path.isdir(final):
                raise GenError(final, 1, "cannot write the output: it is a directory")
        previous = {}
        for _tmp, final in staged:
            if os.path.isfile(final):
                with open(final, "rb") as fh:
                    previous[final] = fh.read()
        done = []
        try:
            for tmp, final in staged:
                os.replace(tmp, final)
                done.append(final)
        except OSError:
            for final in done:                      # put the earlier generation back: no mixed generation
                if final in previous:
                    with open(final, "wb") as fh:
                        fh.write(previous[final])
                else:
                    os.unlink(final)
            raise
        staged = []
    except OSError as exc:
        raise GenError(out_dir, 1, "cannot write the output: %s" % (exc.strerror or exc))
    finally:
        for tmp, _final in staged:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def generate(ldf_paths, config_path, out_dir):
    """Run the generator. Returns a Result (files written, warnings, infos). Raises GenError on any input or output problem."""
    try:
        config_raw = _read(config_path)
    except (OSError, ValueError) as exc:
        raise GenError(config_path, 1, "cannot read the configuration: %s" % (getattr(exc, "strerror", None) or exc))
    config = parse_config_text(config_raw, config_path)
    chosen, notes = resolve_ldfs(config, ldf_paths)
    ldfs = {}
    buses = []
    raws = []
    for ic, path in zip(config.interfaces, chosen):
        key = os.path.abspath(path)
        if key not in ldfs:
            try:
                raw = _read(path)
            except (OSError, ValueError) as exc:
                raise GenError(config_path, ic.lines.get("ldf", ic.lines[""]),
                               "cannot read LDF %s: %s" % (path.replace("\0", "\\0"), getattr(exc, "strerror", None) or exc))
            ldfs[key] = build_bus(parse_ldf_text(raw, path))
        buses.append(ldfs[key])
        raws.append(ldfs[key].ldf.raw)
    design = build_design(config, buses)
    for text in notes:
        design.warn(text)
    digest = input_digest(raws, config_raw)
    if config.kind == "lite":
        lay = emit_lite.layouts(design)
        files = {
            "lite_cfg.h": emit_lite.emit_header(design, digest, lay),
            "lite_cfg.c": emit_lite.emit_source(design, digest, lay),
            "lin_app_names.h": emit_lite.emit_app_names(design, digest, lay),
            "frames.json": build_frames_json(design, digest),
        }
    else:
        files = {
            "lin_cfg.h": emit_header(design, digest),
            "lin_cfg.c": emit_source(design, digest),
            "lin_app_names.h": emit_app_names(design, digest),
            "frames.json": build_frames_json(design, digest),
        }
    if _HOOK_BEFORE_WRITE is not None:
        _HOOK_BEFORE_WRITE(files)
    _stage(out_dir, files)
    return Result(sorted(files), design.warnings, design.infos)
