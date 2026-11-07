# patches/

Changes to the vendored BSD core (`upstream/mcux-lin_stack`), kept as patches so that `upstream/` stays a verbatim snapshot (`upstream/UPSTREAM.md`).
Each patch is a unified diff with paths relative to the snapshot root (apply with `patch -p1` inside a *copy* of the snapshot), carries a header with
the requirement it serves and the test that shows it, and is BSD-3-Clause like the file it changes. Build and test scripts apply every `*.patch` here, in
name order, into a build directory; the generator is told which patches the core carries (`core.patches` in `spec/config.md`) so its warnings match.

| Patch | Requirement | What |
|---|---|---|
| `0001-commander-no-idle-sleep.patch` | LP-8.4, gap G-9 | idle supervision only for slaves, so a commander parked in the NULL schedule never sleeps by itself |
| `0002-commander-flag-after-data.patch` | LP-6.1, gap G-10 (RV-D1-01) | a commander's frame flag appears in the same `l_sch_tick` that makes the frame's data visible, after it (it was set at RX completion, up to a tick earlier) |
| `0003-s12-build-adaptations.patch` | LP-12.2, gap G-7 item 3 (RV-A-04) | the `DEV_ASSERT` statements of 17 functions move below the declarations, so the S12(X) compiler (no declaration after a statement) builds the core; nothing is removed and nothing else changes |
| `0004-driver-event-guards.patch` | LP-11.3, LP-11.10, gap G-12 (RV-D1-03, RV-D1-04) | an event naming an id the node does not own touches no table; `l_sch_set`, `l_sch_tick` and `l_ifc_goto_sleep` are no-ops before a successful `l_ifc_init` |
| `0005-sleep-and-idle.patch` | LP-8.2, LP-8.3, LP-3.3, gaps G-14, G-13, G-11 (RV-D2-12, RV-D1-05, RV-D2-14, RV-D1-02) | the commander sleeps after its own go-to-sleep frame whatever schedule is active; the node's own wake-up pulse restarts the idle count; a parked commander's slot countdown keeps running, so a schedule selected after the slot ran out starts at the next tick |
| `0006-commander-bus-activity.patch` | LP-7.4, LIN 2.2A 7.2.5.8 and 2.6.3 (RV-D1-08) | a commander's status word shows bus activity (bit 4) only when its tick sent a header or a driver event (or its own wake-up pulse) came in since the previous tick, no longer at every tick of a silent NULL schedule; the rest of the word is updated at the same ticks as before |
| `0007-no-tl-descriptor.patch` | G-5 RAM note (the array is 61 bytes per interface on the S12; `docs/footprint.md` section 2); test `T:no_tl_descriptor_without_transport` (`tests/test_patches.py`, `NoTlDescriptor`) | the transport-layer descriptor array (`g_lin_tl_descriptor_array`, 61 bytes per interface on the S12) and its two sites in `l_sch_tick` exist only with `SUPPORT_TRANSPORT_LAYER == 1U`; with the layer off (every profile build) the diagnostic-interleave branch cannot be taken, so nothing changes but the RAM; with the layer on the preprocessed sources are the same |
| `0008-idle-through-timeouts.patch` | LP-8.3, LP-11.9, V-19, gap G-20; ISO 17987-6 PT-CT 64.4 to 64.7 (RV-B-14); tests: bench scenarios `idle_window_cut_header`, `idle_window_cut_response`, `idle_timeout_event_is_not_activity` and `idle_count_runs_out_while_waiting` | a responder's idle count runs in every awake node state, not only in IDLE, and the response-timeout report (`LIN_NO_EVENT` with the timeout flag) no longer restarts it: after a header or a response cut off the node sleeps (n·U, (n+1)·U] after the last event it was told of, not after the core's own frame timeout as well (up to 10 ms later at 500 µs, which put 9991 to 9999 ms past 10 s); every other event restarts the count as before; a count that ran out in a waiting state stays at 0 and puts the node to sleep at its first tick in IDLE; the commander is untouched |

Rules: one concern per patch; a patch that is not needed for a requirement does not belong here; when NXP's repository takes a fix, drop the patch and update
`upstream/UPSTREAM.md`; every patch has a test that fails without it (the bench scenario named in its header fails on a core without the patch: the stock-core controls in
`tests/test_bench.py`; for 0003, `tests/test_patches.py`).

**Order.** The patches apply in name order, each to the state its predecessors leave. `tools/patches/build_patches.py` is how they are written and regenerated (`--check` compares the
committed files with its output); the patch files here are what the build applies.

**Claims.** Every patch announces itself in `upstream/mcux-lin_stack/include/lin.h` (`LIN_CORE_CARRIES_<NAME>`) and `upstream/mcux-lin_stack/lowlevel/lin.c` refuses to compile unless the generated `lin_cfg.h` defines
`LIN_CFG_CLAIMS_<NAME>`; the generator emits that claim for each name in `core.patches` and checks in `lin_cfg.c` that the core announces it. A configuration that names a patch the core lacks and a
patched core built with a configuration that does not name it both fail to build (RV-D1-09; `tests/test_patches.py`, `ClaimMarkers`).

**Digests.** `SHA256SUMS` pins every patch file the way `upstream/SHA256SUMS` pins the snapshot; `tests/test_patches.py` checks it, and a header may cite only tests that exist (RV-D1-11).
