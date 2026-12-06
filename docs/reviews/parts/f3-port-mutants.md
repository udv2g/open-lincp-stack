<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# F3: can the S12X port's host tests fail? Mutation testing of `ports/s12x-xgate/` against `tests/ports/s12x-xgate/`

> **Status.** Review report from October 2026, written against the repository as it stood then. Every defect in it is tracked in [`../DEFECTS.md`](../DEFECTS.md), where its status is measured by running its reproducer; all rows from this report are FIXED there. Line numbers, counts and 'present' or 'exits 1' statements below describe the reviewed tree, not today's sources.

**Ids in this report -> ids in DEFECTS.md**

| in this report | in `DEFECTS.md` |
|---|---|
| RV-F3-1 | RV-F-12 |
| RV-F3-2 | RV-F-13 |
| RV-F3-3 | RV-F-14 |
| RV-F3-4 | RV-F-15 |
| RV-F3-5 | RV-F-16 |
| RV-F3-6 | RV-F-17 |
| RV-F3-7 | RV-F-18 |
| RV-F3-8 | RV-F-19 |
| RV-F3-9 | RV-F-20 |
| RV-F3-10 | RV-F-21 |
| RV-F3-11 | RV-F-22 |
| RV-F3-12 | RV-F-23 |
| RV-F3-13 | RV-F-07 |
| RV-F3-14 | RV-F-24 |
| RV-F3-15 | RV-F-25 |
| RV-F3-16 | RV-F-26 |
| RV-F3-17 | RV-F-27 |
| RV-F3-18 | RV-F-28 |

RV-F3-13 (mutant C23) is the finding tracked as RV-F-07, the same as RV-F-A5 of the F2 report (`f2-port-host-claims.md`); the other seventeen map to RV-F-12 .. RV-F-28.

Object under review: `ports/s12x-xgate/` and its host tests in `tests/ports/s12x-xgate/`. Method: mutation testing; each mutant is one textual change in a throw-away copy of the port's sources, run against every job the repository's host tests run for the port (nothing in the repository is mutated). Tools: a development host, Python 3.

## 1. Result in one paragraph

**Yes, the port's host tests can fail, but they miss a good third of what a careful reviewer would predict they catch.** 112 mutants (100 hand-chosen, 12 seeded mechanical) of the port's own sources were run against every job the repository's host tests run for the port
(811 jobs in 9 builds, plus 4 baud-divisor builds, plus the static tests): **70 killed (62.5 %), 42 survived**; none failed to compile, none produced identical objects. 67 were killed by a scenario, 3 by the single-writer static check (the shared-block tags), none by the build gate (a warning in the port's files) or by a sanitizer only.
Predictions were written before every run: of the 76 mutants predicted to be killed, 15 survived (20 %); of the 23 predicted to survive as gaps, 22 did; the one predicted equivalence (P10) held. The tests are weaker than their descriptions suggest. **Of the 42 survivors, 29 are test gaps that a review scenario or a static check kills (18 gaps, reproducers `repro_RV-F3-1` .. `18`), 13 stay alive** and are classified as equivalent (P10, E15, E44, E35, C04, C11, H02, H03: reason each in section 5) or as limits of the model or of little value (E31, H01, R007, R001, R005).
With the review scenarios and checks the kill rate is 99 of 112 (88 %).
**The gaps that matter most:** (1) **no host test configuration uses SCI2** (`hardware = 2`): the engine never taking SCI2's commands and the tick never serving instance 2 (E39, C17) are invisible; the repository's own `bench_pair.c` against a configuration with `hardware = 2` runs green on the unmutated port and kills both (RV-F3-8, HIGH). (2) **Three whole classes of error are invisible by construction:** a register bit, offset, address or XGATE channel that is wrong in `linp_hal.h` (the models include the same macros as the engine: H05, H06; RV-F3-14), a publication in the wrong order inside an XGATE thread or inside the CPU's ring producer (the models run a thread to completion; E07, E42, E45, C32; RV-F3-15), and the two S12X-only files (`linp_xgate_threads.c`, `linp_isr_s12x.c`) that no host test compiles (E37, H04, C33; RV-F3-18). A source-level check was written for each. (3) **Weak assertions in existing scenarios:** `stale_decision` accepts any of three counters, so a decision accepted for the wrong frame passes (E13, E33); `sleep_beats_older_events` relies on timing luck (C09); `wake_pulse_uart` has no length between 495 and 520 us, where a wake-up pulse arrives as a byte with a framing error (E43); counters and events that the scenarios could read are read selectively (E20, E22, C15, C21, C22, C24).
**One candidate defect fell out as a survivor:** `LIN_DRV_GetTransmitStatus` returns 0 remaining for an 8-byte response (`n < 8U` excludes n = 8) where the bench's driver model returns n + 1 - sent; the core never calls it (C23, RV-F3-13; the same finding as F2's RV-F-A5, tracked as RV-F-07).

## 2. What was run, exactly

* **The repository's build functions, per mutant, once per build.** `tests/review/port/mutate_port.py` copies `ports/s12x-xgate/` (src and include) to a scratch directory, applies one textual replacement (`mutants.py`: `old`, `new`, `nth`; `check` verifies every anchor occurs exactly the stated number of times: 100 of 100 do), and calls `tests/ports/s12x-xgate/portbuild.py` `build()` itself
  with only its module variable `PORT` pointed at the copy for the duration of the build, the way `tests/review/d2/mutate.py` redirects `core_copy` and `generate_into`. `build()` takes 2 s (core, generated tables, bench and models are recompiled each time: no cache), so **no shortcut was needed**: each mutant is built once per test class of the repository.
* **The test classes mirrored** (`SUITES` in `mutate_port.py`, with the classes' own constants imported from `port_tests.py` and `port_own.py`: `LATENCIES`, `SCENARIO_ENV`, `EXACT_TIME`, `NOT_ON_A_PORT`, `FIRST_HEADER_MODES`, `WAKE_LENGTHS`): `PortOwnScenarios` (port_bench.c on bench_pair.toml), `PortBenchPair`, `PortBenchDualCommander`, `PortBenchDualResponder`, `PortBenchLast`, `PortBenchPairLiveAsserts` (`-DLIN_STUB_LIVE_ASSERT=1`), `PortBenchNoEngineTrace` (`-DLINP_XG_TRACE=0`), `PortBenchIdle4000`, `PortBenchIdle9999`, and `PortBaudDivisor` (4 builds with `LINP_BUS_HZ`).
  Jobs: every scenario of every bench program, **one scenario per process, both first-header settings (`VB_FIRST_HEADER=lost|processed`)**, the two latency settings of the tests (`xg 25 us, cpu 250 us` and `xg 0, cpu 150 us`) with the tests' exclusions, the tests' own sweep grids (`wake_pulse_thresholds` 5 lengths x 2, `flag_implies_data` 12, `sch_start_latency` 3 x 2, `responder_idle_sleep_window` 3, `timeout_phase` 63, and 2 x 30 under latency), the port's own scenarios of `port_bench.c`, `wake_pulse_uart` at the 17 lengths of `port_own.py` x 2, `ownership_checker_trips` (exit status 3 and its message), the strict expected failures (`xfail`: a pass is a kill), and `first_header_switch_value_is_checked` (exit 2). **811 jobs in 9 builds** (own 75, pair 367, dualcmd 11, dualresp 29, last 5, live 212, notrace 106, idle4000 3, idle9999 3) plus the 4 baud builds; scenario processes run in parallel threads (3 per mutant, 6 mutants at a time) and the run of a mutant **stops at its first failing job**.
* **The static tests** of `port_checks.py` run on the copy by instantiating its test cases with the port-directory variables pointed at the copy (`test_the_port_passes` of the single-writer rule, `test_the_engine_stays_in_the_subset`, and the four `PortEngineStrictC` tests: strict C90 with gcc and clang, with and without the trace, `nm` for what the engine object refers to, `size` for read-only data). A mutant that the static tests reject is **KILLED by a static check**, reported separately; a mutant that draws a warning in the port's files under the tests' strict flags would be **KILLED by the build gate**; a compile error is DISCARDED (none occurred).
* **Survivors** got a second pass in sanitized builds (ASan + UBSan, `-fno-sanitize-recover=undefined`) of the four classes the repository runs sanitized (own, pair, dualcmd, dualresp: 482 jobs): **none was killed by a sanitizer.** Survivors then ran against the **review scenarios** of this directory (`mutate_port.py review`: the repository's own bench programs against SCI2 configurations, `kill_port.c` against SCI0+SCI1 and SCI2+SCI1, the repository's `wake_pulse_uart` at lengths its list leaves out, and the three static checks `check_hal_constants.py`, `check_publish_order.py`, `check_glue_wiring.py`; 478 jobs, all green on the unmutated port).
* **Baseline:** `mutate_port.py baseline`: the unmutated port passes all 811 jobs and the static tests and 482 sanitized jobs.
* **Cross-check against the repository's real runner:** `real_suite.py` runs `tests/test_port_s12x_xgate.py` itself (95 tests, 34 skipped by design, as `tests/ports/s12x-xgate/README.md` says) on a copy with one mutant: unmutated **OK**; E05, E13, E21 (survivors of the harness) **OK**; C01 (killed by the harness) **FAILED** in `PortBaudDivisor.test_a_clock_that_misses_by_more_than_half_a_percent_is_refused_for_a_commander_only`. It was not run for the other 107.
* **Random mutants:** 12 of the 678 operator and constant sites of `linp_engine.c`, `linp_cpu.c`, `linp_seam.c`, `linp_proto.h` (comparison operators, `&&`/`||`, `+`/`-`, `|=`/`&=`, constants -1; code only, no comments or preprocessor lines), `random.Random(20261020)`, `--random 12 --seed 20261020`.
* **Predictions** (`hint` in `mutants.py`) were written into the catalogue before the first run of each mutant; they are kept in the table.
* **Commands:** `mutate_port.py check`, `baseline --work W`, `run --jobs 6 --threads 3 --random 12 --seed 20261020 --work W`, `review --jobs 6 --threads 3 ...`, `report`, `kill_port.py`, the 18 reproducers, `real_suite.py`.

## 3. Counts


By family (kill rate = killed / (killed + survived); 0 discarded, 0 with identical objects):

| family | mutants | discarded | identical objects | killed by a scenario | killed by a static check | killed by the build gate | killed only by sanitizers | survived | kill rate |
|---|---|---|---|---|---|---|---|---|---|
| protocol functions (linp_proto.h) and seam (linp_seam.c) | 13 | 0 | 0 | 12 | 0 | 0 | 0 | 1 | 92% |
| byte engine (linp_engine.c) | 45 | 0 | 0 | 25 | 0 | 0 | 0 | 20 | 56% |
| CPU side (linp_cpu.c) | 33 | 0 | 0 | 22 | 0 | 0 | 0 | 11 | 67% |
| headers: configuration, hardware layer, shared blocks | 9 | 0 | 0 | 0 | 3 | 0 | 0 | 6 | 33% |
| seeded mechanical | 12 | 0 | 0 | 8 | 0 | 0 | 0 | 4 | 67% |

Total 112 mutants (100 hand-chosen: 13 P, 45 E, 33 C, 9 H; 12 seeded R): **killed 70** (67 by a scenario, 3 by the single-writer static check, 0 by the build gate, 0 only by a sanitizer), **survived 42**. Of the 42: 29 are killed by a review scenario or a check (section 5.1), 13 stay (5.2).
Predictions: 76 mutants predicted `kill` (61 killed, 15 survived: E05 E13 E16 E20 E22 E33 E35 C09 C15 C21 C22 C24 H02 H03 E44), 23 predicted `gap` (22 survived; C30 was killed, by accident, see 6.4), 1 predicted `equiv` (P10: survived), 12 random had no prediction (8 killed, 4 survived: R001 R005 R007 R008).
With the review scenarios and checks: 99 of 112 killed (88 %); the 13 that remain are listed with a reason in 5.2.

## 4. The mutants

Where: file and line of the mutation in the unmutated source. Prediction: written before the run (`kill:<which test should see it>`, `equiv:<why>`, `gap:<why>`; a `?` means the prediction was uncertain). Result: KILLED by the first failing job in the order own, pair, dualcmd, dualresp, last, live, notrace, idle, baud (with the static tests first; a killed mutant's job is *a* killer, not the only one: no unique-kill matrix was computed); SURVIVED = every job of the repository's tests passes, with the review scenario that kills it where there is one.
Family letters: P protocol and seam, E engine (`linp_engine.c` and the XGATE thread file), C CPU side (`linp_cpu.c` and the CPU service file), H headers (and the CPU service file once), R seeded mechanical.

| id | where | change | prediction | result |
|---|---|---|---|---|
| C01 | linp_cpu.c:512 | baud divisor truncated instead of rounded | kill: PortBaudDivisor (20.1216 MHz gives 65.5) | KILLED by scenario baud |
| C02 | linp_cpu.c:519 | baud tolerance: commander 1.5 %, responder 0.5 % | kill: PortBaudDivisor | KILLED by scenario baud |
| C03 | linp_cpu.c:497 | LIN_DRV_Init does not check that the XGATE runs | kill: xgate_off_init_fails_safe | KILLED by scenario own/xgate_off_init_fails_safe@lost |
| C04 | linp_cpu.c:532 | Init does not snapshot the engine's activity counter | gap?: the engine zeroes the counter at INIT, so a re-init after traffic would report activity | SURVIVED |
| C05 | linp_cpu.c:542 | Init does not route the SCI's channel to the XGATE | kill: everything (the interrupt stays with the CPU vector) | KILLED by scenario own/diag_and_trace@lost |
| C06 | linp_cpu.c:222 | epoch bumped by the commands that do not force the mode | kill: events of the engine carry an epoch the CPU never adopted | KILLED by scenario own/diag_and_trace@processed |
| C07 | linp_cpu.c:229 | the command does not carry the epoch | kill: stale events | KILLED by scenario own/diag_and_trace@lost |
| C08 | linp_cpu.c:230 | command data copy stops at 7 bytes | kill: an 8-byte response | KILLED by scenario pair/header_parity_error@lost |
| C09 | linp_cpu.c:823 | SLEEP does not start a new epoch | kill: sleep_beats_older_events | SURVIVED (review scenario kills it: r_kill/sleep_drops_the_events_in_the_ring@lost) |
| C10 | linp_cpu.c:288 | the frame sequence of the PID event is not kept for the decision | kill: every response (the decision is stale) | KILLED by scenario own/diag_and_trace@processed |
| C11 | linp_cpu.c:296 | no IGNORE command for a frame the core did not answer | gap: the engine holds foreign bytes harmlessly in AW until the next break | SURVIVED |
| C12 | linp_cpu.c:323 | node state not idle after a received response | kill?: node state seen by the core's next call | KILLED by scenario `session` of pair@lost |
| C13 | linp_cpu.c:330 | the wake-up event leaves the node in sleep state | kill: wake_by_break | KILLED by scenario own/wake_pulse_uart(235)@lost |
| C14 | linp_cpu.c:346 | node state set to idle AFTER the callback for TX_COMPLETED and the errors (undoes a sleep request made in the callback) | kill?: goto_sleep_api / sleep after a frame | KILLED by scenario own/race_at_every_testpoint@lost |
| C15 | linp_cpu.c:425 | ticks beyond the replay limit counted wrongly | kill: holdoff_overflow / tick_replay | SURVIVED (review scenario kills it: r_kill/tick_backlog_is_counted@lost) |
| C16 | linp_cpu.c:433 | replay: the first tick number is one too early | kill?: tick_replay / timeout sweeps under latency | KILLED by scenario pair/readback_error_tx@lost[xg 25 us] |
| C17 | linp_cpu.c:438 | the tick serves hardware instances 0 and 1 only | gap: no host test uses instance 2 | SURVIVED (review scenario kills it: r_sci2_pair/readback_error_tx@lost) |
| C18 | linp_cpu.c:645 | bus-activity event inverted (event when nothing happened) | kill: idle and activity scenarios | KILLED by scenario pair/responder_idle_sleep_5s@lost |
| C19 | linp_cpu.c:654 | response timeout expires one tick early | kill: timeout_phase sweeps | KILLED by scenario `session` of pair@processed |
| C20 | linp_cpu.c:625 | a timeout counter is never armed | kill: no_response_characterization / truncated_response | KILLED by scenario pair/readback_error_tx@lost |
| C21 | linp_cpu.c:665 | no ABORT to the engine after a response timeout | kill?: no_response_characterization (the engine stays in RX) | SURVIVED (review scenario kills it: r_kill/no_short_response_after_a_timeout@lost) |
| C22 | linp_cpu.c:666 | node state not idle after a response timeout | kill: truncated_response | SURVIVED (review scenario kills it: r_kill/node_is_idle_after_a_response_timeout@lost) |
| C23 | linp_cpu.c:797 | GetTransmitStatus reports the remaining bytes of an 8-byte response too | gap: no scenario asks while an 8-byte response is sent | SURVIVED (review scenario kills it: r_kill/transmit_status_counts_down_8_bytes@lost) |
| C24 | linp_cpu.c:783 | GetReceiveStatus: one byte too many remaining | kill: truncated_response / the core's short-response test | SURVIVED (review scenario kills it: r_kill/one_byte_partial_response_is_an_error@lost) |
| C25 | linp_cpu.c:570 | LIN_DRV_Deinit returns an error code on success | kill?: driver_calls_return_zero / port_return_zero | KILLED by scenario own/driver_calls_return_zero@lost |
| C26 | linp_cpu.c:810 | LIN_DRV_GetTransmitStatus returns an error code on success | kill?: driver_calls_return_zero | KILLED by scenario own/driver_calls_return_zero@lost |
| C27 | linp_cpu.c:856 | sending a wake-up signal leaves the node's state at sleep | kill?: own_wake_up_restarts_idle / sleep_and_wake | KILLED by scenario own/driver_calls_return_zero@lost |
| C28 | linp_cpu.c:181 | register bases of SCI1 and SCI2 swapped | kill: any use of SCI1 (the benches' second interface) | KILLED by scenario own/driver_calls_return_zero@lost |
| C29 | linp_cpu.c:94 | instance 1 is served by the SCI2 block | kill: dual benches | KILLED by scenario own/driver_calls_return_zero@lost |
| C30 | linp_cpu.c:100 | instance 2 is served by the SCI1 block | gap: no host test uses instance 2 | KILLED by scenario own/driver_calls_return_zero@lost |
| C31 | linp_cpu.c:188 | software trigger channel not routed to the XGATE | kill: everything (no command is ever taken) | KILLED by scenario own/sci_registers_after_init@lost |
| C32 | linp_cpu.c:226 | command ring head published BEFORE the entry is written (moved to the top of the block) | gap: the test points sit after the fill; the model cannot show a half-written command | SURVIVED (review scenario kills it: review static check check_publish_order) |
| C33 | linp_isr_s12x.c:52 | S12X build only (no host test compiles this file): the PIT0 service of the CPU runs the hand-off instead of the tick | gap: by construction, the host build does not compile linp_isr_s12x.c (LINP_TARGET_S12X only) | SURVIVED (review scenario kills it: review static check check_glue_wiring) |
| E01 | linp_engine.c:33 | saturating counters saturate one below 65535 | gap: no scenario drives a counter near 65535 | SURVIVED (review scenario kills it: r_kill/counters_saturate@lost) |
| E02 | linp_engine.c:33 | counters wrap instead of saturating | gap: no scenario drives a counter to 65535 | SURVIVED (review scenario kills it: r_kill/counters_saturate@processed) |
| E03 | linp_engine.c:76 | event ring never reports full (the newest event overwrites) | kill: holdoff_overflow | KILLED by scenario own/holdoff_overflow@lost |
| E04 | linp_engine.c:85 | events are stamped with epoch 0 | kill: everything after the first mode-forcing command (all events stale) | KILLED by scenario own/diag_and_trace@lost |
| E05 | linp_engine.c:89 | event data copy stops at 7 bytes | kill: an 8-byte reception | SURVIVED (review scenario kills it: r_kill/rx_event_carries_all_eight_bytes@processed) |
| E06 | linp_engine.c:95 | ev_post does not request the CPU hand-off (events wait for the next tick) | kill: latency-sensitive scenarios (timeouts, sch_start_latency) | KILLED by scenario own/bit_error_counted@lost |
| E07 | linp_engine.c:81 | event ring head published BEFORE the entry is written | gap: the model runs a thread to completion; the CPU cannot see a half-written entry | SURVIVED (review scenario kills it: review static check check_publish_order) |
| E08 | linp_engine.c:127 | break: SBK never set (no break is sent) | kill: every commander scenario | KILLED by scenario own/diag_and_trace@processed |
| E09 | linp_engine.c:138 | break length: BRK13 off, a 10-bit break instead of 13 | kill: break_length / frame_times | KILLED by scenario own/sci_registers_after_init@lost |
| E10 | linp_engine.c:139 | bit-error detect off (BERRM bits clear) | kill: readback_error_tx / bit_error_counted | KILLED by scenario own/sci_registers_after_init@lost |
| E11 | linp_engine.c:139 | break detect off (BKDFE clear) | kill: everything with a received break | KILLED by scenario own/sci_registers_after_init@lost |
| E12 | linp_engine.c:201 | pid_ok does not reset the frame state | kill: a second received frame | KILLED by scenario own/diag_and_trace@lost |
| E13 | linp_engine.c:201 | frame sequence never advances | kill: stale_decision | SURVIVED (review scenario kills it: r_kill/stale_decision_does_not_transmit@lost) |
| E14 | linp_engine.c:200 | frame id keeps the parity bits | kill: any event that carries the id | KILLED by scenario own/diag_and_trace@processed |
| E15 | linp_engine.c:249 | a break is not activity | gap: a break is always followed by a byte in the same tick | SURVIVED |
| E16 | linp_engine.c:314 | a received byte is not activity | kill: idle_restart_on_any_event (a lone byte) | SURVIVED (review scenario kills it: r_kill/lone_byte_restarts_idle@lost) |
| E17 | linp_engine.c:260 | commander header from sleep: the wake-up event is reported on the wrong header | kill: commander_header_from_sleep | KILLED by scenario own/wake_pulse_uart(100)@lost |
| E18 | linp_engine.c:272 | a break does not wake a sleeping node | kill: wake_by_break | KILLED by scenario own/wake_pulse_uart(521)@lost |
| E19 | linp_engine.c:274 | first header after a wake-up break: the lost/processed switch is inverted | kill: model_first_header_switch, wake_by_break | KILLED by scenario pair/model_first_header_switch@lost |
| E20 | linp_engine.c:282 | a break during a response that has not started counts as a short response | kill: no_response_characterization / truncated_response | SURVIVED (review scenario kills it: r_kill/break_in_rx_without_bytes_is_no_short_response@lost) |
| E21 | linp_engine.c:299 | bit error while the PID is written is ignored | gap: bit errors are injected on the break or on response bytes | SURVIVED (review scenario kills it: r_kill/bit_error_without_echo_in_the_pid@lost) |
| E22 | linp_engine.c:299 | bit error while a response byte is written is ignored | kill: readback_error_tx | SURVIVED (review scenario kills it: r_kill/bit_error_without_echo_in_a_response_byte@lost) |
| E23 | linp_engine.c:322 | receive overrun counted but no event to the core | kill: real_overrun / the bench's overrun fault | KILLED by scenario own/errors_are_counted@lost |
| E24 | linp_engine.c:334 | a framing error in the PID byte is not reported | gap: framing faults are injected on the sync or the response | SURVIVED (review scenario kills it: r_kill/framing_error_in_the_pid@lost) |
| E25 | linp_engine.c:343 | wake-up pulse by byte: low five bits must be zero (needs 5.5 bit times, 286 us) | kill: wake_pulse_uart 260 us | KILLED by scenario own/wake_pulse_uart(250)@lost |
| E26 | linp_engine.c:343 | wake-up pulse by byte: low three bits must be zero (3.5 bit times, 182 us wakes) | kill: wake_pulse_uart 200 us | KILLED by scenario pair/wake_pulse_thresholds(200)@lost |
| E27 | linp_engine.c:345 | wake-up pulse by byte: the node goes idle but no wake-up event | kill: wake_pulse_uart / wake_pulse_thresholds | KILLED by scenario own/wake_pulse_uart(250)@lost |
| E28 | linp_engine.c:369 | PID parity error: counted, node idle, no event to the core | kill: header_parity_error | KILLED by scenario own/errors_are_counted@lost |
| E29 | linp_engine.c:379 | the ninth byte (checksum of an 8-byte response) is not stored | kill: an 8-byte reception | KILLED by scenario own/wrong_clock@processed |
| E30 | linp_engine.c:392 | reception completes one byte early (checksum not yet received) | kill: any reception | KILLED by scenario own/diag_and_trace@lost |
| E31 | linp_engine.c:424 | framing error on a transmitted byte's echo is ignored | gap: the model delivers no framing error on a node's own echo | SURVIVED |
| E32 | linp_engine.c:466 | INIT: divisor high and low swapped | kill: everything (baud) | KILLED by scenario own/sci_registers_after_init@lost |
| E33 | linp_engine.c:498 | decision is accepted for any frame sequence | kill: stale_decision | SURVIVED (review scenario kills it: r_kill/stale_decision_does_not_transmit@lost) |
| E34 | linp_engine.c:533 | response checksum computed as classic | kill: any transmitted response | KILLED by scenario own/diag_and_trace@lost |
| E35 | linp_engine.c:543 | ABORT and IDLE wake a sleeping engine | kill?: sleep_beats_older_events / goto_sleep_api | SURVIVED |
| E36 | linp_engine.c:579 | one command per trigger | kill?: any two commands queued together | KILLED by scenario own/driver_calls_return_zero@lost |
| E37 | linp_xgate_threads.c:39 | S12X build only (no host test compiles this file): the XGATE thread of SCI2 runs the engine on the SCI1 block | gap: by construction, the host build does not compile linp_xgate_threads.c (LINP_TARGET_S12X only); the S12X cross build only compiles and links it | SURVIVED (review scenario kills it: review static check check_glue_wiring) |
| E38 | linp_engine.c:645 | BERRIF never cleared | kill: readback_error_tx | KILLED by scenario own/bit_error_counted@lost |
| E39 | linp_engine.c:672 | commands of SCI2 are never taken | gap: no host test uses SCI2 | SURVIVED (review scenario kills it: r_sci2_pair/header_parity_error@lost) |
| E40 | linp_engine.c:662 | software trigger never cleared | kill: the model re-runs the command thread forever or the hand-off breaks | KILLED by scenario own/driver_calls_return_zero@lost |
| E41 | linp_engine.c:681 | tick count advances by two per PIT interrupt | kill: timeouts (every core timeout is half as long) | KILLED by scenario own/diag_and_trace@lost |
| E42 | linp_engine.c:582 | command slot released BEFORE the command is executed | gap: the model runs a thread to completion; the CPU cannot rewrite the slot meanwhile | SURVIVED (review scenario kills it: review static check check_publish_order) |
| E43 | linp_engine.c:343 | wake-up pulse by byte: a byte with a framing error (a pulse of 9.5 to 10 bit times: the stop bit is sampled dominant) no longer wakes a sleeping node | gap: wake_pulse_uart has no length between 9.5 and 10 bit times (495 to 520 us) | SURVIVED (review scenario kills it: r_wake/wake_pulse_uart(495)@lost) |
| E44 | linp_engine.c:628 | status-before-data order broken: the only data register read of a pass comes BEFORE the status read | kill: the flags are never cleared (the interrupt stays requested and the same byte is served again) | SURVIVED |
| E45 | linp_engine.c:662 | software trigger cleared AFTER the drain (a command queued during the drain loses its trigger) | gap: the model runs a thread to completion; the CPU cannot queue a command during the drain | SURVIVED (review scenario kills it: review static check check_publish_order) |
| H01 | linp_config.h:42 | bit-error detect point 9th instead of 13th time tick | gap: the model does not distinguish the two detect points | SURVIVED |
| H02 | linp_config.h:62 | event ring of 4 entries (3 usable) | kill?: holdoff_overflow / hand-off under latency | SURVIVED |
| H03 | linp_config.h:78 | tick replay limit 15 | kill?: tick_replay / holdoff_overflow | SURVIVED |
| H04 | linp_isr_s12x.c:39 | S12X build only (no host test compiles this file): the CPU's hand-off service of SCI2 clears the XGATE interrupt flag of SCI1 | gap: by construction, the host build does not compile linp_isr_s12x.c (LINP_TARGET_S12X only) | SURVIVED (review scenario kills it: review static check check_glue_wiring) |
| H05 | linp_hal.h:40 | SCISR1.RDRF bit value wrong | gap: engine and model share the macro | SURVIVED (review scenario kills it: review static check check_hal_constants) |
| H06 | linp_hal.h:141 | XGATE channel number of SCI2 wrong | gap: engine, CPU side and model share the macro, and SCI2 is not used | SURVIVED (review scenario kills it: review static check check_hal_constants) |
| H07 | linp_shared.h:150 | shared-block tag: cmd_head claimed by the XGATE | kill: single-writer check | KILLED by static check test_the_port_passes |
| H08 | linp_shared.h:157 | shared-block tag: evt_head claimed by the CPU | kill: single-writer check | KILLED by static check test_the_port_passes |
| H09 | linp_shared.h:159 | shared-block tag: activity claimed as init-only | kill: single-writer check | KILLED by static check test_the_port_passes |
| P01 | linp_proto.h:31 | P0 parity leaves ID4 out | kill: parity_vectors / seam_vectors | KILLED by scenario own/seam_vectors@lost |
| P02 | linp_proto.h:31 | P0 parity takes ID3 instead of ID4 | kill: parity_vectors | KILLED by scenario own/seam_vectors@lost |
| P03 | linp_proto.h:33 | P1 is not inverted | kill: parity_vectors | KILLED by scenario own/seam_vectors@lost |
| P04 | linp_proto.h:32 | P1 parity leaves ID5 out | kill: parity_vectors | KILLED by scenario own/seam_vectors@processed |
| P05 | linp_proto.h:42 | linp_pid_check returns the protected identifier instead of the 6-bit id | kill: seam_vectors / header scenarios (ids with parity bits) | KILLED by scenario own/seam_vectors@lost |
| P06 | linp_proto.h:44 | linp_pid_check reports a parity error as 0xFE instead of 0xFF | kill: header_parity_error (the engine compares with 0xFF) | KILLED by scenario own/seam_vectors@processed |
| P07 | linp_proto.h:53 | checksum: PID 0x7D is enhanced instead of classic | kill: checksum_vectors for 0x7D, if it has one | KILLED by scenario own/seam_vectors@lost |
| P08 | linp_proto.h:53 | checksum: classic for 0x3D (not a PID) and 0x7D: PID 0x3C is enhanced | kill: checksum_vectors for 0x3C | KILLED by scenario own/seam_vectors@lost |
| P09 | linp_proto.h:57 | checksum: the carry is dropped instead of folded back | kill: checksum_vectors with a carry | KILLED by scenario own/seam_vectors@lost |
| P10 | linp_proto.h:59 | checksum: no mask on the final subtraction | equiv: sum is at most 255 after every fold | SURVIVED |
| P11 | linp_proto.h:53 | checksum: enhanced starts from the id (no parity bits) instead of the PID | kill: checksum_vectors / any enhanced frame | KILLED by scenario own/seam_vectors@lost |
| P12 | linp_proto.h:54 | checksum: one byte too many (reads buf[n]) | kill: checksum_vectors / any frame | KILLED by scenario own/seam_vectors@lost |
| P13 | linp_seam.c:17 | LIN_ProcessParity: make and check swapped | kill: seam_vectors | KILLED by scenario own/seam_vectors@processed |
| R001 | linp_engine.c:337 | seed 20261020: '==' -> '!=' in linp_engine.c: err_ev(p, LINP_EV_FRAME_ERROR, ((m == LINP_M_AW) \|\| (m == LINP_M_RX)) ? p->id : 0U, ((m == |  | SURVIVED |
| R002 | linp_engine.c:543 | seed 20261020: '==' -> '!=' in linp_engine.c: else if ((op == LINP_OP_ABORT) \|\| (op == LINP_OP_IDLE)) |  | KILLED by scenario own/sleep_beats_older_events@lost |
| R003 | linp_engine.c:400 | seed 20261020: '!=' -> '==' in linp_engine.c: if ((fe != 0U) \|\| (b != 0x55U)) |  | KILLED by scenario own/diag_and_trace@lost |
| R004 | linp_engine.c:95 | seed 20261020: '1U' -> '0U' in linp_engine.c: p->fresh = 1U; |  | KILLED by scenario own/bit_error_counted@lost |
| R005 | linp_engine.c:488 | seed 20261020: '0x3FU' -> '62U' in linp_engine.c: p->hid = (linp_u8)(c->a & 0x3FU); |  | SURVIVED |
| R006 | linp_cpu.c:284 | seed 20261020: '==' -> '!=' in linp_cpu.c: if (ev == LINP_EV_PID_OK) |  | KILLED by scenario own/diag_and_trace@lost |
| R007 | linp_cpu.c:369 | seed 20261020: '==' -> '!=' in linp_cpu.c: if ((age == 0U) \|\| (age >= 128U)) |  | SURVIVED |
| R008 | linp_cpu.c:652 | seed 20261020: '-' -> '+' in linp_cpu.c: ((replay_active == 0U) \|\| ((int16_t)(uint16_t)(replay_tick - c->arm_tick) > 0))) |  | SURVIVED (review scenario kills it: r_kill/hold_off_over_a_response_does_not_time_it_out@lost) |
| R009 | linp_cpu.c:181 | seed 20261020: '1U' -> '0U' in linp_cpu.c: sh->base = (s == 0U) ? 0x00C8U : ((s == 1U) ? 0x00D0U : 0x00B8U);   /* SCI0, SCI1, SCI2 re |  | KILLED by scenario own/driver_calls_return_zero@lost |
| R010 | linp_cpu.c:230 | seed 20261020: '8U' -> '7U' in linp_cpu.c: for (i = 0U; (i < n) && (d != (const uint8_t *)0) && (i < 8U); i++) |  | KILLED by scenario pair/header_parity_error@lost |
| R011 | linp_proto.h:31 | seed 20261020: '1U' -> '0U' in linp_proto.h: p0 = (linp_u8)((x ^ (x >> 1) ^ (x >> 2) ^ (x >> 4)) & 1U); |  | KILLED by scenario own/seam_vectors@processed |
| R012 | linp_proto.h:32 | seed 20261020: '1U' -> '0U' in linp_proto.h: p1 = (linp_u8)(((x >> 1) ^ (x >> 3) ^ (x >> 4) ^ (x >> 5)) & 1U); |  | KILLED by scenario own/seam_vectors@lost |

## 5. The 42 survivors, classified

### 5.1 Test gaps closed by a review scenario or a check (29 mutants, 18 reproducers)

Each reproducer `tests/review/port/repro_RV-F3-<n>.py` applies its mutant(s) to a throw-away copy, runs every job of the repository's tests (811 jobs + static tests + baud builds), **exits 1 while a mutant survives, 0 once the repository's tests kill it, 2 if the harness cannot run** (a build error or a failure of the UNMUTATED port is exit 2, never a kill: tested with a deliberately broken copy). Severity is a proposal (HIGH ~ MAJOR, MEDIUM ~ MINOR, LOW ~ NIT of `DEFECTS.md`). All 18 exited 1 at the time of review. The killing scenarios pass on the unmutated port in both first-header settings, on SCI0+SCI1 and on SCI2+SCI1 (`kill_port.py`: every one passes unmutated and fails mutated).

| repro | sev | mutants | the gap | the killing scenario or check |
|---|---|---|---|---|
| RV-F3-1 | LOW | E01 E02 | The counters are saturating 16-bit (`linp_shared.h`); no scenario drives one to 65535, so a counter that stops one short or wraps goes unseen. | `kill_port.c` `counters_saturate`: counters of both blocks set to 65534 (ownership check off: the test is the writer), a dozen frames, each must read 65535. |
| RV-F3-2 | MEDIUM | E05 | The 8th data byte of a received 8-byte response is never checked: CmdA and RespA end in padding, so an event copy that stops at 7 bytes passes every scenario. | `rx_event_carries_all_eight_bytes`: a scripted CmdA with eight distinct bytes, the event in the ring read back. |
| RV-F3-3 | MEDIUM | E13 E33 | A decision for an older frame must be dropped by the frame sequence. `stale_decision` accepts `stale >= 1 \|\| evt_stale >= 1 \|\| evdrop >= 1` and then only that the link recovers; with a sequence that never advances, or a decision accepted for any sequence, the late SEND goes onto the bus in the next frame's slot (the stale counter still reads 1: the decision after it is stale instead). | `stale_decision_does_not_transmit`: after the same 12 ms hold-off no frame in the bus log may carry more bytes than data + checksum of its id (the mutants put 6 bytes into CmdB's 4). |
| RV-F3-4 | LOW | E16 | Idle supervision restarts on every byte; a frame always has a break too. | `lone_byte_restarts_idle`: a 200 us pulse (one byte, no break) at 4 s of silence; the responder must still be awake at 6.5 s and asleep later. |
| RV-F3-5 | LOW | E20 | A header that finds a receiver with no byte yet is not a short response; every scenario ends the receive by timeout before the next break. | `break_in_rx_without_bytes_is_no_short_response`: two header-only frames of id 1, 3 ms apart. |
| RV-F3-6 | MEDIUM | E21 E22 | A bit error with no echo byte (BERRIF only) is never injected while the PID or a response byte is written (the bench's faults change a byte or suppress the break). | `bit_error_without_echo_in_the_pid`, `..._in_a_response_byte`: `VB_FAULT_DROP` on the transmitter's own echo. |
| RV-F3-7 | LOW | E24 | A framing error in the PID byte is never injected (`errors_are_counted` uses a response byte). | `framing_error_in_the_pid`. |
| RV-F3-8 | **HIGH** | E39 C17 | **No host test configuration uses SCI2.** The host-test configurations as reviewed (the pair configuration is kept as `tests/ports/s12x-xgate/fixtures/pair_sci01.toml`) use hardware 0 and 1; SCI2 is built by none. The engine not taking SCI2's commands and the tick not serving instance 2 pass all 811 jobs. | The repository's own `bench_pair.c` against `tests/review/port/fixtures/pair_sci2.toml` (LI0 on SCI2): green on the unmutated port (the two scenarios that fail there are `status_and_events_from_the_model`, which the tests exclude, and `two_publishers_arbitration`, which needs its environment setting); kills E39 (`header_parity_error`) and C17 (`readback_error_tx`). `dualcmd_sci2.toml`, `dualresp_sci2.toml` are the same for the other two benches. |
| RV-F3-9 | MEDIUM | C09 | SLEEP must start a new epoch so that events posted before the engine took the command are dropped; `sleep_beats_older_events` relies on a frame being in flight at the request. | `sleep_drops_the_events_in_the_ring`: CPU leg held off, commander parked, events in the ring, then the request. |
| RV-F3-10 | MEDIUM | C21 C22 | What the CPU side does after a response timeout (ABORT to the engine, node state back to idle) is not observed. C22 leaves the node in RECV_DATA, where the core's idle supervision does not count (a responder never sleeps again); C21 leaves the engine receiving (a spurious short-response error at the next break). | `node_is_idle_after_a_response_timeout`, `no_short_response_after_a_timeout`. |
| RV-F3-11 | LOW | C15 | `tick_lost` (ticks beyond the replay limit) is never read after a long hold-off. | `tick_backlog_is_counted`: backlog 23, replayed 15, lost 7. |
| RV-F3-12 | MEDIUM | C24 | A response cut off after exactly one byte is a partial response (the core compares `rxSize` with the bytes remaining); `truncated_response` cuts after eight. | `one_byte_partial_response_is_an_error`. |
| RV-F3-13 | LOW | C23 | **Candidate port defect** (also F2's RV-F-A5; tracked as RV-F-07): `LIN_DRV_GetTransmitStatus` returns 0 remaining during an 8-byte response because the condition is `n < 8U`; the bench's driver model (`vbus.c`) returns n + 1 - sent. The core never calls it. | `transmit_status_counts_down_2_bytes` (passes today), `..._8_bytes` (**strict expected failure** today; C23 makes it pass). |
| RV-F3-14 | MEDIUM | H05 H06 | A wrong SCI register bit, offset, address or XGATE channel number is invisible: the engine and the register-level models include the same macros of `linp_hal.h`. | `check_hal_constants.py`: 41 macros, 6 addresses, 3 SCI bases, 8 PIT registers against a table written from MC9S12XEP100RMV1 Rev. 1.25 (chapter 20 tables, chapter 1 vector table, appendix E); 0 disagreements on the port, each value checked against the manual's text. |
| RV-F3-15 | MEDIUM | E07 E42 E45 C32 | The models run an XGATE thread to completion between two CPU instructions and the CPU side's four test points sit after the entry is filled, so a publication in the wrong order (event ring head before the entry; command slot released before the command ran; software trigger cleared after the drain; command ring head before the entry) cannot be seen. On the part the two run in parallel. | `check_publish_order.py`: five functions (`ev_post`, `take_cmds`, `linp_engine_cmd`, `cmd_post`, `drain`) checked on the source text. Not a host scenario: no host scenario can show it without a test point inside the engine. |
| RV-F3-16 | LOW | R008 | A timeout counter armed during the replay of a tick backlog must not count the ticks older than its arming (`replay_tick - arm_tick > 0`). | `hold_off_over_a_response_does_not_time_it_out`: CPU leg held off from 11 to 15 ms across RespA; with `+` the 8-byte counter runs out during the replay: premature timeout, response lost, error bit set. |
| RV-F3-17 | LOW | E43 | `wake_pulse_uart` covers 100 us to 6 ms but not 495 to 520 us, where a wake-up pulse arrives as a byte 0x00 WITH a framing error (stop bit sampled dominant). | The repository's own `wake_pulse_uart` at 500 us (add the length to `WAKE_LENGTHS` in `port_own.py`). |
| RV-F3-18 | MEDIUM | E37 H04 C33 | `linp_xgate_threads.c` and `linp_isr_s12x.c` are compiled only with `LINP_TARGET_S12X`: no host test builds them and the S12X cross build only compiles and links them. A thread that runs another SCI's block, a service routine that clears another channel's flag, a tick service that runs the hand-off: all pass. | `check_glue_wiring.py`: each SCI's thread calls its own block, each service routine clears its own channel's flag before its service. |

### 5.2 Survivors that stay alive (13)

| id | change | class | reason |
|---|---|---|---|
| P10 | checksum: no mask on the final subtraction | **equivalent** | After the first fold `sum <= 0xFF`: the start value is at most 255 and every step folds `(sum & 0xFF) + (sum >> 8)` of at most 0x1FE into at most 0xFF. `0xFF - sum` equals `0xFF - (sum & 0xFF)`. |
| E15 | a break is not activity | **equivalent** | The same function posts BREAK_OK, and the core restarts its idle count at the end of every callback (`lin.c`: `idle_timeout_cnt = max` after the event switch), so the activity counter adds nothing for a break; `lone_break_restarts_idle` (a 700 us pulse = break detect, no byte) passes on the mutant (it was run: it is in `kill_port.c` and is the evidence). |
| E44 | the only data-register read of a pass comes before the status read | **equivalent in behaviour** | The loop makes the data read at the start of the NEXT pass complete the flag-clearing sequence of the previous pass (status, then data); the model confirms (it clears at that read). Costs one extra XGATE thread per byte (the interrupt line is still high when the thread ends) and a wider overrun window; no test asserts thread counts. (The prediction "kill" was wrong.) |
| E35 | ABORT and IDLE wake a sleeping engine | **equivalent for the open core** | The engine's guard `m != SLEEP` repeats the CPU side's (`LIN_DRV_AbortTransferData`, `LIN_DRV_GotoIdleState` post nothing in SLEEP_MODE); the one unguarded ABORT is the response timeout's, reachable asleep only if the core requests sleep inside the timeout callback, which it does not. Defence in depth. |
| C04 | Init does not snapshot the engine's activity counter | **equivalent** | `act_seen` is refreshed at every tick; the snapshot differs from the last tick's value only when activity happened in between, and the engine zeroes the counter at INIT, so the first tick after a re-init sees a change in both versions (one extra idle restart: harmless; the snapshot is read before the zeroing, so it cannot prevent it). |
| C11 | no IGNORE for a frame the core did not answer | **equivalent for the open core** | In every scenario the core's PID callback makes a decision call (receive, send, or `LIN_DRV_AbortTransferData` for a foreign id, which posts the IGNORE itself), so `decided == 0` is not reached. A safety net for a core that decides nothing: all scenarios with foreign, reserved and id 60/61 frames pass on the mutant. |
| H02 | event ring of 4 entries | **equivalent in behaviour** | Configuration default (powers of two, RAM budget in DESIGN.md 5). The port behaves correctly with 4 (3 usable); only the headroom changes. The default itself is asserted by nothing. |
| H03 | tick replay limit 15 | **equivalent in behaviour** | Same: a configuration constant; every scenario (and `tick_backlog_is_counted`, which reasons in terms of the macro) holds for 15. |
| E31 | framing error on a transmitted byte's echo is ignored | **model limit** | No scenario can deliver a framing error on a node's own echo: the bus model gives transmitters the read-back rule instead, and `sim_force_sci_flags` sets only SCIASR1. A killer needs a hook in `sim.c` (e.g. `sim_force_rx_byte(sci, value, fe)`). |
| H01 | bit-error detect point 9th instead of 13th time tick | **model limit** | The model does not distinguish the two detect points (it flags a mismatch at the end of the byte). |
| R007 | `(age == 0U)` becomes `!=` in the tick's drain | **model limit** | The model's CPU legs run highest channel first: the hand-off legs of the SCI channels (0x6B, 0x6A, 0x45) run before the tick leg (PIT0, 0x3D), so no tick finds an older event unserved; only the command thread's leg (SWT0, 0x39) runs after it. On the part the guard decides the order whenever the CPU enters through the tick first; showing it needs a model option that runs the tick leg first. A hold-off grid (start 10 to 16 ms x length 2 to 14 ms, 169 points, mutant against baseline, status word, counters and events compared) found no difference for R007 and 115 differing points for R008. |
| R001 | the event id of FRAME_ERROR | **low value** | The id of the frame-error event is not used by any status the bench reads: the status word and the frame flags after a framing error in a response were compared, baseline against R001: identical. |
| R005 | `& 0x3F` becomes `& 62` for the header's `hid` | **low value** | `hid` only labels a read-back error event of a header; unobservable as R001. |

## 6. Beyond the mutants: what the survivors say about the tests

1. **Stimuli that always travel together hide the parts** (break and byte; a bit error and a mismatching echo; a late decision and an idle engine): E15/E16, E21/E22, E13/E33. The bench's faults cannot drop a node's own echo; the review scenarios' do (`VB_FAULT_DROP` with the transmitter as the only listener).
2. **Assertions that accept any of several outcomes, or that check only recovery**: `stale_decision` (`stale >= 1 || evt_stale >= 1 || evdrop >= 1`; in the baseline `stale` is exactly 1 in both nodes and the mutants keep it at 1 by another path), and the counters of `holdoff_overflow` / `tick_replay` (`tick_lost` is asserted to be 0 in one and never read in the other).
3. **Timing luck**: `sleep_beats_older_events` passes C09 because no frame is in flight at the request in this timing; with the CPU leg held off and events in the ring the test is deterministic.
4. **One hardware assignment**: SCI0 + SCI1 everywhere. Of the six mutants that touch only SCI2 (E39 commands, C17 tick, H06 channel number, C30 `sh_of(2)`, E37 thread, H04 service routine) five survive; C30 is killed by accident (`setup_once` configures all three blocks, so pointing instance 2 at SCI1's block breaks instance 1).
5. **Blind by construction**, not by neglect (RV-F3-14, 15, 18): shared macros, run-to-completion threads, S12X-only files. These need source-level checks or a model change; the former were written. A second port (LPUART) inherits all three.
6. **Where the repository's tests are strong:** the PID parity, checksum and seam (12 of 13 mutants killed in the first scenario of `port_bench.c`, `seam_vectors`, against an independent reference; the 13th is equivalent), every bit-level setup of the SCI (`sci_registers_after_init`), the baud divisor and its tolerances (`PortBaudDivisor`), the wake-up pulse thresholds (E25, E26, E27), the event epoch machinery (E04, C06, C07, C10), and the single-writer tags (3 of 3 by the static check). **A lot of kills come from a few scenarios** (`seam_vectors` 14, `diag_and_trace` 13, `driver_calls_return_zero` 9, `sci_registers_after_init` 5: the first failing job of 41 of the 70 kills, partly because `own` runs first in the harness).
7. **Side observations (no mutant, from reading the code; not run):** (a) `LIN_DRV_Init` snapshots the engine's activity counter before the engine zeroes it at INIT, so a re-initialisation after traffic should produce one "activity" event at the next tick (one extra idle restart: harmless, see C04); (b) why the data read at the top of a pass is harmless (E44) is the interplay of the 6-pass loop and the flag-clearing sequence; the source comment ("status before data") does not say it.

## 7. What the mutation run cannot show

* **The UART model and the bus model themselves were not mutated** (`sim.c`, `vbus.c`): the 10-bit break-detect threshold, the 9.5-bit stop-bit sample, the 150 us wake-detect threshold and the 13-bit break length are numbers of the models, not of the port; the mutation part of the review (`tests/review/d2/`) mutated `vbus.c`. The port itself contains, and the catalogue covers: the 13-bit break (E08, E09), the break and bit-error detect enables (E10, E11), the divisor and its tolerances (C01, C02, E32), the response-timeout expiry (C16, C19, C20, R008), the checksum and the parity bits (P family), the order and the one-of events after the PID (E04 to E06, E17 to E20, E23, E28 to E30), the read-back error paths (E21, E22, E24, E31, E38, R003), status-before-data (E44), overrun and framing (E23, E24, E31), the wake-up pulse as a byte and as a break (E18, E25 to E27, E43), sleep and wake (E17 to E19, C09, C13, C27), the command and event rings and their counters (E01 to E03, E36, E42, H02), the tick replay (C15, C16, H03, R007, R008), node-state publication (C12 to C14, C21, C22, C27), the `LIN_DRV_*` return values (C25, C26), instance selection (C28 to C30, C17, E39, H06, E37, H04), the shared-block tags (H07 to H09). **Not in the port, so not mutated here:** the header timeout, the inter-byte space, the 10000-tick idle count and the full count after waking (generated configuration and open core: the mutation part, `tests/review/d2/`).
* **Noise (`NF`) counting** is mutated nowhere: no mutant covers it (the 12 random ones did not hit it); the `wake` and `orphan` counters were not mutated individually either.
* **The S12X cross build** was not run: the two S12X-only files are covered by `check_glue_wiring.py`, a source-text check, not by a build.
* **Kill attribution** is the first failing job (own, pair, dualcmd, dualresp, last, live, notrace, idle, baud, static tests first), not a minimal set; the sanitizer pass ran only for survivors (a mutant killed by a scenario and a sanitizer is counted once, as scenario); no unique-kill matrix.
* **The harness's job lists are a re-implementation** of the test methods' loops (the grids are written into `plan_jobs()`). The check that they agree with the repository's runner is the five `real_suite.py` runs (95 tests) above, not a diff of the job lists; a grid that changes in the tests must be changed in `plan_jobs()`. The sanitized classes' latency and sweep jobs and the checkers' own self-tests (`test_the_check_finds_a_violation` and the like) were not mirrored.
* **Equivalence is argued, not proved**, except P10 (arithmetic). The evidence for E15, C11, E44, H02, H03 is that the mutant also passes every review scenario and the repository's tests, plus the reading of the code given in 5.2.
* **No review scenario was written for E31, H01, R007, R001, R005** (model limits and low value, 5.2). E31 needs `sim.c` to deliver a framing error on a node's own echo.

## 8. Files

The harness, the mutant catalogue and the review scenarios and checks are in `tests/review/port/` (`mutate_port.py`: `check`, `baseline`, `run`, `san`, `review`, `report`, `one`; `mutants.py`: 100 hand-chosen mutants with description and prediction; `kill_port.c` and `kill_port.py`: 17 scenarios, 16 pass and one is a strict expected failure, 29 mutant/scenario or mutant/check pairs; the three source-level checks; `fixtures/` with the repository's bench configurations with LI0 on SCI2; `real_suite.py`; the 18 reproducers). The results log is not published; the counts reproduce by rerunning the harness (`mutate_port.py run`).

## 9. Reusing this for a new port

**Port-specific:**
* Each mutant in `mutants.py` is a literal old/new text replacement anchored to a line of the engine's sources (`linp_*.c` under `ports/common/engine/src/` since the shared engine moved there; `ports/s12x-xgate/src/` when this report was written) or of their headers; `check` verifies that every anchor occurs exactly the stated number of times.
* The 100 hand-chosen mutants, their predictions, the job lists mirrored from `port_tests.py` and `port_own.py`, `kill_port.c`, the SCI2 configurations and the equivalence arguments of 5.2 do not carry over.

**What generalises:**
* The mutant families as a checklist: protocol functions and seam (parity, checksum), the byte engine, the CPU side, the headers (configuration, hardware layer, shared-block tags) and seeded mechanical mutants (operator and constant sites, a fixed seed). Each family found survivors here.
* The three source-level checks: `check_hal_constants.py` (hardware-layer constants against a table written from the reference manual), `check_publish_order.py` (order of publication in the XGATE thread and in the CPU's ring producer), `check_glue_wiring.py` (each thread and service routine uses its own channel's block and flag). Only the tables and function names inside them are port-specific.
* The three classes of error that host tests cannot see by construction, which the checks answer and a second port (LPUART) inherits: macros shared by the engine and the models, threads the models run to completion, and files compiled only for the target.
* The throw-away-copy harness: copy the port's sources to a scratch directory, apply one replacement, call the repository's own build function with its port-path variable pointed at the copy, run every job of every test class, stop at the first failing job.
* The unmutated port must pass first; a build error or a failure of the unmutated copy is a harness error (exit 2), never a kill.
