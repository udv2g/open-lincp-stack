#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Regenerate patches/*.patch from the edits below, in name order, each as the difference between the cumulative state before and after.

    python3 -I tools/patches/build_patches.py [--check] [OUTDIR]

The patch files in patches/ are the source of truth (the build applies them); this script is how they were written, so that a patch can
be revised against the state its predecessors leave (a later patch must apply after the earlier ones in name order, and the
context of each hunk depends on them). It copies the vendored snapshot, applies each edit, and writes `diff -u` output with the header
text kept here. With --check it writes nothing into patches/ and exits 1 if the generated files differ from the committed ones.
Standard library only."""
import difflib
import hashlib
import os
import shutil
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")
SUBDIRS = ("include", "coreapi", "transport", "diagnostic", "lowlevel")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def replace_once(path, old, new):
    text = read(path)
    if text.count(old) != 1:
        raise SystemExit("%s: expected exactly one occurrence of %r, found %d" % (path, old[:70], text.count(old)))
    write(path, text.replace(old, new, 1))


def add_markers(tree, name):
    """The two marker macros of a patch (RV-D1-09): the core announces LIN_CORE_CARRIES_<X> in lin.h (lin_cfg.c refuses a claim the core does
    not announce) and lin.c refuses to compile without LIN_CFG_CLAIMS_<X> from the generated lin_cfg.h."""
    upper = name.upper().replace("-", "_")
    lin_h = os.path.join(tree, "include", "lin.h")
    text = read(lin_h)
    anchor = '#include "lin_driver.h"\n'
    assert anchor in text
    intro = ""
    if "LIN_CORE_CARRIES_" not in text:
        intro = ("\n/* lin-tools core patches carried by this copy (patches/README.md). lin_cfg.c refuses a configuration that claims a patch\n"
                 " * this file does not announce (core.patches in the generator configuration). */\n")
        text = text.replace(anchor, anchor + intro + "#define LIN_CORE_CARRIES_%s 1U\n" % upper, 1)
    else:
        last = text.rindex("#define LIN_CORE_CARRIES_")
        end = text.index("\n", last) + 1
        text = text[:end] + "#define LIN_CORE_CARRIES_%s 1U\n" % upper + text[end:]
    write(lin_h, text)
    lin_c = os.path.join(tree, "lowlevel", "lin.c")
    text = read(lin_c)
    anchor = '#include "lin.h"\n'
    assert anchor in text
    block = ("\n/* lin-tools patch %s: the generator configuration must claim it (core.patches), so that what the generator\n"
             " * reports matches this core (RV-D1-09). */\n#ifndef LIN_CFG_CLAIMS_%s\n"
             '#error "core patch %s is applied: add it to core.patches of the generator configuration"\n#endif\n') % (name, upper, name)
    if "LIN_CFG_CLAIMS_" in text:
        last = text.rindex("#endif\n", 0, text.index("/*****", text.index("LIN_CFG_CLAIMS_")))
        end = last + len("#endif\n")
        text = text[:end] + block + text[end:]
    else:
        text = text.replace(anchor, anchor + block, 1)
    write(lin_c, text)


# ---------------------------------------------------------------------------------------------------------------------
# the patches, in name order: (file stem, name for core.patches, header text, edit function)
PATCHES = []


def patch(stem, name, header):
    def deco(fn):
        PATCHES.append((stem, name, header, fn))
        return fn
    return deco


H1 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0001] lowlevel/lin.c: a commander never enters bus sleep by inactivity

SPDX-License-Identifier: BSD-3-Clause (this change; the patched file keeps NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-8.4 (LIN 2.6.3 and ISO 17987-2 5.4 put automatic sleep on slave nodes only; J3068 10.1.1.2 says when the SE sleeps).
Gap closed: G-9. `lin_lld_timeout_service` supervised bus inactivity on every node in state IDLE and, when the counter
ran out (at most 65535 ticks, 32.8 s at 500 us), put the node to sleep. Our SE parks in LIN_NULL_SCHEDULE for hours
whenever no EV is connected, so a commander would sleep after 32.8 s.
Change: the idle supervision runs only when the interface's function is LIN_SLAVE. Nothing else moves; a slave behaves as before.
Also: the marker macros (RV-D1-09): include/lin.h announces LIN_CORE_CARRIES_COMMANDER_NO_IDLE_SLEEP, lin.c refuses to compile unless the
generated lin_cfg.h defines LIN_CFG_CLAIMS_COMMANDER_NO_IDLE_SLEEP (core.patches = ["commander-no-idle-sleep"]).
Test: bench scenario commander_no_idle_sleep (tests/bench/bench_pair.c) passes with this patch and fails on the stock core
(BenchStockCoreControl in tests/test_bench.py); tests/test_patches.py checks that the patch applies and stays small, and records its digest
(patches/SHA256SUMS).
Apply: patch -p1 in a copy of upstream/mcux-lin_stack (the tests and the build scripts do it into a build directory;
upstream/ itself is never edited).
---
"""


@patch("0001-commander-no-idle-sleep", "commander-no-idle-sleep", H1)
def edit_0001(tree):
    replace_once(
        os.path.join(tree, "lowlevel", "lin.c"),
        "            if (!(prot_state_ptr->idle_timeout_cnt-- > 0U))\n",
        "            /* lin-tools patch 0001 (spec/lincp-profile.md LP-8.4): only a slave supervises bus inactivity; a commander\n"
        "             * parked in the NULL schedule never goes to sleep by itself. */\n"
        "            if (((bool)LIN_SLAVE == g_lin_protocol_user_cfg_array[iii].function) &&\n"
        "                !(prot_state_ptr->idle_timeout_cnt-- > 0U))\n")
    add_markers(tree, "commander-no-idle-sleep")


# ---------------------------------------------------------------------------------------------------------------------
H2 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0002] a commander's frame flag appears with its data, not before

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-6.1 and gap G-10 (LIN 2.2A 7.2.3 with 2.2.4: a flag is set when the frame is considered received, which for a
master is at the next time base tick). Review defect RV-D1-01.
Gap closed: G-10. A commander copies a received frame into the signal buffer at the next l_sch_tick (lin_master_update_signal), but the frame flag was set at
RX completion, up to one time base earlier: an application that reads the flag between the two saw the flag set and the previous frame's data (19.9 % of the
frames at an application's 1.083 ms tick and call order).
Change: lin_update_rx sets the frame flag at once only on a responder (whose data is already in place); on a commander it records the frame index in
lin_master_data_t.frame_flag_index, and lin_master_update_signal, in the same l_sch_tick call that copies the data, sets the flag after the copy. Signal flags
already waited for the tick; nothing else about flags changes (they are cleared only by the application). A responder behaves as before.
Also: the marker macros (RV-D1-09): include/lin.h announces LIN_CORE_CARRIES_COMMANDER_FLAG_AFTER_DATA, lin.c refuses to compile unless the generated
lin_cfg.h defines LIN_CFG_CLAIMS_COMMANDER_FLAG_AFTER_DATA (core.patches = ["commander-flag-after-data"]).
Test: bench scenario flag_implies_data (tests/bench/bench_pair.c): the application reads the flag and the signal in an application's order, before l_sch_tick, at every
tick phase: no flag without its data; it fails on the stock core (BenchStockCoreControl in tests/test_bench.py).
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0002-commander-flag-after-data", "commander-flag-after-data", H2)
def edit_0002(tree):
    replace_once(os.path.join(tree, "include", "lin.h"),
                 "    l_u8 flag_size;                     /*!< Flag size */\n",
                 "    l_u8 flag_size;                     /*!< Flag size */\n"
                 "    l_u8 frame_flag_index;              /*!< Frame flag waiting for its data (0xFF: none), lin-tools patch 0002 */\n")
    proto = os.path.join(tree, "coreapi", "lin_common_proto.c")
    replace_once(proto,
                 "        /* Update rx frame flag */\n        g_lin_frame_flag_handle_tbl[frame_index] = true;\n\n        if ((bool)LIN_SLAVE == prot_user_config_ptr->function)\n        {\n",
                 "        if ((bool)LIN_SLAVE == prot_user_config_ptr->function)\n        {\n"
                 "            /* Update rx frame flag: the responder's data is in place (lin-tools patch 0002 keeps this order) */\n"
                 "            g_lin_frame_flag_handle_tbl[frame_index] = true;\n")
    replace_once(proto,
                 "            master_data_ptr->flag_size   = prot_user_config_ptr->frame_tbl_ptr[frame_index].flag_size;\n",
                 "            master_data_ptr->flag_size   = prot_user_config_ptr->frame_tbl_ptr[frame_index].flag_size;\n"
                 "            /* lin-tools patch 0002: the commander's frame flag waits for its data; l_sch_tick sets it after the copy */\n"
                 "            master_data_ptr->frame_flag_index = frame_index;\n")
    api = os.path.join(tree, "coreapi", "lin_common_api.c")
    replace_once(api,
                 "        master_data_ptr->frm_offset = 0xFFFFU;\n    }\n",
                 "        master_data_ptr->frm_offset = 0xFFFFU;\n    }\n\n"
                 "    if (master_data_ptr->frame_flag_index != 0xFFU)\n    {\n"
                 "        /* lin-tools patch 0002: the frame flag appears after the data it stands for, in the same call */\n"
                 "        g_lin_frame_flag_handle_tbl[master_data_ptr->frame_flag_index] = true;\n"
                 "        master_data_ptr->frame_flag_index = 0xFFU;\n    }\n")
    replace_once(api,
                 "            master_data_ptr->flag_size                   = 0x00U;\n",
                 "            master_data_ptr->flag_size                   = 0x00U;\n"
                 "            master_data_ptr->frame_flag_index            = 0xFFU;\n")
    add_markers(tree, "commander-flag-after-data")


# the DEV_ASSERT moves of patch 0003 --------------------------------------------------------------------------------------
H3 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0003] lowlevel/lin.c, coreapi/lin_common_api.c: asserts below the declarations (S12(X) build)

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-12.2 and gap G-7 item 3 (the core builds with the HC12 compiler).
Gap closed: G-7 item 3 (review defect RV-A-04). CodeWarrior for S12(X) 5.2 accepts no declaration after a statement (C90), and 17 functions
of these two files start with DEV_ASSERT (a statement) and declare their locals after it; the build had to delete the assertions with sed
in a scratch copy, which also deleted the three that precede no declaration.
Change: in every one of those 17 functions the assertion moves below the declarations, unchanged. Where a declaration's initialiser reads a
table at the interface index (lin_lld_timeout_service, l_ifc_goto_sleep) the declaration is split from the initialisation, so that the
assertion still runs before the read. No assertion is removed and no behaviour changes.
Also: the marker macros (RV-D1-09): include/lin.h announces LIN_CORE_CARRIES_S12_BUILD_ADAPTATIONS, lin.c refuses to compile unless the
generated lin_cfg.h defines LIN_CFG_CLAIMS_S12_BUILD_ADAPTATIONS (core.patches = ["s12-build-adaptations"]).
Test: tests/test_patches.py compiles the stock and the patched files with -Wdeclaration-after-statement (stock: 17 warnings, patched: none)
and the bench runs with live assertions (tests/stubs/fsl_common.h, LIN_STUB_LIVE_ASSERT=1); the build script of the HC12 build applies the
patches instead of deleting the lines, and the S12(X) compile is clean.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


def _move_asserts(path, funcs):
    import re
    text = read(path).split("\n")
    for name, spec in funcs.items():
        idx = [i for i, l in enumerate(text) if re.match(r"^[A-Za-z_][\w \*]*\b%s\(" % re.escape(name), l)]
        assert len(idx) == 1, (name, idx)
        i = idx[0]
        assert text[i + 1] == "{", name
        j = i + 2
        asserts = []
        while text[j].lstrip().startswith("DEV_ASSERT"):
            asserts.append(text[j])
            j += 1
        assert asserts, name
        blank = text[j] == ""
        del text[i + 2: j + (1 if blank else 0)]
        if "split" in spec:
            old_lines, new_decls, new_assigns = spec["split"]
            k = i + 2
            while text[k] != old_lines[0]:
                k += 1
            assert text[k:k + len(old_lines)] == old_lines, (name, text[k:k + len(old_lines)])
            text[k:k + len(old_lines)] = new_decls
        k = i + 2
        while text[k] != spec["anchor"]:
            k += 1
            assert k < i + 60, (name, spec["anchor"])
        text[k + 1:k + 1] = [""] + asserts + (spec["split"][2] if "split" in spec else [])
    write(path, "\n".join(text))


@patch("0003-s12-build-adaptations", "s12-build-adaptations", H3)
def edit_0003(tree):
    std = {"anchor": "    l_u8 retVal = (l_u8)LIN_LLD_ERROR;"}
    _move_asserts(os.path.join(tree, "lowlevel", "lin.c"), {
        "lin_lld_init": {"anchor": "    static l_u8 lin_lld_response_buffer[LIN_NUM_OF_IFCS][10];"},
        "lin_lld_deinit": dict(std),
        "lin_lld_get_state": {"anchor": "    l_u8 retVal;"},
        "lin_lld_tx_header": {"anchor": "    l_u8 retVal                          = (l_u8)LIN_LLD_ERROR;"},
        "lin_lld_tx_wake_up": dict(std),
        "lin_lld_int_enable": dict(std),
        "lin_lld_int_disable": dict(std),
        "lin_lld_ignore_response": dict(std),
        "lin_lld_set_low_power_mode": dict(std),
        "lin_lld_set_response": {"anchor": "    const l_u8 *buffer;"},
        "lin_lld_rx_response": dict(std),
        "lin_lld_timeout_service": {
            "anchor": "    l_u8 index;",
            "split": ([
                "    l_u32 lin_hardware_instance          = g_lin_virtual_ifc[iii];",
                "    lin_state_t linState                 = s_lin_state_array[iii];",
                "    lin_protocol_state_t *prot_state_ptr = &g_lin_protocol_state_array[iii];",
                "    l_u8 index;"],
                ["    l_u32 lin_hardware_instance;",
                 "    lin_state_t linState;",
                 "    lin_protocol_state_t *prot_state_ptr;",
                 "    l_u8 index;"],
                ["    lin_hardware_instance = g_lin_virtual_ifc[iii];",
                 "    linState              = s_lin_state_array[iii];",
                 "    prot_state_ptr        = &g_lin_protocol_state_array[iii];"])},
    })
    _move_asserts(os.path.join(tree, "coreapi", "lin_common_api.c"), {
        "l_sch_set": {"anchor": "    const lin_protocol_user_config_t *prot_user_config_ptr = &g_lin_protocol_user_cfg_array[iii];"},
        "l_sch_tick": {"anchor": "    lin_master_data_t *master_data_ptr;"},
        "l_ifc_goto_sleep": {
            "anchor": "    lin_master_data_t *master_data_ptr;",
            "split": ([
                "    const lin_protocol_user_config_t *prot_user_config_ptr = &g_lin_protocol_user_cfg_array[iii];",
                "    lin_master_data_t *master_data_ptr = &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];"],
                ["    const lin_protocol_user_config_t *prot_user_config_ptr;",
                 "    lin_master_data_t *master_data_ptr;"],
                ["    prot_user_config_ptr = &g_lin_protocol_user_cfg_array[iii];",
                 "    master_data_ptr      = &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];"])},
        "l_ifc_init": {"anchor": "    l_bool ret_val;"},
        "l_ifc_read_status": {"anchor": "    lin_protocol_state_t *prot_state_ptr = &g_lin_protocol_state_array[iii];"},
    })
    add_markers(tree, "s12-build-adaptations")


# ---------------------------------------------------------------------------------------------------------------------
H4 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0004] driver-event guards: foreign ids and a failed init touch no table

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-11.3 (an event naming an id the node does not own is ignored) and LP-11.10 (a failed l_ifc_init returns non-zero and
leaves every other call on the interface a safe no-op), gap G-12. Review defects RV-D1-03 and RV-D1-04.
Gap closed: G-12. (a) lin_get_frame_index returns 0xFF for an id the node does not own; lin_update_tx and lin_handle_error used it unchecked as an index (a TX
completion for a foreign id wrote element 255 of the frame flag table, an error event read element 255 of the frame table). (b) A failed l_ifc_init left
master_data.schedule_start_entry_ptr NULL, and l_sch_set stored through it (a write at 0 + schedule handle: the register block on the S12X).
Change: (a) lin_pid_resp_callback_handler returns at once for a completion or error event whose id is not 0xFF ("no id") and not in the node's table: no
table indexed, no state or flag changed; the idle count (reloaded by lowlevel/lin.c after every callback) is not affected. lin_handle_error also stops indexing
the frame table with 0xFF for an event without an id. (b) l_sch_set, l_sch_tick and l_ifc_goto_sleep return at once when the interface's
schedule_start_entry_ptr is NULL, i.e. before a successful l_ifc_init.
Also: the marker macros (RV-D1-09): LIN_CORE_CARRIES_DRIVER_EVENT_GUARDS / LIN_CFG_CLAIMS_DRIVER_EVENT_GUARDS (core.patches = ["driver-event-guards"]).
Test: bench scenarios foreign_id_event_ignored and failed_init_safe (tests/bench/bench_pair.c) fail on the stock core and pass with this patch.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0004-driver-event-guards", "driver-event-guards", H4)
def edit_0004(tree):
    proto = os.path.join(tree, "coreapi", "lin_common_proto.c")
    replace_once(proto,
                 "void lin_pid_resp_callback_handler(l_ifc_handle iii, const lin_lld_event_id_t event_id, l_u8 id)\n{\n    switch (event_id)\n",
                 "void lin_pid_resp_callback_handler(l_ifc_handle iii, const lin_lld_event_id_t event_id, l_u8 id)\n{\n"
                 "    /* lin-tools patch 0004: an event that names an id this node does not own is ignored (0xFF means: no id); nothing is indexed or changed */\n"
                 "    if (((event_id == LIN_LLD_TX_COMPLETED) || (event_id == LIN_LLD_RX_COMPLETED) || (event_id == LIN_LLD_PID_ERR) ||\n"
                 "         (event_id == LIN_LLD_FRAME_ERR) || (event_id == LIN_LLD_CHECKSUM_ERR) || (event_id == LIN_LLD_READBACK_ERR) ||\n"
                 "         (event_id == LIN_LLD_NODATA_TIMEOUT) || (event_id == LIN_LLD_LAST_RESPONSE_SHORT_ERR)) &&\n"
                 "        (id != 0xFFU) && (lin_get_frame_index(iii, id) == 0xFFU))\n"
                 "    {\n        return;\n    }\n\n"
                 "    switch (event_id)\n")
    # an error event without an id: do not index the frame table with 0xFF
    replace_once(proto,
                 "            if (LIN_FRM_EVNT == prot_user_config_ptr->frame_tbl_ptr[frame_index].frm_type)\n",
                 "            if ((0xFFU != frame_index) && (LIN_FRM_EVNT == prot_user_config_ptr->frame_tbl_ptr[frame_index].frm_type))\n")
    replace_once(proto,
                 "            if (prot_state_ptr->error_in_response == 1U)\n            {\n                lin_update_err_signal(iii, frame_index);\n",
                 "            if ((prot_state_ptr->error_in_response == 1U) && (0xFFU != frame_index))\n            {\n                lin_update_err_signal(iii, frame_index);\n")
    api = os.path.join(tree, "coreapi", "lin_common_api.c")
    replace_once(api,
                 "            l_u8 tmp_entry = entry;\n            lin_master_data_t *master_data_ptr =\n                &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];\n",
                 "            l_u8 tmp_entry = entry;\n            lin_master_data_t *master_data_ptr =\n                &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];\n"
                 "            if (NULL == master_data_ptr->schedule_start_entry_ptr)\n            {\n"
                 "                return; /* lin-tools patch 0004: l_ifc_init has not succeeded: a safe no-op */\n            }\n")
    replace_once(api,
                 "        master_data_ptr = &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];\n\n        lin_master_update_signal(iii);\n",
                 "        master_data_ptr = &g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle];\n"
                 "        if (NULL == master_data_ptr->schedule_start_entry_ptr)\n        {\n"
                 "            return 0U; /* lin-tools patch 0004: l_ifc_init has not succeeded: a safe no-op */\n        }\n\n        lin_master_update_signal(iii);\n")
    replace_once(api,
                 "    if (prot_user_config_ptr->function == (bool)LIN_MASTER)\n    {\n        /* Set active schedule as GOTO_SLEEP_SCHEDULE */\n",
                 "    if ((prot_user_config_ptr->function == (bool)LIN_MASTER) && (NULL != master_data_ptr->schedule_start_entry_ptr))\n    {\n"
                 "        /* lin-tools patch 0004: before a successful l_ifc_init this is a safe no-op */\n        /* Set active schedule as GOTO_SLEEP_SCHEDULE */\n")
    add_markers(tree, "driver-event-guards")


# ---------------------------------------------------------------------------------------------------------------------
H5 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0005] sleep and idle: own wake-up restarts the idle count, commander sleeps after its own go-to-sleep, parked schedule starts at the next tick

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-8.2 and gap G-14 (a commander sleeps after its own go-to-sleep frame was transmitted successfully, whatever schedule is
active meanwhile), LP-8.3 and gap G-13 (leaving sleep by any route gives a full idle count; the node's own wake-up pulse restarts it), LP-3.3 and gap G-11 (a schedule
selected while the commander is parked starts at the next tick). Review defects RV-D2-12, RV-D1-05, RV-D2-14 and RV-D1-02.
Gaps closed: G-11, G-13, G-14. (1) lin_update_tx put the commander to sleep only if the active schedule was NULL when its go-to-sleep frame completed, so an
application that selected another schedule while the frame was on the bus left the responders asleep and the commander awake. (2) lin_lld_tx_wake_up left the
responder's idle count where it was, half-run after an application sleep: a node that woke itself was asleep again 0.03 to 2 s later. (3) l_sch_tick froze
next_transmit_tick while the NULL schedule was active, so a schedule selected after a long park (or after the go-to-sleep schedule, or after l_ifc_init) started n-1
ticks late: the countdown of a slot that ended long ago was still waiting.
Change: (1) the commander sleeps when its transmitted id-60 frame carries the go-to-sleep command (first data byte 0), and no longer looks at the active schedule.
(2) lin_lld_tx_wake_up reloads the idle count with the interface's maximum after the wake-up pulse was sent. (3) l_sch_tick keeps counting next_transmit_tick down
while the active schedule is NULL, so a countdown spent during the park is zero when the application selects the next schedule, which then starts at the next tick; a
schedule selected before the slot in progress has run out still waits for its end, the next entry point (LIN 7.2.4.2).
Also: the marker macros (RV-D1-09): LIN_CORE_CARRIES_SLEEP_AND_IDLE / LIN_CFG_CLAIMS_SLEEP_AND_IDLE (core.patches = ["sleep-and-idle"]).
Test: bench scenarios commander_sleeps_any_schedule, own_wake_up_restarts_idle and sch_start_latency (tests/bench/bench_pair.c) fail on the stock core and pass with this patch.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0005-sleep-and-idle", "sleep-and-idle", H5)
def edit_0005(tree):
    proto = os.path.join(tree, "coreapi", "lin_common_proto.c")
    replace_once(proto,
                 "        /* At this point, the schedule table is LIN_SCH_TBL_NULL */\n"
                 "        if (prot_user_config_ptr->schedule_tbl[master_data_ptr->active_schedule_id].sch_tbl_type == LIN_SCH_TBL_NULL)\n        {\n",
                 "        /* lin-tools patch 0005: the go-to-sleep command (first data byte 0) was transmitted: the commander sleeps whatever schedule\n"
                 "         * the application selected meanwhile */\n"
                 "        (void)master_data_ptr;\n"
                 "        if (0U == prot_state_ptr->response_buffer_ptr[0])\n        {\n")
    api = os.path.join(tree, "coreapi", "lin_common_api.c")
    replace_once(api,
                 "        } /* End (LIN_SCH_TBL_NULL != active_schedule_struct_ptr->sch_tbl_type) */\n",
                 "        } /* End (LIN_SCH_TBL_NULL != active_schedule_struct_ptr->sch_tbl_type) */\n"
                 "        else\n        {\n"
                 "            /* lin-tools patch 0005: the countdown of the slot in progress keeps running while parked: a schedule selected after it has run out\n"
                 "             * starts at the next tick, one selected before waits for the end of the slot */\n"
                 "            if (0U != prot_state_ptr->next_transmit_tick)\n            {\n"
                 "                prot_state_ptr->next_transmit_tick -= 1U;\n            }\n        }\n")
    low = os.path.join(tree, "lowlevel", "lin.c")
    replace_once(low,
                 "    if (retVal == (l_u8)STATUS_SUCCESS)\n    {\n        retVal = (l_u8)LIN_LLD_OK;\n    }\n\n    return retVal;\n}\n\n/*FUNCTION**********************************************************************\n *\n * Function Name : lin_lld_int_enable\n",
                 "    if (retVal == (l_u8)STATUS_SUCCESS)\n    {\n        retVal = (l_u8)LIN_LLD_OK;\n"
                 "        /* lin-tools patch 0005: the node's own wake-up pulse restarts the idle count (a full count after any way out of sleep) */\n"
                 "        g_lin_protocol_state_array[iii].idle_timeout_cnt = g_lin_protocol_user_cfg_array[iii].max_idle_timeout_cnt;\n"
                 "    }\n\n    return retVal;\n}\n\n/*FUNCTION**********************************************************************\n *\n * Function Name : lin_lld_int_enable\n")
    add_markers(tree, "sleep-and-idle")


# ---------------------------------------------------------------------------------------------------------------------
H6 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0006] a commander's status word reports bus activity only when there was some

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-7.4 (the status word is optional; where it is kept it follows LIN 2.2A 7.2.5.8) and LIN 2.2A 7.2.5.8, l_ifc_read_status
(the word is read-reset; "Bus activity will be set if the node has detected bus activity on the bus"), with 2.6.3 (activity is a transition between recessive and
dominant; inactivity is none). Review defect RV-D1-08 (NIT; patched, not documented).
Defect: a commander updates its status word only in l_sch_tick, which called lin_update_word_status_lin21 with the event LIN_LLD_PID_OK at every tick; that function
sets the bus-activity bit for every event except LIN_LLD_BUS_ACTIVITY_TIMEOUT. So bit 4 was set on every tick, also for a commander parked in the NULL schedule on a
silent bus: a read after 500 ms of silence still showed it. (The responder's word is updated by its driver events and was right.)
Change: lin_master_data_t gains bus_activity_seen. It is set (a) by the driver callback (lowlevel/lin.c CallbackHandler) for every driver event except LIN_NO_EVENT,
the timer service's "nothing happened" report: a header, a response, a break or an error that the commander sees, whoever sent it, and (b) by lin_lld_tx_wake_up on a
commander (its own wake-up pulse). l_sch_tick treats a tick as bus activity if that flag was set since the previous tick (it takes the flag, clearing it) or if the tick
itself sent a header (lin_lld_tx_header returned OK), and passes LIN_LLD_PID_OK in that case and LIN_LLD_BUS_ACTIVITY_TIMEOUT (the event that carries "no activity") otherwise.
lin_update_word_status_lin21 itself is not changed and runs at every tick as before. l_ifc_init clears the flag.
Tick-level behaviour that changes: bit 4 is no longer set by a tick that sent no header and saw no driver event since the previous tick (the NULL schedule on a silent bus,
and the ticks of a slot after its frame is over). Tick-level behaviour that does not change: the update still runs at every tick, so successful transfer, error in response,
overrun, last PID, go-to-sleep, the event-triggered collision bit and the save-configuration bit are copied at the same ticks as before, and the bit is still cleared by
l_ifc_read_status only. The bit is still set at the tick that sends a header, and at the first tick after any driver event (as before, a tick that follows the event;
a driver event reaches the word only through the next l_sch_tick, as before). Not changed: the responder's path (lin_update_word_status_lin21 is called from its callbacks
as before and no responder state is touched), the J2602 branch, the schedule logic, the frame flags.
J2602: lin_update_word_status_j2602 never sets bit 4 (it has no bus-activity code at all, for a commander or a responder), so the defect does not exist there; nothing changed.
Not seen: a bare wake-up pulse from another node that the driver does not report as an event never reaches the core, so it is not counted (the next header or response is).
The flag is written by the driver callback and cleared by l_sch_tick, the same single-byte hand-over as error_in_response or frame_flag_index (patch 0002); an event that lands
between the test and the clear in the tick is covered by that tick's own report (the bit is being set at that tick anyway).
Also: the marker macros (RV-D1-09): LIN_CORE_CARRIES_COMMANDER_BUS_ACTIVITY / LIN_CFG_CLAIMS_COMMANDER_BUS_ACTIVITY (core.patches = ["commander-bus-activity"]).
Test: bench scenarios commander_silent_bus_no_activity, commander_header_is_activity, commander_foreign_traffic_is_activity, commander_wake_pulse_is_activity,
commander_timeout_is_not_activity and init_clears_commander_activity_flag (tests/bench/bench_pair.c: bit 4 is clear before the stimulus and set after it, or stays clear for a timeout report or after a
re-initialisation, and is gone after the read; all six fail on the stock core, BenchReviewStockControl in tests/test_bench.py builds it, and on a core with 0001 to 0005 only, BenchWithoutPatch0006;
each fails on a core that drops the part of this patch it checks). "Nothing else changes": the scenario commander_status_trace prints the commander's word after every tick
of a mixed run, and BenchCommanderStatusTrace in tests/test_bench.py builds it on a core with 0001 to 0005 and on the patched core and compares the two traces with bit 4 masked out.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0006-commander-bus-activity", "commander-bus-activity", H6)
def edit_0006(tree):
    replace_once(os.path.join(tree, "include", "lin.h"),
                 "    l_u8 frame_flag_index;              /*!< Frame flag waiting for its data (0xFF: none), lin-tools patch 0002 */\n",
                 "    l_u8 frame_flag_index;              /*!< Frame flag waiting for its data (0xFF: none), lin-tools patch 0002 */\n"
                 "    l_u8 bus_activity_seen;             /*!< Driver event or own wake-up pulse since the last l_sch_tick (0: none), lin-tools patch 0006 */\n")
    api = os.path.join(tree, "coreapi", "lin_common_api.c")
    replace_once(api,
                 "    l_u8 active_schedule_id;\n    l_u8 retVal = 0U;\n",
                 "    l_u8 active_schedule_id;\n    l_u8 retVal = 0U;\n    l_u8 bus_activity = 0U; /* lin-tools patch 0006 */\n")
    replace_once(api,
                 "                    /* Start transmit header */\n                    (void)lin_lld_tx_header(iii, cur_id);\n",
                 "                    /* Start transmit header */\n"
                 "                    if ((l_u8)LIN_LLD_OK == lin_lld_tx_header(iii, cur_id))\n                    {\n"
                 "                        bus_activity = 1U; /* lin-tools patch 0006: a header on the bus is bus activity */\n                    }\n")
    replace_once(api,
                 "        /* In the master node the status word is updated in the l_sch_tick function*/\n"
                 "        switch (prot_user_config_ptr->protocol_version)\n        {\n"
                 "            case LIN_PROTOCOL_21:\n                lin_update_word_status_lin21(iii, LIN_LLD_PID_OK);\n",
                 "        /* lin-tools patch 0006 (LIN 2.2A 7.2.5.8): the bus-activity bit is set only if this tick sent a header or a driver event came in since\n"
                 "         * the previous tick; LIN_LLD_BUS_ACTIVITY_TIMEOUT is the event that carries \"no activity\" (the rest of the update runs as before) */\n"
                 "        if (0U != master_data_ptr->bus_activity_seen)\n        {\n"
                 "            master_data_ptr->bus_activity_seen = 0U;\n            bus_activity                       = 1U;\n        }\n\n"
                 "        /* In the master node the status word is updated in the l_sch_tick function*/\n"
                 "        switch (prot_user_config_ptr->protocol_version)\n        {\n"
                 "            case LIN_PROTOCOL_21:\n"
                 "                lin_update_word_status_lin21(iii, (0U != bus_activity) ? LIN_LLD_PID_OK : LIN_LLD_BUS_ACTIVITY_TIMEOUT);\n")
    replace_once(api,
                 "            master_data_ptr->frame_flag_index            = 0xFFU;\n",
                 "            master_data_ptr->frame_flag_index            = 0xFFU;\n"
                 "            master_data_ptr->bus_activity_seen           = 0U;\n")
    low = os.path.join(tree, "lowlevel", "lin.c")
    replace_once(low,
                 "    switch (linCurrentState->currentEventId)\n    {\n        case LIN_PID_OK:\n",
                 "#if (SUPPORT_MASTER_MODE == 1U)\n"
                 "    /* lin-tools patch 0006 (LIN 2.2A 7.2.5.8, 2.6.3): every driver event but the timer service's LIN_NO_EVENT is bus activity for a commander;\n"
                 "     * l_sch_tick reports it in the status word at its next call */\n"
                 "    if (((bool)LIN_MASTER == prot_user_config_ptr->function) && (LIN_NO_EVENT != linCurrentState->currentEventId))\n    {\n"
                 "        g_lin_master_data_array[prot_user_config_ptr->master_ifc_handle].bus_activity_seen = 1U;\n    }\n"
                 "#endif /* End (SUPPORT_MASTER_MODE == 1U) */\n\n"
                 "    switch (linCurrentState->currentEventId)\n    {\n        case LIN_PID_OK:\n")
    replace_once(low,
                 "        g_lin_protocol_state_array[iii].idle_timeout_cnt = g_lin_protocol_user_cfg_array[iii].max_idle_timeout_cnt;\n    }\n",
                 "        g_lin_protocol_state_array[iii].idle_timeout_cnt = g_lin_protocol_user_cfg_array[iii].max_idle_timeout_cnt;\n"
                 "#if (SUPPORT_MASTER_MODE == 1U)\n"
                 "        /* lin-tools patch 0006: a commander's own wake-up pulse is bus activity (reported by the next l_sch_tick) */\n"
                 "        if ((bool)LIN_MASTER == g_lin_protocol_user_cfg_array[iii].function)\n        {\n"
                 "            g_lin_master_data_array[g_lin_protocol_user_cfg_array[iii].master_ifc_handle].bus_activity_seen = 1U;\n        }\n"
                 "#endif /* End (SUPPORT_MASTER_MODE == 1U) */\n    }\n")
    add_markers(tree, "commander-bus-activity")


# ---------------------------------------------------------------------------------------------------------------------
H7 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0007] the transport-layer descriptor array exists only with the transport layer

SPDX-License-Identifier: BSD-3-Clause (this change; the patched files keep NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md G-5 (RAM note, revision 9) and lever (d2) of ports/s12-sci/RAM-STRATEGY.md (patch 0007). No profile requirement is touched.
Gap closed: G-5, RAM note. lowlevel/lin.c defined g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS] (sizeof(lin_tl_descriptor_t) bytes per interface, 61 on the S12) whatever SUPPORT_TRANSPORT_LAYER says.
Outside transport/ and diagnostic/ (both empty objects with the layer off) it is used at two sites only, both in l_sch_tick: the declaration of tl_desc_ptr and the diagnostic-interleave
branch `tl_desc_ptr->diag_interleave_state == DIAG_NO_RESPONSE && prot_state_ptr->diagnostic_mode == DIAG_INTERLEAVE_MODE && cur_id == 0x3D`. DIAG_INTERLEAVE_MODE is set only in
transport/lin_commontl_proto.c, which is compiled only with the layer, so without the layer the branch cannot be taken.
Change: the definition in lowlevel/lin.c, the declaration in include/lin.h and the two sites in l_sch_tick (coreapi/lin_common_api.c) are compiled only under SUPPORT_TRANSPORT_LAYER == 1U.
With the layer on nothing changes at all (the preprocessed text of the changed files is the same); with it off the array is gone and the branch, which was unreachable,
is gone with it: no behaviour changes. The type lin_tl_descriptor_t stays declared (other types of lin.h and the layer's headers name it). With a configuration that sets
core.state_in_cfg = true the generator no longer defines the array either when the patch is claimed.
Also: the marker macros (RV-D1-09): include/lin.h announces LIN_CORE_CARRIES_NO_TL_DESCRIPTOR, lin.c refuses to compile unless the generated lin_cfg.h defines LIN_CFG_CLAIMS_NO_TL_DESCRIPTOR
(core.patches = ["no-tl-descriptor"]).
Test: T:no_tl_descriptor_without_transport = tests/test_patches.py NoTlDescriptor: the bench built with the layer off has no symbol g_lin_tl_descriptor_array in lin.o or in the
linked bench (nm), and the same build on a core with 0001 to 0006 only and on the stock core has it (the test fails on a core without the patch); every bench scenario prints and returns the same
with and without the patch (both first-header modes); with SUPPORT_TRANSPORT_LAYER forced to 1 the preprocessed lin.c and lin_common_api.c are identical with and without the patch.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0007-no-tl-descriptor", "no-tl-descriptor", H7)
def edit_0007(tree):
    replace_once(os.path.join(tree, "include", "lin.h"),
                 "extern lin_tl_descriptor_t g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS];\n",
                 "#if (SUPPORT_TRANSPORT_LAYER == 1U) /* lin-tools patch 0007: the descriptors exist only with the transport layer */\n"
                 "extern lin_tl_descriptor_t g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS];\n"
                 "#endif /* End (SUPPORT_TRANSPORT_LAYER == 1U) */\n")
    replace_once(os.path.join(tree, "lowlevel", "lin.c"),
                 "/*  lin_tl_descriptor_t */\n"
                 "lin_tl_descriptor_t g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS]; /*!< Global array for storing transport configuration\n"
                 "                                                                   for each interface */\n",
                 "/*  lin_tl_descriptor_t */\n"
                 "#if (SUPPORT_TRANSPORT_LAYER == 1U) /* lin-tools patch 0007: the descriptors exist only with the transport layer */\n"
                 "lin_tl_descriptor_t g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS]; /*!< Global array for storing transport configuration\n"
                 "                                                                   for each interface */\n"
                 "#endif /* End (SUPPORT_TRANSPORT_LAYER == 1U) */\n")
    api = os.path.join(tree, "coreapi", "lin_common_api.c")
    replace_once(api,
                 "    const lin_tl_descriptor_t *tl_desc_ptr                 = &g_lin_tl_descriptor_array[iii];\n",
                 "#if (SUPPORT_TRANSPORT_LAYER == 1U) /* lin-tools patch 0007 */\n"
                 "    const lin_tl_descriptor_t *tl_desc_ptr                 = &g_lin_tl_descriptor_array[iii];\n"
                 "#endif /* End (SUPPORT_TRANSPORT_LAYER == 1U) */\n")
    replace_once(api,
                 "        /* process diagnostic interleaved mode */\n"
                 "        if ((tl_desc_ptr->diag_interleave_state == DIAG_NO_RESPONSE) &&\n"
                 "            (prot_state_ptr->diagnostic_mode == DIAG_INTERLEAVE_MODE) && (cur_id == 0x3DU))\n"
                 "        {\n"
                 "            /* go back normal schedule table */\n"
                 "            active_schedule_id                                            = master_data_ptr->previous_schedule_id;\n"
                 "            master_data_ptr->active_schedule_id                           = active_schedule_id;\n"
                 "            master_data_ptr->schedule_start_entry_ptr[active_schedule_id] = 0U;\n"
                 "        }\n",
                 "#if (SUPPORT_TRANSPORT_LAYER == 1U) /* lin-tools patch 0007: DIAG_INTERLEAVE_MODE is set only by the transport layer */\n"
                 "        /* process diagnostic interleaved mode */\n"
                 "        if ((tl_desc_ptr->diag_interleave_state == DIAG_NO_RESPONSE) &&\n"
                 "            (prot_state_ptr->diagnostic_mode == DIAG_INTERLEAVE_MODE) && (cur_id == 0x3DU))\n"
                 "        {\n"
                 "            /* go back normal schedule table */\n"
                 "            active_schedule_id                                            = master_data_ptr->previous_schedule_id;\n"
                 "            master_data_ptr->active_schedule_id                           = active_schedule_id;\n"
                 "            master_data_ptr->schedule_start_entry_ptr[active_schedule_id] = 0U;\n"
                 "        }\n"
                 "#endif /* End (SUPPORT_TRANSPORT_LAYER == 1U) */\n")
    add_markers(tree, "no-tl-descriptor")


# ---------------------------------------------------------------------------------------------------------------------
H8 = """From: UD-V2G Team <v2gteam@icloud.com>
Subject: [PATCH 0008] a responder's idle count runs through a header or response that is cut off, and a timeout does not restart it

SPDX-License-Identifier: BSD-3-Clause (this change; the patched file keeps NXP's BSD-3-Clause notice)
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware

Requirement: spec/lincp-profile.md LP-8.3 ("The count runs from the last bus event, whatever the core is doing", revision 15) and V-19 (the window (n*U, (n+1)*U] from the last
event, for every kind of last event), with LP-11.9 (an event the core is told of restarts the count; activity is LIN_NO_EVENT with the timeout flag clear); ISO 17987-6 PT-CT 64.4 to
64.7 (after a break and sync field, or a frame cut off after a data byte, the bus recessive or dominant: 4 s < t_SLEEP < 10 s from the last transition) and LIN 2.2A 2.6.3 (inactivity is no
transition on the bus). Review defect RV-B-14 (reproduced on the bench model and on the S12X port); gap G-20; option (b), this patch.
Defect: two things of lowlevel/lin.c made the count of a responder (LIN_SLAVE) stop or restart on the core's own account after a header or a response was cut off.
  (i) lin_lld_timeout_service decremented idle_timeout_cnt only in `case LIN_NODE_STATE_IDLE`. While the node waited for the rest of a header (RECV_SYNC, RECV_PID) or a response
      (RECV_DATA, SEND_DATA) the count did not run; it ran again only when the core's own timeout brought the node back to IDLE (9.0 to 9.4 ms after the end of a cut header's sync byte at
      19.2 kbit/s: the 8-byte frame maximum counted from the break).
  (ii) CallbackHandler ended with `idle_timeout_cnt = max_idle_timeout_cnt` for EVERY driver event, including the response timeout that the timer service reports as LIN_NO_EVENT with
      timeoutCounterFlag set. A timeout is not bus activity, so a cut response restarted the count 5.5 to 5.7 ms after its last byte.
  Configured 9999 ms at 500 us (the largest value V-19 accepts) the responder slept 10.0085 s after a cut header and 10.0049 to 10.0052 s (bench model and S12X port) after a cut frame
  (outside PT-CT 64.4 to 64.7); 9990 ms passed and 9991 ms failed; the default 5000 ms and 4000 ms passed. The pause was at most the core's own frame timeout, X = (H + R8 + 1) * U.
Change: (i) before the state switch, a responder whose node is in any awake state but IDLE (that is, not SLEEP_MODE, not UNINIT, not IDLE) decrements the count, and holds it at 0
(it never wraps); in IDLE the case is exactly as before (the decrement, and at 0 the LIN_LLD_BUS_ACTIVITY_TIMEOUT callback, the reload and LIN_DRV_GoToSleepMode), so every tick counts once.
The node goes to sleep from IDLE only: a count that ran out in another state (impossible for the configured 4000..10000 ms against frame timeouts of tens of ms) stays at 0 and puts the
node to sleep at the first tick that finds it in IDLE, unless an event restarts it first. (ii) CallbackHandler no longer reloads the count when the event is LIN_NO_EVENT with
timeoutCounterFlag set; every other event, LIN_NO_EVENT with the flag clear (the driver's report of a byte, a break or an edge) included, reloads it as before.
Tick-level behaviour that changes: (1) a tick that finds a responder in any awake state other than IDLE now counts (it did not); (2) the response-timeout report no longer restarts the count.
So after a header or a response cut off, the node sleeps (n*U, (n+1)*U] after the last event it was told of (the sync byte, the PID, a byte the port reports), no later than that, instead of
after the core's own timeout as well; a frame that ends normally behaves as before (the node is back in IDLE before the next tick). Tick-level behaviour that does not change: the IDLE case
(decrement, the timeout callback, the reload, the sleep, the baud-rate re-calculation), the frame timeouts and the return to IDLE after them, every event the core hands to the upper layers,
the status word, the error flags, the wake-up path (patch 0005: a full count after any way out of sleep) and the commander (the supervision stays LIN_SLAVE only, patch 0001: a commander's
count is never decremented, so the changed reload leaves it at its maximum as before). The node state the tick acts on is the one read at the start of the tick, as before.
Measured at 9999 ms and 500 us, in ms after the end of the last byte the node received (the review's origin), at five timer phases on the bench model: complete frame 9999.08 to 9999.43 (unchanged);
header cut after its sync byte 9999.00 to 9999.35 (10008.50 to 10008.85 before the patch); frame cut after its third data byte 9999.06 to 9999.46 (10004.86 to 10005.21 before), the same from the
node's last event, the third data byte. On the S12X port (two phases): cut header 9999.00 to 9999.25 (10008.50 to 10008.75 before), cut frame 9999.71 to 9999.96 (10004.96 to 10005.21 before).
Found with this patch and fixed afterwards in the bench model, not in the core (RV-B-15; the figures above are with the fix): the model raised no event for the data bytes of a response the node is
receiving (LP-11.9 asks a port for one per byte), so the node's last event after a cut frame was the PID, 34 bit times (1.77 ms) before the end of the third data byte, and at 4000 ms the model slept 3998.46 to
3998.71 ms after that byte (the core's own response timeout, which restarted the count 5.5 ms after the byte, used to hide it); and its vb_last_transition_ns() still counted the bytes of a response that a read-back
error had cancelled (2.6 ms too late). The figures first published with this patch (9994.75 to 9995.10 ms, 10002.25 to 10002.60 ms before, 3995.9 to 3996.1 ms at 4000 ms) came from that origin.
Not changed: the port's event conventions (LP-11.9), spec/, the generator (V-19, config.md section 5: no term for the core).
Also: the marker macros (RV-D1-09): include/lin.h announces LIN_CORE_CARRIES_IDLE_THROUGH_TIMEOUTS, lin.c refuses to compile unless the generated lin_cfg.h defines
LIN_CFG_CLAIMS_IDLE_THROUGH_TIMEOUTS (core.patches = ["idle-through-timeouts"]).
Test: bench scenarios idle_window_complete (the control), idle_window_cut_header, idle_window_cut_response, idle_timeout_event_is_not_activity and idle_count_runs_out_while_waiting (tests/bench/bench_pair.c, run by tests/test_bench.py
at 4000, 5000 and 9999 ms and at five phases of the 500 us timer: strictly inside 4 s < t < 10 s from the last byte the node received, and from the node's last event never before the configured time and at most
one tick late; the last scenario forces the count to run out while the node waits for a PID: it stays at 0 and the node sleeps at its first tick in IDLE). They fail on the stock core and on a core with 0001 to 0007 only
(BenchWithoutPatch0008 in tests/test_bench.py; at 9999 ms the cut frames end after 10 s) and pass with it; each part is needed (BenchHalfPatch0008: a patched core without the running part fails the cut header,
cut response and run-out scenarios, one without the reload part fails the timeout-report scenario and the cut response, one whose count wraps instead of holding at 0 fails the run-out scenario);
BenchResponderTrace compares the responder's node state, status word, driver event count and the commander's word at every timer tick of a mixed run with a header and a frame cut off, on a core with 0001 to 0007
and on the patched core (equal; the idle count is never above the other one); IdleThroughTimeouts in tests/test_patches.py checks what the patch touches and that every other bench scenario prints and returns the
same. tests/review/repro_RV-B-14.py exits 0 on the bench model and on the S12X port.
Apply: patch -p1 in a copy of upstream/mcux-lin_stack, after the patches before it (the tests and the build scripts do it in name order).
---
"""


@patch("0008-idle-through-timeouts", "idle-through-timeouts", H8)
def edit_0008(tree):
    low = os.path.join(tree, "lowlevel", "lin.c")
    replace_once(low,
                 "    switch (linState.currentNodeState)\n    {\n        case LIN_NODE_STATE_IDLE:\n",
                 "    /* lin-tools patch 0008 (spec/lincp-profile.md LP-8.3, V-19; ISO 17987-6 PT-CT 64.4 to 64.7): a responder's idle count runs in every awake node state, not only in\n"
                 "     * IDLE, so that waiting for the rest of a header or of a response does not pause it. In IDLE the case below decrements it and acts on it, as before; here it is\n"
                 "     * decremented in every other state but sleep and uninitialised, and held at 0 (the node goes to sleep from IDLE only: a count that ran out in another state\n"
                 "     * sleeps the node at the first tick that finds it in IDLE, unless an event restarts it first). */\n"
                 "    if (((bool)LIN_SLAVE == g_lin_protocol_user_cfg_array[iii].function) && (LIN_NODE_STATE_IDLE != linState.currentNodeState) &&\n"
                 "        (LIN_NODE_STATE_SLEEP_MODE != linState.currentNodeState) && (LIN_NODE_STATE_UNINIT != linState.currentNodeState) &&\n"
                 "        (prot_state_ptr->idle_timeout_cnt > 0U))\n    {\n"
                 "        prot_state_ptr->idle_timeout_cnt--;\n    }\n"
                 "    switch (linState.currentNodeState)\n    {\n        case LIN_NODE_STATE_IDLE:\n")
    replace_once(low,
                 "    prot_state_ptr->idle_timeout_cnt = prot_user_config_ptr->max_idle_timeout_cnt;\n    /*\n     * @violates MISRA 2012 Advisory Rule 8.13 Advisory\n     */\n}\n",
                 "    /* lin-tools patch 0008 (LP-11.9): every event restarts the idle count but the timer service's response timeout (LIN_NO_EVENT with the timeout flag set), which is not\n"
                 "     * bus activity; LIN_NO_EVENT with the flag clear is the driver's report of a byte, a break or an edge and restarts it as before */\n"
                 "    if ((LIN_NO_EVENT != linCurrentState->currentEventId) || (linCurrentState->timeoutCounterFlag != (bool)1U))\n    {\n"
                 "        prot_state_ptr->idle_timeout_cnt = prot_user_config_ptr->max_idle_timeout_cnt;\n    }\n"
                 "    /*\n     * @violates MISRA 2012 Advisory Rule 8.13 Advisory\n     */\n}\n")
    add_markers(tree, "idle-through-timeouts")


def only(names):
    """Test hook / partial builds: --only 0001,0003"""
    return [p for p in PATCHES if p[0][:4] in names]


def unified(old_root, new_root, rel):
    a = read(os.path.join(old_root, rel)).splitlines(keepends=True)
    b = read(os.path.join(new_root, rel)).splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, "a/" + rel, "b/" + rel, n=3))


def copy_core(dest):
    for sub in SUBDIRS:
        shutil.copytree(os.path.join(CORE, sub), os.path.join(dest, sub))


def build(selected, out_dir):
    work = tempfile.mkdtemp(prefix="lin-patches-")
    try:
        state = os.path.join(work, "state")
        copy_core(state)
        results = {}
        for stem, name, header, edit in selected:
            before = os.path.join(work, "before")
            if os.path.exists(before):
                shutil.rmtree(before)
            shutil.copytree(state, before)
            edit(state)
            body = ""
            for sub in SUBDIRS:
                for fn in sorted(os.listdir(os.path.join(state, sub))):
                    rel = "%s/%s" % (sub, fn)
                    if read(os.path.join(before, rel)) != read(os.path.join(state, rel)):
                        body += unified(before, state, rel)
            results[stem + ".patch"] = header + body
        os.makedirs(out_dir, exist_ok=True)
        for fn, text in results.items():
            write(os.path.join(out_dir, fn), text)
        return results
    finally:
        shutil.rmtree(work)


def main(argv):
    check = "--check" in argv
    argv = [a for a in argv if a != "--check"]
    only_ids = None
    if argv and argv[0].startswith("--only="):
        only_ids = argv.pop(0)[len("--only="):].split(",")
    selected = only(only_ids) if only_ids else PATCHES
    out_dir = argv[0] if argv else os.path.join(ROOT, "patches")
    if check:
        with tempfile.TemporaryDirectory() as d:
            res = build(selected, d)
        bad = [fn for fn, text in res.items() if not os.path.exists(os.path.join(ROOT, "patches", fn)) or read(os.path.join(ROOT, "patches", fn)) != text]
        print("patches differ from the generator's output:" if bad else "patches match the generator's output", ", ".join(bad))
        return 1 if bad else 0
    res = build(selected, out_dir)
    for fn in sorted(res):
        print("wrote", os.path.join(out_dir, fn), hashlib.sha256(res[fn].encode()).hexdigest()[:12])
    write_sums(out_dir)
    return 0


def write_sums(out_dir):
    """patches/SHA256SUMS: the digest of every patch file in the directory (checked by tests/test_patches.py)."""
    lines = []
    for fn in sorted(os.listdir(out_dir)):
        if fn.endswith(".patch"):
            with open(os.path.join(out_dir, fn), "rb") as fh:
                lines.append("%s  %s\n" % (hashlib.sha256(fh.read()).hexdigest(), fn))
    write(os.path.join(out_dir, "SHA256SUMS"), "".join(lines))
    print("wrote", os.path.join(out_dir, "SHA256SUMS"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
