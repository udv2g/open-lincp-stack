<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# `tests/lite`: the lite core's tests and the classification of the bench scenarios

The lite core (`lite/`) is tested by (1) `core_unit.c`, a unit test against a mock port (strict C90, ASan and UBSan); (2) the open core's bench programs run against a second driver model, `lite_uart.c`, that speaks the seam of `spec/lite-core.md` section 5 on the same virtual bus (`tests/bench/vbus.c`); (3) a differential run, `diff_run.c` with `tests/test_lite_diff.py`, of the open core (patches 0001 to 0008) against the lite core under one random application and one random bus; (4) the generator's tests (`tests/test_lite_gen.py`). `adapt.py` builds the lite version of `bench_pair.c` and `bench_last.c` from the open source at build time (the bench stays one source of truth); the dual programs run as they are.

## Classification of the 73 scenario functions (`lite-core.md` section 8, RV-L-19)

`bench_pair.c` 61, `bench_dualcmd.c` 4, `bench_dualresp.c` 7, `bench_last.c` 1. **Run unchanged:** 44 of the 61 of `bench_pair.c` and all 11 dual ones; unchanged means the text, and two of them (`timeout_phase`, `commander_timeout_is_not_activity`) check less on the lite core than on the open core (see the table). **Adapted** (a text substitution of `adapt.py`, the check itself kept): 11 of `bench_pair.c` and the one of `bench_last.c`. **Replaced** by a lite equivalent (`lite_pair_scenarios.inc`): 6. **Excluded: none.** Two scenarios are new and have no open-core counterpart: `response_never_starts_goes_idle` (`T:response_never_starts_goes_idle`) and `no_start_timeout_never_early` (`T:no_start_timeout_never_early`; parameterised: tick phase and response space). The scenarios that are strict expected failures on the open core (response_error G-1, commander idle sleep G-9) are passing requirements on the lite core; the test fails if any scenario is still marked expected-failure.

RV-L-19 counted 17 functions of `bench_pair.c` that mention `g_lin_*`, `l_ifc_goto_sleep`, injected driver events or the driver's timeout events; this table is the list (6 replaced and 11 adapted in `bench_pair.c`). The scenarios that inject events (`injected_events`, `status_and_events_from_the_model`) and the ones that characterise the driver's timeout events (`no_response_characterization`, `lost_sync_byte_returns_to_idle`) run **unchanged** here because the event numbers of the seam are the engines' and the model's `vb_inject_event` calls `event()` directly, and the replaced `truncated_response` is the one that really reached into the open core's timeout counter. None is excluded, but that does not mean the classification leaves no gap: the lite core's review found that `truncated_response` holds only in part (it measures from the PID with a 4-bit response space and bounds the error by the 10 ms slot only), that `timeout_phase` and `commander_timeout_is_not_activity` do not test on the lite core what they test on the open core, and, by mutating the core, 30 gaps of the bench in all. Its kill scenarios are now part of the bench (below).

| Scenario | Class | Why |
|---|---|---|
| `session` | adapted | `response_error` is the core's (LP-7.2): the application does not write it, it is 0 on the wire unless an error set it |
| `header_parity_error` | unchanged |  |
| `checksum_error_rx` | unchanged |  |
| `readback_error_tx` | adapted | the next RespA carries `response_error` (the open core never sets it), the one after it does not |
| `truncated_response` | replaced | reaches into the open core's driver events and timeout counter: the lite version cuts the response on the bus and checks the core's `rx_count` timeout (LP-11.4 c) and `response_error`. It holds only in part: the start and the upper bound of the timeout are checked by `partial_timeout_from_response_start` and `partial_timeout_upper_bound` (RV-LC-14, RV-LC-13) |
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
| `timeout_phase` | unchanged (text only) | on the lite core `count_of(LIN_NO_EVENT)` is always 0 (the seam has no timeout event; `ACTIVITY` is counted apart), so its "no driver timeout event" check is vacuous; the received values and the status at every phase and space pair still hold (flags: args) |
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
| `commander_timeout_is_not_activity` | unchanged (text only) | the open core's timeout event it injects is `ACTIVITY` on the seam: it shows that `ACTIVITY` is not bus activity, but never reaches the lite core's own no-start timeout, which `nostart_timeout_not_activity` checks (RV-LC-09) (flags: needs_bus_activity) |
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

## Scenarios adopted from the lite core's review

The lite core's review mutated the core and found 30 gaps of this bench (rows RV-LC-01 to RV-LC-23 and RV-LC-26 to RV-LC-32, whose reproducers are the `tests/review/repro_RV-LC-NN.py` files; see `tests/review/README.md`), each with a kill scenario that passes on the core and fails on the mutants it names. They are adopted unchanged in what they check (only the `kill_` prefix of their names is dropped): 29 at the end of `lite_pair_scenarios.inc`, in the lite version of `bench_pair.c`, and one in `lite_carriers_scenarios.inc`, built on `fixtures/bus2carriers.ldf` (a responder with two response_error carriers). The review's own copies stay in `tests/review/lite/`.

| Scenario | Row | What it checks |
|---|---|---|
| `null_keeps_slot_in_progress` | RV-LC-01 | selecting NULL mid-slot does not end the slot in progress: its frame completes without error (LP-3.3, G-11) |
| `init_keeps_countdown` | RV-LC-02 | `l_ifc_init` leaves the slot countdown alone (LP-3.3) |
| `refused_header_retried` | RV-LC-03 | a header refused while a cut response is still awaited is asked for once more: the next slot is on time at every tick phase |
| `signal_read_atomic` | RV-LC-04 | a multi-byte signal read takes the critical section (LP-5.2) |
| `flag_take_atomic` | RV-LC-05 | the atomic take takes the critical section (LP-6.2) |
| `tst_clr_pair_loses_nothing` | RV-LC-06 | the tst/clr pair loses no frame that completes between them (`lite/DESIGN.md` section 5) |
| `take_clears` | RV-LC-07 | `l_flg_take` returns the flag and clears it (LP-6.2) |
| `init_keeps_flags` | RV-LC-08 | a frame flag is cleared only by the application: `l_ifc_init` keeps it (LP-6.1) |
| `nostart_timeout_not_activity` | RV-LC-09 | the core's own no-start timeout is not bus activity (LP-7.4 e) |
| `refused_header_not_activity` | RV-LC-10 | a header the port refuses is not bus activity (LP-7.4 a) |
| `own_wake_up_awake_restarts_idle` | RV-LC-11 | the node's own wake-up pulse while awake restarts the idle count (LP-8.3, LP-11.9) |
| `refused_wake_pulse_stays_asleep` | RV-LC-12 | a wake-up pulse the port refuses leaves the node asleep (seam rule 2) |
| `partial_timeout_upper_bound` | RV-LC-13 | the error of a partial response comes no later than T_Response_Maximum + 10 bit times + 3U after the response started, at every tick phase |
| `partial_timeout_from_response_start` | RV-LC-14 | the partial-response timeout counts from the response's start, shown with a legal late response (LP-11.4 c) |
| `header_timeout_upper_bound` | RV-LC-15 | a header that lost its sync byte leaves the header state within T_Header_Maximum + 10 bit times + 3U |
| `idle_sleep_reaches_the_port` | RV-LC-16 | a responder's idle sleep puts its own port to sleep, so a pulse on its bus wakes it (LP-9, LP-8.3) |
| `commander_ignores_foreign_gts_header` | RV-LC-17 | a commander answers no other node's id-60 header |
| `completion_of_another_id_while_receiving` | RV-LC-18 | a completion naming another id while the node receives is ignored (LP-11.3) |
| `tx_completion_of_another_id_while_sending` | RV-LC-19 | the same while the node sends (LP-11.3) |
| `overrun_is_an_error_at_once` | RV-LC-20 | a receive overrun is an error at once (DD-5) |
| `own_header_echo_sets_no_error` | RV-LC-21 | an echo mismatch of the commander's own header aborts the slot and sets no status bit (DD-11) |
| `responder_activity_bit_header_only` | RV-LC-22 | a responder's bit 4 comes from header events only, not from `ACTIVITY` |
| `model_header_timing` | RV-LC-23 | the seam model's header timing: PID_OK 34 bit times after the break began |
| `sch_tick_return_value_full_cycle` | RV-LC-26 | `l_sch_tick`'s return value at every tick through two cycles, the wrap and the go-to-sleep schedule (LP-3.6) |
| `gts_with_any_entry` | RV-LC-27 | the go-to-sleep schedule selected with entry 2 sends the command once and the cluster sleeps (DD-4) |
| `init_keeps_status` | RV-LC-28 | `l_ifc_init` does not clear the sticky status word |
| `invalid_schedule_handle_ignored` | RV-LC-29 | `l_sch_set` with a handle beyond the last schedule is ignored |
| `no_activity_after_gts_sleep` | RV-LC-30 | no bus-activity bit from the end of the go-to-sleep slot (LP-7.4 a) |
| `dropped_partial_is_error` | RV-LC-31 | a partial response dropped at the next entry point is still an error in response, at every tick phase (LP-7.1) |
| `every_carrier_carries_it` | RV-LC-32 | every response_error carrier carries it, and a successful carrier clears it (LP-7.2); on `fixtures/bus2carriers.ldf`, class `LiteBenchPairTwoCarriers` |

## Differential run

Tolerances are those of `lite-core.md` section 8: status mask 0x0018 mandatory (bits 3 and 4), bits 0 and 1 report-only and **counted per side and interface** by the run, the upper byte and bit 2 not kept; the response_error carrier masked together with the carrier frame's checksum byte; flags and data sampled at a tick instant; the idle sleep instant and every timeout-timed event within **2.1 ms (10 bit times + 3U**, the bound of RV-L-08; the exact bounds are asserted by the scenarios `timeout_phase`, `no_start_timeout_never_early` and `responder_idle_sleep_window`). The harness acts 100 us before the ticks, so ACTIVITY is delivered before the tick's `timeout_tick()`. The last run: 1320 traces, 330 000 samples, 79 535 frame slots on the wire, every frame byte and start time identical, no undeclared difference; the report-only bit 0/1 differences and the declared ones are printed by the test (open core ahead on the commander: its bit 0 for an echo mismatch of its own header, gap G-19; lite core ahead: the partial and short responses it always reports, DD-6).
