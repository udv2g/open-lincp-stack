# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Side file frames.json: every frame's ID, PID, length, publisher, subscribers and each signal's position.

The point of the file is that an ID is printed somewhere a test can compare it with the standard's table; the
frame tables in lin_cfg.c are only addressable by position.
"""
import json

from . import __version__


def build_frames_json(design, digest):
    ifaces = []
    for itf in design.interfaces:
        frames = []
        for tf in itf.frames:
            if tf.frame is None:
                frames.append({
                    "name": "MasterReq (go-to-sleep command)", "id": tf.frame_id, "pid": tf.pid, "length": 8,
                    "publisher": itf.bus.master, "subscribers": [], "response": tf.response,
                    "handle": None if itf.inert else tf.handle,
                    "buffer_offset": None, "flag_offset": None, "signals": [], "diagnostic": True})
                continue
            fr = tf.frame
            sigs = []
            by_inst = {id(i.placement): i for i in tf.instances}
            for p in fr.placements:
                inst = by_inst.get(id(p))
                sigs.append({
                    "name": p.signal.name,
                    "kind": "array" if p.signal.is_array else "scalar",
                    "width": p.signal.width,
                    "bit_offset": p.bit_offset,
                    "byte": p.byte,
                    "bit": p.shift,
                    "publisher": p.signal.publisher,
                    "subscribers": list(p.signal.subscribers),
                    "buffer_offset": None if itf.inert else tf.buf_offset + p.byte,
                    "flag_index": None if inst is None else inst.flag_index,
                    "accessible": inst is not None,
                })
            frames.append({
                "name": fr.name, "id": fr.frame_id, "pid": fr.pid, "length": fr.length,
                "publisher": fr.publisher, "subscribers": fr.subscribers, "response": tf.response,
                "handle": None if itf.inert else tf.handle,
                "buffer_offset": None if itf.inert else tf.buf_offset,
                "flag_offset": None if itf.inert else tf.flag_offset,
                "flag_count": None if itf.inert else tf.flag_count, "signals": sigs, "diagnostic": False})
        scheds = []
        for ts in itf.schedules:
            scheds.append({
                "name": ts.name, "handle": ts.handle, "kind": ts.kind,
                "slots": [{"frame": tf.frame.name if tf.frame else "go-to-sleep command", "id": tf.frame_id,
                           "ticks": ticks, "delay_ms": float(delay)} for (tf, ticks, delay, _l) in ts.slots]})
        ifaces.append({
            "name": itf.name, "node": itf.node, "role": itf.role, "inert": itf.inert,
            "handle": None if itf.inert else itf.index,
            "hardware_instance": itf.cfg.hardware, "baud": itf.baud,
            "time_base_us": itf.time_base_us,
            "time_base_ms": None if itf.time_base_ms is None else float(itf.time_base_ms),
            "declared_time_base_ms": float(itf.bus.time_base_ms),
            "frame_start": None if itf.inert else itf.frame_start,
            "schedule_start": None if itf.inert else itf.schedule_start,
            "frames": frames, "schedules": scheds})
    doc = {"generator": "lin-tools %s" % __version__, "inputs_sha256": digest, "interfaces": ifaces}
    return json.dumps(doc, indent=2, sort_keys=False) + "\n"
