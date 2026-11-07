<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# `tests/lite`: the lite core's tests and the classification of the bench scenarios

The lite core (`lite/`) is tested by (1) `core_unit.c`, a unit test against a mock port (strict C90, ASan and UBSan); (2) the open core's bench programs run against a second driver model, `lite_uart.c`, that speaks the seam of `spec/lite-core.md` section 5 on the same virtual bus (`tests/bench/vbus.c`); (3) a differential run, `diff_run.c` with `tests/test_lite_diff.py`, of the open core (patches 0001 to 0008) against the lite core under one random application and one random bus; (4) the generator's tests (`tests/test_lite_gen.py`). `adapt.py` builds the lite version of `bench_pair.c` and `bench_last.c` from the open source at build time (the bench stays one source of truth); the dual programs run as they are.

## Classification of the 73 scenario functions (`lite-core.md` section 8, RV-L-19)

`bench_pair.c` 61, `bench_dualcmd.c` 4, `bench_dualresp.c` 7, `bench_last.c` 1. **Run unchanged:** 44 of the 61 of `bench_pair.c` and all 11 dual ones. **Adapted** (a text substitution of `adapt.py`, the check itself kept): 11 of `bench_pair.c` and the one of `bench_last.c`. **Replaced** by a lite equivalent (`lite_pair_scenarios.inc`): 6. **Excluded: none.** Two scenarios are new and have no open-core counterpart: `response_never_starts_goes_idle` (`T:response_never_starts_goes_idle`) and `no_start_timeout_never_early` (`T:no_start_timeout_never_early`; parameterised: tick phase and response space). The scenarios that are strict expected failures on the open core (response_error G-1, commander idle sleep G-9) are passing requirements on the lite core; the test fails if any scenario is still marked expected-failure.

RV-L-19 counted 17 functions of `bench_pair.c` that mention `g_lin_*`, `l_ifc_goto_sleep`, injected driver events or the driver's timeout events; this table is the list (6 replaced and 11 adapted in `bench_pair.c`). The scenarios that inject events (`injected_events`, `status_and_events_from_the_model`) and the ones that characterise the driver's timeout events (`no_response_characterization`, `lost_sync_byte_returns_to_idle`) run **unchanged** here because the event numbers of the seam are the engines' and the model's `vb_inject_event` calls `event()` directly, and the replaced `truncated_response` is the one that really reached into the open core's timeout counter. None is excluded, so no gap results.

| Scenario | Class | Why |
|---|---|---|
| `session` | adapted | `response_error` is the core's (LP-7.2): the application does not write it, it is 0 on the wire unless an error set it |
| `header_parity_error` | unchanged |  |
| `checksum_error_rx` | unchanged |  |
| `readback_error_tx` | adapted | the next RespA carries `response_error` (the open core never sets it), the one after it does not |
| `truncated_response` | replaced | reaches into the open core's driver events and timeout counter: the lite version cuts the response on the bus and checks the core's `rx_count` timeout (LP-11.4 c) and `response_error` |
| `no_response_characterization` | unchanged |  |
| `break_lost` | unchanged |  |
| `sleep_and_wake` | unchanged |  |
| `wake_by_break` | unchanged |  |
| `wake_pulse_thresholds` | unchanged | (flags: args) |
| `driver_config_untouched` | replaced | LP-11.12 is about the open core's driver configuration and identifier lists; the lite core has none as mutable objects, so only the normal-schedule half runs (parameter 0) (flags: args) |
| `model_first_header_switch` | unchanged |  |
| `responder_idle_sleep_5s` | unchanged |  |
| `commander_no_idle_sleep` | unchanged | expected failure on the *stock* open core (G-9, patch 0001): the lite core has no gap, the flag does not apply (flags: xfail_stock) |
| `commander_header_from_sleep` | unchanged |  |
| `response_error_set_clear` | adapted | strict expected failure on the open core (G-1), an ordinary requirement here; the application does not write the signal (flags: xfail) |
| `frame_times` | unchanged |  |
| `id61_ignored` | unchanged |  |
| `checksum_vectors` | adapted | the checksum helper is the model's (`lu_checksum`), not the open core's `LIN_MakeChecksumByte` |
| `parity_vectors` | adapted | the parity helper is the model's (`lu_parity`) |
| `timeout_phase` | unchanged | (flags: args) |
| `schedule_switch_at_slot_start` | unchanged |  |
| `null_schedule` | unchanged |  |
| `signal_write_in_progress` | replaced | the open core's staged write buffer (`g_buffer_backup_data`) does not exist; the lite version checks the in-place write under the critical section (LP-10.1) |
| `port_return_zero` | replaced | LP-11.10 for the seam: `init`/`header` refusals, not `LIN_DRV_*` return values |
| `busy_bus_no_idle_sleep` | unchanged |  |
| `flag_survives_a_later_error` | unchanged |  |
| `commander_signal_write_in_progress` | replaced | same, for a commander (T:signal_write_atomic) |
| `lost_sync_byte_returns_to_idle` | unchanged |  |
| `two_publishers_arbitration` | adapted | the response byte is read through the lite signals, not the open core's frame buffer |
| `fault_for_one_listener_only` | unchanged |  |
| `fault_slots` | unchanged |  |
| `sch_tick_return_value` | unchanged |  |
| `status_word_bits` | adapted | bits 0, 1, 3, 4 only: the last-PID byte and the overrun bit are not kept (lite-core.md section 4) |
| `commander_silent_bus_no_activity` | unchanged | (flags: needs_bus_activity) |
| `commander_header_is_activity` | unchanged | (flags: needs_bus_activity) |
| `commander_foreign_traffic_is_activity` | unchanged | (flags: needs_bus_activity) |
| `commander_wake_pulse_is_activity` | unchanged | (flags: needs_bus_activity) |
| `commander_timeout_is_not_activity` | unchanged | (flags: needs_bus_activity) |
| `init_clears_commander_activity_flag` | unchanged | (flags: needs_bus_activity) |
| `responder_activity_is_not_commander_activity` | unchanged | (flags: needs_bus_activity) |
| `commander_status_trace` | unchanged |  |
| `table_properties` | replaced | reads the open core's `g_lin_*` tables: the lite version checks the initial values, the generated constants (go-to-sleep slot, idle k = n + 1, timeout counts k), the id index and the go-to-sleep entry |
| `status_and_events_from_the_model` | unchanged |  |
| `response_cut_short_by_a_header` | unchanged |  |
| `break_length_parameter` | unchanged |  |
| `injected_events` | unchanged |  |
| `goto_sleep_api` | adapted | `l_ifc_goto_sleep` mapped to the application selecting `GOTO_SLEEP_SCHEDULE` (the lite core has no such call: lite-core.md section 4) |
| `sch_set_edge_cases` | unchanged |  |
| `second_gts_to_sleeping_node` | unchanged |  |
| `flag_implies_data` | unchanged | (flags: args) |
| `commander_sleeps_any_schedule` | unchanged | (flags: needs_sleep_and_idle) |
| `failed_gts_does_not_sleep_commander` | unchanged |  |
| `own_wake_up_restarts_idle` | unchanged | (flags: needs_sleep_and_idle) |
| `idle_restart_on_any_event` | unchanged |  |
| `responder_idle_sleep_window` | unchanged | (flags: args) |
| `sch_start_latency` | unchanged | (flags: args) |
| `null_then_schedule_waits_for_the_slot` | unchanged |  |
| `foreign_id_event_ignored` | adapted | frame-flag snapshot taken through the lite flag accessors instead of `g_lin_frame_flag_handle_tbl` (flags: needs_event_guards) |
| `failed_init_safe` | adapted | same mapping (flags: needs_event_guards) |
| `reserved_ids_ignored` | adapted | same snapshot substitution |
| `response_never_starts_goes_idle` (lite only, in `lite_pair_scenarios.inc`) | new | a subscribed frame whose response never comes (the commander node is muted): the no-start timeout returns the node to idle quietly and the responder sleeps inside the V-19 window of the header's last event |
| `no_start_timeout_never_early` (lite only, parameterised) | new | a one-byte response that starts at the latest legal moment (21 bit times after the header) is received at every tick phase: the no-start abort uses `k_nostart(N)`, not `k_response(N)` (RV-L-22); with `k_response` it fails at 22 % of the phases |
| `commander_frame_last_in_buffer` (`bench_last.c`) | adapted | the open core's one shared frame buffer has no counterpart: the lite buffers are per interface; the rest of the check runs |
| the 4 of `bench_dualcmd.c`, the 7 of `bench_dualresp.c` | unchanged | independence of the two interfaces (LP-9): run on the lite core as they are |

`SC_ARGS` scenarios run in sweeps (`test_lite_bench.py`: tick phases, wake-pulse lengths, idle window); `driver_config_untouched` runs with parameter 0.

## Differential run

Tolerances are those of `lite-core.md` section 8: status mask 0x0018 mandatory (bits 3 and 4), bits 0 and 1 report-only and **counted per side and interface** by the run, the upper byte and bit 2 not kept; the response_error carrier masked together with the carrier frame's checksum byte; flags and data sampled at a tick instant; the idle sleep instant and every timeout-timed event within **2.1 ms (10 bit times + 3U**, the bound of RV-L-08; the exact bounds are asserted by the scenarios `timeout_phase`, `no_start_timeout_never_early` and `responder_idle_sleep_window`). The harness acts 100 us before the ticks, so ACTIVITY is delivered before the tick's `timeout_tick()`. The last run: 1320 traces, 330 000 samples, 79 535 frame slots on the wire, every frame byte and start time identical, no undeclared difference; the report-only bit 0/1 differences and the declared ones are printed by the test (open core ahead on the commander: its bit 0 for an echo mismatch of its own header, gap G-19; lite core ahead: the partial and short responses it always reports, DD-6).
