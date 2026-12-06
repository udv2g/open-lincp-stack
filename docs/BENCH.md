# Host bench

The bench for the open core (track A), with the patches of `patches/` applied, and the lite core's bench built on the same bus model (last section). Test names `T:<name>` are those of `spec/lincp-profile.md` section 14.

## What it is

```
 generated lin_cfg.c  ─┐
 upstream coreapi/     ├─ unmodified ─►  l_sch_tick / l_sch_set / l_ifc_*  ◄─ bench scenarios (C)
 upstream transport/   │                          │
 upstream diagnostic/  │                 lowlevel/lin.c  (upstream, unmodified)
 upstream lowlevel/lin.c┘ (+ patches/, applied in a build copy)  │  LIN_DRV_* calls, callbacks
                                          tests/bench/vbus.c   ◄─ our driver model + virtual LIN bus(es)
```

Everything above the UART seam is NXP's real BSD code (sources unmodified except for `patches/`, applied in a build copy: 0001 to 0008, see `patches/README.md`) and our generated tables. The seam is the `LIN_DRV_*` API of
`include/lin_driver.h`; upstream implements it in `lowlevel/lin_driver.c` as a thin wrapper over an SDK UART driver
(`fsl_lin_lpuart`) that is not in the snapshot. `tests/bench/vbus.c` implements the API directly over a discrete-event model of
LIN buses, so it doubles as the executable form of the driver contract below, which every real port has to meet.

* **Bus model** (`vbus.h`): virtual time in nanoseconds at 19.2 kbit/s; break (13 bits + delimiter), sync, PID, data, checksum;
  response space `VB_RESPONSE_SPACE_BITS` (4); wired-AND arbitration with read-back; wake-up pulse; any number of buses (two used);
  scripted responders and commanders for the nodes that are not the core under test; a frame log (id, PID, wire bytes, start time).
* **Time** is driven by `vb_run_for_us()`: bus events, the timer interrupt (`lin_lld_timeout_service` every
  `TIME_OUT_UNIT_US`) and each commander's `l_sch_tick` (every `LIN_LIx_TIME_BASE_US`) fire in time order; ties go bus, timer, tick.
  There is no preemption: every handler runs to completion, so interrupt-versus-main-loop races are not modelled.
* **Wake-up model** (ISO 17987-2 5.3): a sleeping node wakes at the rising edge of a dominant pulse longer than 150 us (`VB_WAKE_DETECT_NS`; the wake-up the core sends through
  `LIN_DRV_SendWakeupSignal` is 400 us, inside the standard's 250 us to 5 ms for generation); `vb_inject_pulse()` puts a pulse of any length on a bus from something that is not under
  test. Awake nodes ignore a pulse (a limit of the model: on hardware a pulse of 13 bit times or more reads as a break to an awake UART). A **break** also wakes a sleeping node, and
  what becomes of the header that woke it is the model switch **first header after a wake-up break: `processed` | `lost`** (default `lost`, the stricter case for the commander side). The standard allows both
  (a commander is told that the first header may not be processed because the responders may not be awake yet), and the only evidence about a real stack points to `lost`, which is
  informative only (not measured). Set it per run with the environment variable `VB_FIRST_HEADER=processed|lost` (any other value
  stops the run with status 2) or with `vb_set_first_header_after_wake()` after `vb_reset()`. **`tests/test_bench.py` and the staged C run execute every scenario under both settings.** The node
  that sends the header is never a listener that loses it, and a header sent from sleep (LP-11.6) is always a whole frame.
* **Faults** (`vb_fault_t`): flip or clear bits of, or drop, any wire byte (break, sync, PID, data, checksum) of a chosen frame,
  seen by chosen interfaces or by everyone including the transmitter; mute a node (listens, never drives).
* Each scenario runs in its own process so the core's global state starts clean.

## The benches (`tests/bench/`, run by `tests/test_bench.py`, also under ASan+UBSan)

| Program, config | Scenarios |
|---|---|
| `bench_pair.c`, `bench_pair.toml`: commander LI0 + responder LI1, one LDF, one bus; node "Spare" scripted | `session` (300 ms: every frame's start time equals the schedule's, every wire byte incl. checksum equals the expected bytes, values arrive both ways, flags, no driver errors, status clean); `header_parity_error` (`T:header_parity_ignored`); `checksum_error_rx`; `readback_error_tx` (`T:readback_abort`); `truncated_response` (`T:partial_response_error`: the error comes no earlier than T_Response_Maximum after the response started); `break_lost`; `sleep_and_wake` (`T:go_to_sleep_frame`, `T:commander_sleeps_after_command`, `T:responder_sleeps_on_command`, `T:wake_by_pulse`, `T:sleep_state_query`); `wake_by_break` (`T:wake_by_break`, LP-8.5: the responder wakes on the first break after its sleep and frames flow within T_wake, 100 ms plus one schedule cycle on the bench model; the header that woke it may be processed or lost and **neither is asserted**); `wake_pulse_thresholds` (`T:wake_pulse_thresholds`, a sweep of 100, 149, 150, 151, 200, 249, 250, 260 us, 5 ms and 6 ms: 250 us to 5 ms must wake a sleeping node at the rising edge, below 150 us must not on the bench's model, the 150..250 us band and a pulse longer than 5 ms are reported as `info:` lines and not asserted; afterwards the bus must still work); `model_first_header_switch` (the model itself, not a requirement on the core: the switch does what it says, in both settings); `commander_header_from_sleep` (`T:commander_header_from_sleep`, LP-11.6; the responder wakes on the commander's first break, frames flow within T_wake, the commander's own first frame is whole, the outcome of the responder's first header is not asserted; a commander whose bus state is sleep, entered through the go-to-sleep schedule or after a long park, still sends the next header, the break wakes it and the bus; holds on the stock core too, `BenchStockCoreControl`); `responder_idle_sleep_5s`; `frame_times`; `id61_ignored` (`T:id61_ignored`); `checksum_vectors` (`T:checksum_classic_enhanced`); `timeout_phase` (`T:timeout_phase_sweep`: parameterised, 21 timer phases x 3 response gaps); `schedule_switch_at_slot_start`; `null_schedule` (`T:null_and_sleep_schedules`); `signal_write_in_progress` (`T:signal_atomic_rw`, response half); `port_return_zero`; `no_response_characterization` (`T:no_response_no_error`) |
| same, **expected to fail** on the open core (strict xfail: the test run fails if one starts passing) | `response_error_set_clear` (LP-7.2, gap G-1: the bit is never set). `commander_no_idle_sleep` (LP-8.4, gap G-9) is a strict expected failure only on a **stock** core: with `patches/0001` it passes (a parked commander stays awake for 40 s and then starts a schedule), and `BenchStockCoreControl` builds the stock core to show that it still fails |
| `bench_dualcmd.c`, `bench_dualcmd.toml`: two commanders, same node, same LDF, two buses, scripted responders with different data | `independent_buses`; `fault_on_bus0_only` (persistent checksum and header faults on bus 0: bus 1 keeps exact timing, data and clean status); `different_faults_on_each_bus`; `sleep_one_interface` (`T:dual_independence`, `T:dual_fault_isolation`) |
| `bench_dualresp.c`, `bench_dualresp.toml`: two responders, same node, two buses, scripted commanders | `concurrent_receive` (same instant, different data); `concurrent_publish`; `overlapping_traffic` (receivers at different byte positions of different frames); `fault_isolation`; `sleep_independent` |

Expected wire bytes come from `tests/bench_scenario.py`, which computes the LIN checksums with its own implementation (LIN 2.2A 2.3.1.5), so the C model's checksum is cross-checked, and
the frame handles and buffer offsets some scenarios poke at come from the generated `frames.json` (`bench_layout.h`). The tests fail when the generator or the driver is broken: making both
interfaces share frame-buffer offsets, making the driver ignore bad checksums, or making it expire timeouts on tick n instead of n+1 each turns the corresponding scenarios red.

`python3 -I tests/stage_c_benches.py DIR` writes a self-contained C-only tree (generated files, the BSD core sources, stubs, benches, `run.sh`) for a machine with a C compiler and no Python:
`CC=clang SAN=1 sh run.sh` (xfail scenarios are reported as `xfail`, the phase sweep runs 63 parameter sets). On the lab server (FreeBSD 15.1, amd64, clang 19) and on macOS arm64 all 174
checks pass (the harness, every scenario of the pair, dual-commander, dual-responder and last-frame benches under both first-header settings, the sweeps, the idle-window variants and the port-contract link checks), plain and with ASan+UBSan and live assertions.

### Scenarios for the review's findings and the patches' requirements (`bench_pair.c`, `bench_dualresp.c`, `bench_last.c`)

Added to the pair bench (same configuration, same process-per-scenario rule; the sweeps run from `tests/test_bench.py`): `busy_bus_no_idle_sleep` (RV-D2-01), `flag_survives_a_later_error` (RV-D2-03),
`commander_signal_write_in_progress` (RV-D2-04), `lost_sync_byte_returns_to_idle` (RV-D2-06), `two_publishers_arbitration` and `fault_for_one_listener_only` (the model checks itself, RV-D2-07),
`fault_slots` (the 33rd fault is refused, RV-D2-13), `sch_tick_return_value` (RV-D2-08), `status_word_bits` (reception and transmission paths separately, bus activity, RV-D2-10), `table_properties` (initial values of
subscribed signals, flag offsets, baud of both interfaces, the go-to-sleep slot, RV-D2-11), `status_and_events_from_the_model`, `response_cut_short_by_a_header` and `break_length_parameter` (RV-D1-10), `injected_events`,
`goto_sleep_api`, `sch_set_edge_cases`, `second_gts_to_sleeping_node`, `reserved_ids_ignored` (`T:reserved_ids_ignored`, ids 62 and 63 ignored like any foreign id), `failed_gts_does_not_sleep_commander`,
`idle_restart_on_any_event` (`T:idle_restart_on_any_event`), and the sweeps `flag_implies_data` (`T:flag_implies_data`: the commander's flag implies its data at 24 tick phases, the application polling between ticks),
`sch_start_latency` (`T:sch_start_latency`: after the NULL schedule, after go-to-sleep, after a re-init), `null_then_schedule_waits_for_the_slot` (`T:null_then_schedule_waits_for_the_slot`, LP-3.3 as written in spec revision 6: a schedule selected before the slot in progress has run out, also through NULL on the way, starts no earlier than the end of that slot and no later than one tick after it), `responder_idle_sleep_window` (`T:responder_idle_sleep_window` at 5000, 4000 and 9999 ms, three timer phases). In the dual-responder
bench: `idle_sleep_while_the_other_interface_sleeps` (RV-D2-05) and `id60_nonzero_first_byte_ignored` (RV-D2-02). `bench_last.c` (`tests/fixtures/bus_last.ldf`, responder on LI0, commander on LI1) puts the frame the
commander subscribes to at the very end of the frame buffer (RV-D2-09). The scenarios that need patch 0002, 0004 or 0005 (`commander_sleeps_any_schedule`, `own_wake_up_restarts_idle`, `foreign_id_event_ignored`,
`failed_init_safe` (which also calls `l_ifc_wake_up` on the failed interface, the call LP-11.10 names: RV-B-13), `flag_implies_data`, `sch_start_latency`) pass with the patches and **fail on a core without them**: `BenchReviewStockControl` in `tests/test_bench.py` builds the stock core to show it.

**Two host compile tests that are not bench scenarios** (`tests/test_app_names_header.py`, run by the ordinary suite, no virtual bus): `T:app_names_declares_the_api` (a translation unit that includes only the generated `lin_app_names.h` and calls `l_sys_init`, `l_ifc_init`, `l_ifc_wake_up`, `l_ifc_read_status` and, in a build with a commander, `l_sch_set` and `l_sch_tick` compiles with implicit declarations as errors; the benches include `lin_common_api.h` themselves and cannot show it) and `T:responder_only_has_no_schedule_api` (in a responder-only build a call of `l_sch_set` or `l_sch_tick` fails to compile with the function named; the same unit in a build with a commander compiles).

**Model additions** (`vbus.h`): the break length (`vb_set_break_bits`, default 13); the UART events a driver raises that the model used not to (a framing error and a receive overrun through `vb_fault_t.drop` = `VB_FAULT_FRAMING` /
`VB_FAULT_OVERRUN`, `LIN_LAST_RESPONSE_SHORT_ERROR` when a new header cuts a partly received response, `LIN_SYNC_OK` after every sync byte, `LIN_BAUDRATE_ADJUSTED` with `vb_set_baudrate_adjusted_events`); `vb_inject_event` (an event as a driver would
raise it, for events the model cannot produce on the wire); `vb_add_fault` returns the slot or -1 and `vb_fault_hits` says how often a fault hit; the checksum of ids 62 and 63 is no longer special-cased (reserved ids carry no response).
`DEV_ASSERT` is live in the bench builds that define `LIN_STUB_LIVE_ASSERT=1` (`BenchPairLiveAsserts` and the staged run: a failed assertion of the core aborts, RV-D1-12). The commander's status word showed bus activity at every tick, also in silence (RV-D1-08); it is closed by patch 0006 (below); the core's status word itself is optional (LP-7.4).

### The commander's bus-activity bit (`bench_pair.c`, patch 0006, RV-D1-08)

LIN 2.2A 7.2.5.8: bit 4 of the status word is set if the node has detected bus activity, and the word is read-reset; a commander updates its word at `l_sch_tick` only. Patch 0006 makes the tick pass "no activity" to the update unless the tick sent a header or
a driver event (or the commander's own wake-up pulse) came in since the previous tick. New scenarios (each: bit 4 clear before the stimulus, set after it, clear again after the next read in silence):

| Scenario | What it shows |
|---|---|
| `commander_silent_bus_no_activity` | NULL schedule, silent bus: three reads 500 ms apart keep bit 4 clear and the rest of the word clear (`commander_bus_activity_bit` in `tests/review/d1/d1_pair.c` is the same claim) |
| `commander_header_is_activity` | the tick that issues a header sets the bit, shown with the commander's transmitter muted (`vb_set_mute`: the driver accepts the header, no driver event can follow) |
| `commander_foreign_traffic_is_activity` | another node's header and the responder's answer, and a lone break event, are activity |
| `commander_wake_pulse_is_activity` | the commander's own wake-up pulse is activity |
| `commander_timeout_is_not_activity` | the driver's `LIN_NO_EVENT` with the timeout flag (the timer service: a response did not come) is not activity; a break event in the same place is |
| `init_clears_commander_activity_flag` | `l_ifc_init` clears the flag: a driver event that no tick has taken yet, then a re-initialisation on a silent bus: the first tick reports no activity (RV-D2-15; part A shows the injected event does count when a tick takes it) |
| `responder_activity_is_not_commander_activity` | a commander and a responder of one core on SEPARATE buses (`vb_attach(HW1, 1)`): the responder's driver events and its own wake-up pulse do not show as bus activity on the commander's silent bus; the commander's own driver event does (the control that lets the check fail; RV-D2-16: the mutants that let the responder's callback or its wake-up pulse write the commander's record survived every scenario that kept both interfaces on one bus) |
| `commander_status_trace` (spec section 14: `T:commander_status_otherwise_unchanged`, RV-B-12) | prints the commander's word after every tick of a mixed run; `BenchCommanderStatusTrace` (`tests/test_bench.py`) builds it on a core with patches 0001 to 0005 and on one with 0001 to 0006 and requires the two traces to be equal with bit 4 masked out ("nothing else changes"), bit 4 set at every tick of the first and only where there was activity on the second |

The first seven are strict expected failures on a core without patch 0006 (`SC_NEEDS_BUS_ACTIVITY`): `BenchReviewStockControl` (stock core) and `BenchWithoutPatch0006` (patches 0001 to 0005) show them failing (for `init_clears_commander_activity_flag` that control only shows the dependence on the patch as a whole: without it the bit is set at every tick; the line in `l_ifc_init` is pinned by mutant A77, `tests/review/repro_RV-D2-15.py`). Mutation check of the patch, one same-size edit each on the
patched core (done once, by hand, 2026-10-19): without the callback's note `commander_foreign_traffic_is_activity` and the break half of `commander_timeout_is_not_activity` fail; without the header's note only `commander_header_is_activity`; without the wake-up's note only `commander_wake_pulse_is_activity`;
"never activity" fails those three; counting `LIN_NO_EVENT` as activity fails only `commander_timeout_is_not_activity`; leaving the flag set by `l_ifc_init` alone (A77) fails only `init_clears_commander_activity_flag`; the stock tick ("always activity") and a flag the tick never clears fail the silent-bus scenario and the rest. The J2602 branch
(`lin_update_word_status_j2602`) has no bus-activity code at all (the bit is never set, for either role), so it needs no change and the bench has no J2602 configuration to show one.

**Size.** Patch 0006 adds about 68 bytes of code and 2 bytes of RAM (one byte per commander interface) to a two-commander build with the HC12 compiler, and nothing to a responder-only build (the patch lives under `SUPPORT_MASTER_MODE` and in the commander branch of `l_sch_tick`).

### The idle window from the last transition (`bench_pair.c`, `vbus.c`, RV-B-09, RV-F-29)

The standard measures a responder's idle window from the **last transition of the bus signal**, and its conformance test is strict at both ends (ISO 17987-6 PT-CT 64: 4 s < t < 10 s); the core measures from its own restart, when the driver reports an event. `responder_idle_sleep_5s` and
`responder_idle_sleep_window` used to measure from the start of a silent bus, which is the core's own restart (`l_ifc_init`), so the bench could not see any difference between the two. They now put one complete frame on the bus and take as the origin
the new `vb_last_transition_ns(bus)` of the model (`vbus.h`, additive: the end of the last byte or pulse the model has put on that bus, 0 on a bus that was always silent; a transmission that a read-back error, a new break or an abort cancelled does not count, see "Events for the data bytes a node receives" below), and require **4 s < t < 10 s strictly** from it. Three kinds of last frame, each run in every build of the scenario: **0** a frame the node takes part in (the header of its own id 16, which it answers),
**1** a frame of another node with a one-byte response (id 40, answered by the scripted node), **2** a frame of another node with an eight-byte response (id 50, from the script). The window scenario also keeps its earlier checks, now from the origin: not before the configured time, at most one tick
(and 0.2 ms) after it. Built for 4000, 5000 and 9999 ms at 500 µs, the three timer phases of before: 4000 and 9999 ms are the two accepted configurations with less than 1 ms to an end, which the generator accepts with its margin warning (`T:idle_margin_warning`).
Measured on the plain core with patches 0001 to 0006, 50 µs of polling included: after a frame of kind 0 or 2, 4000 ms asleep 4000.08 to 4000.43 ms after the last transition, 5000 ms 5000.08 to 5000.43 ms, 9999 ms 9999.08 to 9999.43 ms; after kind 1 up to 4000.48, 5000.48 and 9999.48 ms (that frame ends at another point of the tick grid); so the margin of 9999 ms at 500 µs to 10 s is at least 0.52 ms on this driver. **The driver of the model reports the last byte of a frame at the byte's end**, i.e.
at the origin: it has no event latency of its own (the 0.23 to 0.26 ms that spec revision 7 quotes for the virtual driver match the tick phase inside (n·U, (n+1)·U] rather than a delay between the transition and the callback); the origin is a stop bit (0.052 ms) later than the last edge of a UART byte, which makes the lower end of this check a little less strict and the upper end a little stricter than the standard's (the comment in `bench_pair.c` says so). A bus that has always been silent has no transition
and the scenario no longer measures from power-up: with a timer phase of 0 the first tick coincides with the restart and the sleep comes at exactly n·U, which is not strictly more than 4 s at 4000 ms (the closed lower end of the rule); that case (ISO 17987-6 PT-CT 65) belongs to the port's test `T:idle_window_from_transition`.
**The model itself was the deviant (RV-F-29, found by this section's first version).** LP-11.9 requires a port to raise an event for every byte it receives while the node is idle. The model did not: after a PID the core answered IGNORE for, it delivered nothing for the response bytes, so the core's last event was the PID, the length of that response (1.25 ms for one data byte, up to about 5 ms for eight) before the end of the frame, and a node at 4000 ms slept below 4 s from the last transition
(3998.98 ms after a frame of kind 1). The S12X port does not have this defect: its engine counts every byte as activity and the CPU leg gives the core a `LIN_NO_EVENT` once per tick that saw one (4000.48 ms after the same frame on the port; an earlier version of this section said the port behaved like the model: it was wrong, as the reproducer `tests/review/repro_RV-F-29.py`, which ran both, shows).
The model now delivers, for every byte received while the node is awake and idle (`PH_IDLE`), `LIN_NO_EVENT` with the timeout flag clear, which the core answers by restarting the idle count and doing nothing else (a commander does not take it as bus activity, patch 0006). Those events are counted in the new `vb_events_t.idle_bytes` (and `idle_byte_last_ns`) and **not** in `count[LIN_NO_EVENT]`, which keeps meaning the timer service's timeouts, as `timeout_phase` (`count_of(HW1, LIN_NO_EVENT) == 0`) and `partial_response_error` use it; no other scenario changed.

### Patch 0008: the responder's idle count through a cut header or response (`bench_pair.c`, RV-B-14, gap G-20)

A responder configured near 10 s (9991 to 9999 ms at 500 µs) slept after 10 s from the last transition when the last event was a header cut off after its sync byte or a frame cut off after a data byte (ISO 17987-6 PT-CT 64.4 to 64.7), because the core's idle count ran only in the node state `IDLE` and `CallbackHandler` restarted it for the response timeout too (RV-B-14; reproduced on this model and on the S12X port, `tests/review/repro_RV-B-14.py`). Patch 0008 (`idle-through-timeouts`) makes the count run in every awake state, holds it at 0 where the node cannot sleep, and leaves a `LIN_NO_EVENT` with the timeout flag out of the events that restart it. New scenarios in `bench_pair.c`, all strict expected failures on a core without the patch (`SC_NEEDS_IDLE_THROUGH`, flagged `xfail`) except the control:

| Scenario | What it shows |
|---|---|
| `idle_window_complete` (parameter: timer phase in µs) | the control: a complete frame the node answers; passes on every core |
| `idle_window_cut_header` (phase) | the PID of id 16 never arrives (VB_FAULT_DROP at every listener; the model still puts it on the wire): the node sleeps strictly inside 4 s < t < 10 s from the end of the last byte it received, and from its last event (the sync byte) never before the configured time and at most one tick (and 0.2 ms) later |
| `idle_window_cut_response` (phase) | id 1 with three data bytes, the checksum never arrives: the same, with the response timeout reported once (`count[LIN_NO_EVENT] == 1`); the node's last event is the third data byte (RV-B-15), so the strict lower end holds for this frame too |
| `idle_timeout_event_is_not_activity` | in the node state `IDLE`: an injected `LIN_NO_EVENT` with the timeout flag does not restart the count (the node sleeps on time), the same event with the flag clear does (LP-11.9) |
| `idle_count_runs_out_while_waiting` | forced: the count is set to 3 ticks while the node waits for a PID; it stays at 0 (no wrap) and the node sleeps at the first tick that finds it in `IDLE`, not from the waiting state (LP-8.3 (3)) |
| `responder_idle_trace` | the responder's node state, status word, event count and the commander's word at every timer tick of a mixed run with a header and a frame cut off, plus the idle count: the input of `BenchResponderTrace` |

**Origin of the standard's measure** (the convention of `tests/review/d2/idle_cut.c`): the end of the last byte the node received. The dropped PID or checksum is still on the wire in the model, so `vb_last_transition_ns()` less one byte time is used, up to one bit time (52 µs) later than the last edge: the time measured is a lower bound. The window scenarios run at five phases of the 500 µs timer (`BenchPair.test_idle_window_after_cut_frame`), in the 5000 ms build and in the 4000 and 9999 ms builds, also under ASan and UBSan.
Measured at 9999 ms and 500 µs, in ms after that origin (five phases): complete frame 9999.08 to 9999.43 (as before); header cut off 9999.00 to 9999.35 (**10008.50 to 10008.85 before the patch**); frame cut off 9999.06 to 9999.46 (**10004.86 to 10005.21 before the patch**), the same after the node's last event, the third data byte (with the model's events for received data bytes and its corrected last transition; an earlier measurement from a late origin gave 9994.75 to 9995.10 and 3.9958 s at 4000 ms, see below).

**A second place where the model deviated from LP-11.9, found by this patch (RV-B-15): it raised no event for the data bytes of a response the node receives. Fixed, next section.** **Not covered on the bench:** a bus held dominant after the cut (PT-CT 64.5, 64.7): the model's awake nodes ignore a dominant pulse; the port tests' `sim_inject_dominant` is the means.

**Size.** Patch 0008 adds about 13 bytes of code (all in `lin.o`) to a build with the HC12 compiler and no RAM; no declaration follows a statement in the patch (`S12BuildAdaptations` counts none in the patched files).

Controls (`tests/test_bench.py`): `BenchWithoutPatch0008` builds the stock core and a core with 0001 to 0007 at 4000, 5000 and 9999 ms: the cut-header, cut-response, timeout-report and run-out scenarios fail (and carry `xfail` in the list), the control passes, and at 9999 ms the cut frames fail the strict `t < 10 s`. `BenchHalfPatch0008` edits the build copy of the patched `lowlevel/lin.c`: without the running part the cut header, cut response and run-out scenarios fail and the timeout-report scenario passes; without the reload part the timeout-report scenario and the cut response fail and the others pass; a count that wraps instead of holding at 0 fails the run-out scenario only. `BenchResponderTrace`: state, status word, event count and the commander's word are equal at every tick on a core with 0001 to 0007 and on the patched one over the mixed run; the idle count is never above the unpatched one, equal where only complete frames were on the bus and lower after a cut. `tests/test_patches.py` `IdleThroughTimeouts`: the patch touches the two places of `lowlevel/lin.c` and the markers, removes one line, and every other scenario prints and returns the same on both cores (both first-header modes; the window scenario and the control at three phases).


### Events for the data bytes a node receives, and the model's last transition (`vbus.c`, `bench_pair.c`, RV-B-15)

**The defect (RV-B-15, MINOR, bench only).** LP-11.9 says a port raises an event for every byte it receives. The model did it for a byte received while the node is idle (RV-F-29) but for a response the node receives (`PH_RXRESP`) it reported the end of the response only (`LIN_RX_COMPLETED` or `LIN_CHECKSUM_ERROR`). The core's own response timeout, which restarted the idle count, hid that until patch 0008 stopped it: after a frame cut off after its third data byte the node's last event was the PID, 34 bit times (1.77 ms) before the end of that byte, and at 4000 ms the model slept 3998.46 to 3998.71 ms after it, below the standard's 4 s (PT-CT 64.6). The S12X port and the lite core raise the events and were not affected. The model now calls `emit_idle_byte` for every data byte received in `PH_RXRESP` (`LIN_NO_EVENT`, timeout flag clear, at the end of the byte; counted in `vb_events_t.idle_bytes`, not in `count[LIN_NO_EVENT]`), and the checksum keeps its own event. The lite bench's UART model (`tests/lite/lite_uart.c`) had the same gap and gets the same one-line change. No existing scenario changed its result on the bench, the lite bench or the two port suites.

**A second defect in the model, found while checking it: `vb_last_transition_ns()` was the end of everything scheduled.** Id 1 (CmdA) is a frame the commander (LI0) publishes, so when the scripted header of the cut-response scenario puts it on the wire LI0 starts its own eight-byte response next to the scripted one (the wire is the AND of the two), and the read-back error at the dropped checksum cancels it after the third data byte. `busy_until`, which the accessor returned, had been moved to the end of all nine bytes when the response was scheduled and stayed there: the "last transition" was 2.6 ms too late, and every time measured from it 2.6 ms too short. The first figures for the cut frame (3995.9 to 3996.1 ms at 4000 ms, "the PID is 4.4 ms before the last byte") carried it; so did `d2/idle_cut.c` and RV-B-15's numbers. The accessor is now the end of the last byte, break or pulse that was delivered, or is still to come and that no read-back error, new break or abort has cancelled (`last_edge` and the live events); `busy_until` is unchanged and still drives the bus-busy rule, for the lite UART model too through the new `vb_ext_busy_until_ns()` (`lite_uart.c` had refused a header with `t0 < vb_last_transition_ns()`, which after a cancelled transmission is earlier than the model's `now_ns < busy_until`; one rule now). The S12X build of `idle_cut.c` is unaffected (its origin did not move: both instances are port engines there, and the commander's response is not cancelled).

**Result.** With both changes a responder at 4000 ms and 500 µs sleeps, after the end of the third data byte of a frame cut off, 4000.06 to 4000.46 ms (five timer phases; `idle_cut_response` at phases 0 and 250: 4000.46 and 4000.21), and at 9999 ms 9999.06 to 9999.46 ms; the node's last event is that byte (`idle_window_after` now asserts `t_event == origin` for all three frames and the strict 4 s lower end for the cut response too). New scenario `rx_data_bytes_are_events` (a CmdA response: eight events, the last one byte time before `LIN_RX_COMPLETED`, `count[LIN_NO_EVENT] == 0`): it fails on the model without the change, and it is listed in `NOT_ON_A_PORT` of both port test modules (a port's engine notes bus activity once per timer tick that saw a byte and its sim counts no per-byte events; the port's behaviour is shown by the idle-window runs of `d2/idle_cut.c`). Patch 0008's header carried the first, wrong figures; `tools/patches/build_patches.py` now states the corrected ones (`patches/SHA256SUMS` follows; the diff of the patch is that header text only). **Not changed:** the bytes a node transmits raise no event of their own (its response is reported at its end or at a read-back error, the last transition on the bus, so no idle window differs).

## The `LIN_DRV_*` contract, as the core uses it (what a port must implement)

Read from `lowlevel/lin.c` and the header comments of `lin_driver.h`; `vbus.c` is the reference.

1. **Return values: success is 0.** `lin.c` compares `LIN_DRV_*` results with the SDK's `STATUS_SUCCESS` (0), although
   `lin_status_t` names `LIN_SUCCESS` as 2. A port that returns `LIN_SUCCESS` makes `l_ifc_init` fail.
2. **State.** The driver owns the `lin_state_t` that `lin.c` passes to `LIN_DRV_Init` and keeps `currentNodeState`
   (`IDLE`, `SLEEP_MODE`, `RECV_SYNC`, `RECV_PID`, `RECV_DATA`, `SEND_DATA`, ...) current: `lin_lld_timeout_service` switches on it
   (idle supervision only in `IDLE`, header timeouts in the header states, an abort in `SEND_DATA`).
3. **Events.** Set `state->currentEventId` and `currentId` (the 6-bit id, not the PID) and call the installed callback, in this order
   per frame: `LIN_RECV_BREAK_FIELD_OK` (resets the core's frame timeout), `LIN_PID_OK` (or `LIN_PID_ERROR`, `LIN_SYNC_ERROR`), then
   one of `LIN_TX_COMPLETED`, `LIN_RX_COMPLETED`, `LIN_CHECKSUM_ERROR`, `LIN_READBACK_ERROR`, `LIN_FRAME_ERROR`, or `LIN_NO_EVENT`
   with `timeoutCounterFlag` set (a timeout).
4. **PID_OK decides the response, inside the callback.** The core answers with `LIN_DRV_SendFrameData` (publisher), `LIN_DRV_ReceiveFrameData`
   (subscriber) or `LIN_DRV_AbortTransferData` (ignore); no call means no response. The commander receives its own header through the
   same path (read-back of its break, sync and PID), so `LIN_PID_OK` fires on the node that sent the header too.
5. **Checksums.** `SendFrameData` appends the checksum, `ReceiveFrameData` checks it: enhanced (PID included) for ids 0..59, classic for 60 and 61.
6. **Timeouts.** `LIN_SetTimeoutCounter(n)` arms a counter that `LIN_DRV_TimeoutService` decrements each timer tick while a response is
   being sent or received; follow the core's own convention (`cnt-- > 0` before expiry, i.e. expiry on tick n+1) — with expiry on tick n
   a one-byte response can outlast its timeout depending on tick phase (the bench hit this). On expiry call the callback with
   `LIN_NO_EVENT` and `timeoutCounterFlag` true, then go idle.
7. **Partial responses.** `LIN_DRV_GetReceiveStatus` returns the data bytes still missing; the core raises `LIN_LLD_NODATA_TIMEOUT` only if
   `state->rxSize` (the requested size) is larger than that, i.e. at least one byte arrived.
8. **Sleep.** `LIN_DRV_GoToSleepMode` sets `SLEEP_MODE`; a sleeping node ignores bytes until a wake-up pulse or a break (`LIN_WAKEUP_SIGNAL`);
   `LIN_DRV_SendWakeupSignal` sends the pulse (250 us to 5 ms, LP-8.5). A port must report the wake-up on the first break after the sleep and be ready for frames within
   100 ms (hardware: `TEVstart`, 1.0 s); it may process or lose that first header (the standard allows both, so no test asserts either). Pulses of 250 us or more must wake,
   pulses under 150 us should not (`T:wake_pulse_thresholds`). **`LIN_DRV_MasterSendHeader` must work from sleep** (LP-11.6): the commander's own break wakes it and the
   bus; the open core's `lin_lld_tx_header` does not check the state, so the port decides, and a port that returns an error there stalls a schedule
   that is started after a long park (an earlier version of the driver model did exactly that; the bench now requires otherwise).

### The symbols a port must define (`T:port_contract_symbols`)

Measured, not read: `tests/test_port_contract.py` compiles the core (`coreapi/`, `transport/`, `diagnostic/`, `lowlevel/lin.c`) and a generated configuration (dual-commander,
dual-responder, single channel with an inert second interface; `state_in_cfg = false`, so `lin.c` defines the state arrays) and lists what is left undefined; the table is that list, plus the
two symbols that only a compiler without `inline` needs (below). `tests/stubs/lin_port_stub.c` defines exactly these symbols with empty bodies, and the core, the configuration and that stub link with
no undefined and no duplicate symbol. Everything else the core needs comes from itself and from `lin_cfg.c`.

<!-- port-contract:begin -->
| Symbol | Must do |
|---|---|
| `LIN_DRV_Init(instance, linUserConfig, linCurrentState)` | keep the `lin_state_t` pointer for the instance (item 2), set up the UART for 19200 baud, return 0 (item 1) |
| `LIN_DRV_Deinit(instance)` | release the instance; return 0 |
| `LIN_DRV_InstallCallback(instance, function)` | store the callback the driver calls for every event (item 3); return the previous one |
| `LIN_DRV_EnableIRQ(instance)`, `LIN_DRV_DisableIRQ(instance)` | enable and disable the instance's interrupts; return 0 (no-ops on the host) |
| `LIN_DRV_TimeoutService(instance)` | called every `TIME_OUT_UNIT_US`: count the response timeout down, expiry on tick n+1 (item 6) |
| `LIN_SetTimeoutCounter(instance, timeoutValue)` | arm the timeout counter for the transfer in progress (item 6) |
| `LIN_DRV_MasterSendHeader(instance, id)` | send break, sync and the PID of `id` (the driver adds the parity), **also from sleep** (item 8) |
| `LIN_DRV_SendFrameData(instance, txBuff, txSize)` | send the response and its checksum (item 5), only after `LIN_PID_OK` (item 4) |
| `LIN_DRV_ReceiveFrameData(instance, rxBuff, rxSize)` | receive `rxSize` data bytes and the checksum (items 4, 5, 7) |
| `LIN_DRV_AbortTransferData(instance)` | ignore the response of this frame (item 4); go idle |
| `LIN_DRV_GetReceiveStatus(instance, bytesRemaining)` | data bytes still missing (item 7) |
| `LIN_DRV_GoToSleepMode(instance)`, `LIN_DRV_GotoIdleState(instance)` | enter sleep (state `SLEEP_MODE`) and leave it for `IDLE` (item 8) |
| `LIN_DRV_SendWakeupSignal(instance)` | a dominant pulse of 250 us to 5 ms (item 8) |
| `LIN_DRV_GetCurrentNodeState(instance)` | the `currentNodeState` the driver keeps (item 2) |
| `LIN_ProcessParity(x, typeAction)` | **called by the core** (`lin_process_parity` in `lin.c`, through the inline wrapper `LIN_DRV_ProcessParity`). `typeAction` 0 (make): `x` is an id, return the PID. `typeAction` 1 (`CHECK_PARITY`): `x` is a PID, return the 6-bit id if both parity bits are right and **0xFF** if not. P0 = ID0^ID1^ID2^ID4, P1 = ~(ID1^ID3^ID4^ID5) (LP-2.3). Vectors (id to PID): 0x00 to 0x80, 0x01 to 0xC1, 0x02 to 0x42, 0x03 to 0x03, 0x0F to 0xCF, 0x10 to 0x50, 0x3B to 0xFB, 0x3C to 0x3C, 0x3D to 0x7D, 0x3E to 0xFE, 0x3F to 0xBF; flipping either parity bit gives 0xFF (bench `parity_vectors`) |
| `LIN_MakeChecksumByte(buffer, sizeBuffer, PID)` (*) | the checksum byte: inverted sum with end-around carry, **enhanced** (PID added first) except for PID 0x3C and 0x7D (ids 60 and 61), which are classic (LP-2.4). Vectors: data `4A 55 93 E5`: PID 0x3C gives 0xE6, PID 0xCF gives 0x17; the go-to-sleep data `00 FF FF FF FF FF FF FF` with PID 0x3C gives 0x00 (bench `checksum_vectors`). The driver's own transmit and receive checksums must be this function's result |
| `LIN_AutoBaudCapture(instance)` (*) | slave-side baud-rate capture from a timer input; the generated configuration installs no timer callback (`timerGetTimeIntervalCallbackArr` is all NULL), so the core never calls it. A port without auto-baud returns `LIN_IFC_NOT_SUPPORT`, as upstream's `lin_driver.c` does for an instance it cannot serve |
<!-- port-contract:end -->

(*) Referenced only by the `static inline` wrappers in `lin_driver.h` (`LIN_DRV_MakeChecksumByte`, `LIN_DRV_AutoBaudCapture`). A compiler that has no `inline` (CodeWarrior for the S12 with
`-Dinline=`) emits the wrappers as ordinary static functions, and then the linker needs both; with C99 inline they are never emitted and a link without them works. Define all 19 and the compiler does not matter.
The three configurations (dual-commander, dual-responder, single channel with an inert second interface) need the same 17 symbols: even a responder-only build references
`LIN_DRV_MasterSendHeader` (`lin_lld_tx_header` is not guarded by the role switch), so a responder port cannot leave it out. 17 + the two marked (*) = 19.

**`lin_j2602_proto.c` must be compiled and linked in every build**, also with `SUPPORT_PROTOCOL_J2602 0`: `coreapi/lin_common_api.c` and `lin_common_proto.c` call `lin_update_word_status_j2602` outside any
`SUPPORT_PROTOCOL_J2602` guard (checked in upstream; the function itself is defined above the guard in `lin_j2602_proto.c`). Leaving the file out gives one undefined symbol, `lin_update_word_status_j2602`
(`test_port_contract.py` shows it).

Model assumptions the SDK source would settle (none of it is available here): response space of 4 bits; a break wakes a sleeping node
and either also starts that header or loses it (the first-header switch; the first version of the model always started it and one scenario asserted that,
which has been removed); a missing response raises no driver event (`no_response_characterization`);
interrupt enable/disable are no-ops; a commander in sleep can send a header (LP-11.6; the first version of the model refused, which was
our assumption and not the open core's, so the bench could not have found the problem the spec author's requirement now closes).

## Which properties it covers

| Property (`spec/lincp-profile.md` section 14) | Where |
|---|---|
| `T:frame_pid_table`, `T:checksum_classic_enhanced` | `test_pid.py`, bench `checksum_vectors`, wire-level ids in every bench |
| `T:header_parity_ignored`, `T:readback_abort` | bench `header_parity_error`, `readback_error_tx`, `break_lost` |
| `T:slot_strict_boundary`, `T:j3068_*` | generator tests (`test_config_and_slot_rules.py`); bench `session`, `frame_times` for real timing |
| `T:schedule_switch_at_slot_start`, `T:null_and_sleep_schedules` | bench `schedule_switch_at_slot_start`, `null_schedule`, `sleep_and_wake` |
| `T:multiframe_*`, `T:bytearray_init_order`, `T:no_signal_flags_by_default`, `T:inert_interface_names` | `test_names.py`, `test_config_and_slot_rules.py`, `test_inert.py`, `test_packing.py` |
| `T:frame_flag_set_rx_tx` | bench `session`, `core_harness.c` |
| `T:signal_atomic_rw` | the response half: bench `signal_write_in_progress`; the read half and a real preemption need threads or hardware: **not covered** |
| `T:response_error_set_clear` | bench, **expected to fail** on track A (G-1, accepted deviation) |
| `T:commander_no_idle_sleep` | bench; passes with `patches/0001`, fails on the stock core (control test) |
| `T:no_response_no_error` | bench `no_response_characterization` |
| `T:commander_header_from_sleep` | bench `commander_header_from_sleep` (also on the stock core) |
| `T:go_to_sleep_frame`, `T:commander_sleeps_after_command`, `T:responder_sleeps_on_command`, `T:wake_by_pulse`, `T:wake_by_break`, `T:wake_pulse_thresholds` | bench `sleep_and_wake`, `wake_by_break`, `wake_pulse_thresholds`; the wake scenarios run under both first-header settings |
| `T:responder_idle_sleep_5s`, `T:responder_idle_sleep_window` (LP-8.3, revision 7) | bench `responder_idle_sleep_5s` and `responder_idle_sleep_window` (4000, 5000 and 9999 ms at 500 µs, three timer phases, three kinds of last frame: the node's own, another node's with one and with eight data bytes): origin the last transition of the model's bus, bound strict, 4 s < t < 10 s (the idle-window section, above) |
| `T:idle_window_after_cut_frame` (LP-8.3, LP-11.9, G-20, spec revision 15, patch 0008) | bench `idle_window_complete`, `idle_window_cut_header`, `idle_window_cut_response` (`BenchPair.test_idle_window_after_cut_frame`: five timer phases, 4000, 5000 and 9999 ms; the dominant-bus kinds are **not covered** on the bench, see above), `idle_timeout_event_is_not_activity`, `idle_count_runs_out_while_waiting`; controls `BenchWithoutPatch0008` (stock core and 0001 to 0007: they fail), `BenchHalfPatch0008` (each part is needed), `BenchResponderTrace` (nothing else changes); `tests/review/repro_RV-B-14.py` runs the same frames on the model and on the S12X port |
| `T:rx_data_bytes_are_events` (LP-11.9, RV-B-15) | bench `rx_data_bytes_are_events` (model and lite bench; not on a port): the data bytes of a received response are driver events, one each, at the end of the byte |
| `T:idle_window_realised`, `T:idle_margin_warning` (LP-8.3, V-19, revision 7) | **generator tests**, not the bench: `tests/test_generator_rules.py` `IdleWindow` (the refusals and the largest accepted values, the margin warning), `tests/test_config_and_slot_rules.py` `test_responder_idle_range` |
| `T:commander_status_otherwise_unchanged` (LP-7.4) | bench `commander_status_trace`, run through `BenchCommanderStatusTrace` (`tests/test_bench.py`): a core with patches 0001 to 0005 and one with 0001 to 0006 give equal traces with bit 4 masked out (RV-B-12) |
| `T:idle_window_from_transition`, `T:commander_break_length`, `T:port_uninitialised_instance_safe` (spec revision 7, LP-11.9, LP-2.3, LP-11.10) | **the port suites**: tests of a port, not of the core or the generator; for the S12X port (host, 2026-11-03) `tests/ports/s12x-xgate/c/port_bench.c` `idle_window_from_transition` (eight kinds of last event, run by `PortIdleWindowFromTransition`), `commander_break_length` and `port_uninitialised_instance_safe`, with `L`, `E`, the shortfall and the one failing configuration stated in `ports/s12x-xgate/INTEGRATION.md` section 10 (the bench's `responder_idle_sleep_window` runs over the port's register-level model as `T:responder_idle_sleep_window`, which is not the same test: one tick source, three kinds of last frame) |
| `T:dual_independence`, `T:dual_fault_isolation`, `T:dual_mixed_roles` | `bench_dual*`, bench `pair` (mixed roles) |
| `T:port_return_zero`, `T:timeout_phase_sweep`, `T:partial_response_error`, `T:id61_ignored` | bench scenarios of the same names |
| `T:state_in_cfg_false_links_with_stock_lin_c` | `test_compile.py` (link check against the stock `lowlevel/lin.c`) and every bench (they use the stock `lin.c`) |
| `T:codewarrior_build` | a build with the HC12 compiler, which the public suite does not run |
| `T:ids_and_user_config_const` (LP-11.12) | `tests/test_const_lists.py`: the objects are const in the generated C and in a read-only section of the compiled object (gcc and clang), mutable with `const_tables = false`, no message under `-Wall -Wextra -Wconversion`; the whole pair bench runs on the default (const) build in `BenchPair` and on a `const_tables = false` build in `BenchMutableTables`; the bench's driver model keeps a copy of the configuration it got in `LIN_DRV_Init` and fails a run in which it changed (scenario `driver_config_untouched`, parameter 1 writes it) |
| `T:no_tl_descriptor_without_transport` (G-5, patch 0007) | `tests/test_patches.py`, `NoTlDescriptor`: no `g_lin_tl_descriptor_array` in the object or the linked bench of the patched core (present on the stock core and on 0001 to 0006), every bench scenario unchanged, preprocessed sources equal with `SUPPORT_TRANSPORT_LAYER` forced to 1 |
| `T:single_writer_context` (lint over firmware), `T:sch_set_vs_tick_atomic` (gap G-4b), `T:frame_flag_take_no_loss` (track B), `T:state_in_cfg_true_with_patched_lin_c` (needs a patch) | **not implemented**: not testable on track A in this repository |
| Sleep and wake **restart at `Ver` with start values** (LP-8.6) | **not covered**: application behaviour, not the core's |
| Both cores agree on a randomised bus trace | `tests/test_lite_diff.py`, see the last section |
| Interrupt preemption, XGATE priorities and stack | **not covered**: needs the port and hardware (Phase 5) |

## The lite core on the bench (`tests/lite/`, `tests/test_lite*.py`)

`spec/lite-core.md` section 8 asks for a second driver model for the same virtual bus, the scenarios run against it, and a differential run against the open core. All three exist.

```
 generated lite_cfg.c ─┐
 lite/src/lite_core.c  ├─►  l_sch_tick / l_sch_set / l_ifc_*  ◄─ the bench programs (bench_pair.c adapted, dual benches unchanged)
 (ours, no upstream)   │               │  lite_port_* operations down, lite_event / lite_timeout_tick up   (lite/include/lite_seam.h)
                       │      tests/lite/lite_uart.c    ◄─ the seam driver model: a byte engine on the external-node hook of vbus_ext.h
                                         │
                                tests/bench/vbus.c  (-DVB_EXTERNAL_DRIVER)  ◄─ the SAME bus, faults, frame log, scripted nodes and virtual time
```

* **The bus is unchanged.** `vbus.c` is compiled with `-DVB_EXTERNAL_DRIVER` and the lite model registers as the external node of each hardware instance (`vb_ext_register`), as the S12X port's register-level model does. Five small **additive** entry points were added to `vbus.c`/`vbus_ext.h` for it (`vb_ext_tx_pulse`, `vb_ext_response_space_bits`, `vb_ext_baudrate_adjusted_events`, `vb_ext_note_idle_byte`, `vb_ext_is_muted`); the open-core model's behaviour is untouched (`BenchPair*` pass as before). `tests/lite/compat/` supplies the few names `vbus.c` and the bench programs take from the open core's `lin.h` (the event ids, the node-state names, the state record `vb_inject_event` fills), written from how they are used.
* **The model follows the built-in one rule by rule** (`deliver_break`, `deliver_byte`, `listener_byte` of `vbus.c`): the same events at the same instants, so the same scenario means the same thing on both cores. It adds what a port's engine has: the operations of the seam, an event per byte while idle (LP-11.9) and the bytes' read-back.
* **The scenarios.** `tests/lite/adapt.py` builds the lite version of `bench_pair.c` (and `bench_last.c`) from the open core's bench source at build time, so the bench stays one source: six scenarios that reach into the open core's own tables or events (`truncated_response`, `signal_write_in_progress`, `commander_signal_write_in_progress`, `port_return_zero`, `table_properties`, `driver_config_untouched`) are replaced by `tests/lite/lite_pair_scenarios.inc`, a few names are mapped (`l_ifc_goto_sleep`, the flag table, the checksum and parity helpers), and the open core's strict expected failures become requirements. **All 63 pair scenarios (56 plain, 7 parameterised), the dual-commander, the dual-responder and the last-frame benches pass on the lite core under both settings of the first-header switch, plain and under AddressSanitizer and UBSan** (`tests/test_lite_bench.py`); `response_error_set_clear` passes (`T:response_error_set_clear`), and the sweeps (flag implies data at 24 tick phases, schedule start latency, the idle window at three timer phases and at 4000 and 9999 ms, the timeout phase sweep at 63 parameter sets, the wake-pulse thresholds) pass.
  The classification of all 73 scenario functions (44 unchanged, 11 adapted, 6 replaced, none excluded in `bench_pair.c`, and the lite-only `response_never_starts_goes_idle` and `no_start_timeout_never_early`) is in `tests/lite/README.md` (spec `lite-core.md` section 8, RV-L-19). Expected values that changed because the lite core keeps bits 0, 1, 3, 4 of the status word only (revision 2): `status_word_bits` no longer expects the last-PID byte or the overrun bit. Expected values that changed because the lite core owns `response_error` (LP-7.2): the application does not write the signal, `RespA` carries it clear on the wire unless an error set it (`W_RESPA_ERR`), and `readback_error_tx` expects the frame after the error to carry it and the one after that to be clear again.
* **The unit test** (`tests/lite/core_unit.c`, `tests/test_lite.py`) plays the port and both timers against the core and a hand-written table fixture (`tests/lite/fixtures/mini`): the schedule runner and its start latency, every decision of a PID event, response_error set and cleared, sleep and wake, the idle window (`n + 1` ticks), the header and response timeouts, the loss-free flag pair and the atomic take (events held back while the critical section is held), signal packing, the commander's activity bit. It builds the core with `-std=c90 -pedantic -Wall -Wextra -Wconversion -Werror`.
* **The differential run** (`tests/test_lite_diff.py`, `tests/lite/diff_run.c`): the same random application and bus on both cores, the traces compared; what is compared, the window and **the declared differences are listed in the docstring of `tests/test_lite_diff.py`** and in `lite/DESIGN.md`. The run reports its numbers (traces, samples, frame slots).

| Property | Where on the lite core |
|---|---|
| `T:lite_matches_open_core_on_the_wire`, `T:lite_matches_open_core_flags_and_status` | `test_lite_diff.py` |
| `T:lite_idle_window_realised` (the V-19 table at the unit `U`) | bench `responder_idle_sleep_window` (5000, 4000, 9999 ms at 500 µs) and the generator test of the idle ticks (`tests/test_lite_gen.py`) |
| `T:response_error_set_clear`, `T:frame_flag_take_no_loss` | bench `response_error_set_clear`; `core_unit.c` (`t_flags`: a completion held back by the critical section is not lost by `take`, and the pair loses none) |
| `T:sch_set_vs_tick_atomic` (LP-10.3) | `core_unit.c`: `l_sch_set` takes the critical section the tick takes; **real preemption is not covered** (rung 1 on the XET256) |
| `T:lite_ram_budget` | `lite/DESIGN.md` section 9 (a measurement with the target compiler, not a host test) |
