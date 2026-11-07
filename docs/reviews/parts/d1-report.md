<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Audit report: the open core against the profile, patch 0001, coverage (review part d1)

This report audits the open core against the LIN-CP profile, checks patch 0001 (no idle supervision on a commander) and measures the coverage the benches reach. All 12 reproducers exit 1. Statements marked "STD" were first written from memory of LIN 2.x, with the stated confidence; B8 checks them against LIN 2.2A. ISO 17987 was not consulted.
"CORE" means verified by running a scenario; "spec silent" means the profile says nothing.

## B1. Audit of the core against the profile

**Checksum, ids 60..63 (LP-2.4).**
* CORE: the core has no checksum code; both directions are delegated to the driver. The vendor driver source in the snapshot (`lowlevel/lin_driver.c:663-694`) uses classic only for protected ids 0x3C and 0x7D (ids 60 and 61); ids 62 and 63 would be enhanced.
* The bench model (`vbus.c:118`) uses classic for every id >= 60, although its own comment, `docs/BENCH.md` and LP-2.4 say 60 and 61. `checksum_ids_62_63`: for data 4A 55 93 E5 the model returns E6 (classic) for PIDs FE and BF; enhanced would be E7 and 27 (**RV-D1-07**).
* STD: from memory, LIN 2.x names ids 60 and 61 for classic (about 75 % sure, unchecked at this point; see B8); nothing was known about 62/63. Spec silent on 62/63 (LP-4.2 ignores them).

**Go-to-sleep (LP-8.1, 2.5, 4.2, 7.1, 8.2).**
* CORE: a node acts on id 60 iff byte 0 == 0x00, whatever bytes 1..7 hold (`lin_common_proto.c:254`). Byte 0 != 0 goes to the stub transport callback: no effect, no crash. `gts_case 0..10`: 11 of 11 as the profile reads. Sleeps: `00 FF*7`, `00 00*7`, `00` + junk. Does not sleep, error bit set: wrong checksum, enhanced checksum, missing checksum byte, four bytes then silence. Does not sleep, no error bit: NAD 01, header only, bad PID parity, request to NAD 7F.
* The commander (`lin_common_proto.c:362`) sleeps when the id-60 TX completes **and the active schedule is NULL at that moment**, not simply "when the frame completed" (LP-8.2). `gts_then_schedule_switch`: switch schedule during the frame and the responder sleeps while the commander stays awake. Characterisation.
* A go-to-sleep that fails on the wire (`gts_lost_on_commander_tx`) is lost silently: no retry, the commander stays awake in NULL, the responder sleeps 5 s later.
* A second go-to-sleep to a sleeping node: with the first-header model `lost` (the default) the node stays awake 5 s, matching a measurement made in an application; `processed` gives immediate re-sleep.

**Timeouts (LP-11.4, LP-2.7).**
* Formulas (`lin.h:615-636`): ticks = floor(exact) + 1, so the minimum wait `n * unit` is never below the LIN maximum for N = 1..8 at 250/500/1000/2000 us. At 500 us: header 5 ticks (2.5 ms vs 2.479), N=1 3 ticks (1.5 vs 1.458), N=3 6 (3.0 vs 2.917), N=8 14 (7.0 vs 6.563), frame 19 (9.5 vs 9.042). Smallest margin 0.8 % (header).
* Expiry is on tick n+1 (post-decrement): the real wait is in (n, n+1] ticks. Confirmed at phases 0/250/499 us, and by the stock commander sleeping at 65536 ticks = 32.768 s. All counters are u16: no wrap hazard.
* Reload race: `idle_timeout_cnt` and `frame_timeout_cnt` are read-modify-written in the timer ISR and reloaded in the callback with no protection; the effect is a missed reload that the next event repairs (G-4 family, low impact).
* The idle count restarts on **every** callback, including events the core ignores: an injected RX_OVERRUN postpones the sleep by 5 s (`idle_restart_by_any_event`). A header of another node, a PID error and a sync error each restart it; sleep comes 5000.23-5000.25 ms later. LP-8.3 says "no transition"; the core only knows events, so **a port must raise an event for every byte or edge it sees while idle**.
* `header_cut_short`: break then silence returns the responder to IDLE 9.7 ms after break recognition. `lin_lld_tx_header` reloads `frame_timeout_cnt` before the driver call whatever it returns (`lin.c:211-216`). `lin_lld_timeout_service` copies the whole `lin_state_t` per tick (`lin.c:435`, about 40 bytes on a 16-bit target) and switches on the pre-service copy. The SEND_DATA frame timeout (`lin.c:486-496`) never executes in practice.

**Break length (LP-2.3).** Not in the core. The model's break is a constant 13+1 bits with no parameter (**RV-D1-10**).

**Counters and status (LP-7.4, optional).** No counters; one sticky error bit; the processed-frame counter saturates at 255 (`status_saturation`); `bus_activity` (see RV-D1-08). The bit positions match LIN 2.2A 7.2.5.4 as recalled (error 0, transfer 1, overrun 2, go-to-sleep 3, bus activity 4, collision 5, save-config 6, PID 8..15); `status_word_bits` passes. A framing error sets the error bit and no frame flag. A completion with an unknown id does not update the word status.

**Sleep and wake corner cases.**

| Situation | Result |
|---|---|
| wake while awake, mid-frame, twice | no effect, one wake event on the other node (`wake_up_corner_cases`). The model has no pulse on the wire for awake nodes, so a real pulse's effect on a frame is not shown |
| application sleeps a node mid-frame (`lin_lld_set_low_power_mode`, no state check) | model aborts silently; commander sees a short response (error bit set); the next header wakes the node; later frames are correct (`sleep_mid_frame`) |
| own wake pulse and the idle count | not restarted (RV-D1-05) |
| sleep requested inside a TX/RX-complete callback | sticks in the model because it sets the phase before the callback; a driver that sets IDLE after the callback would undo it (not testable on the bench) |
| `l_ifc_init` twice | selects NULL, resets the idle count, does not clear `next_transmit_tick`, flags, `current_id`, or other schedules' start entries |

**Schedule switching (LP-3.3, 3.4, 3.6).** `sch_set_edge_cases`, all as LIN 7.2.4.2 allows: entry beyond the last ignored silently (`lin_common_api.c:76`); entry = last starts at the last slot; 0 and 1 are equal; the running schedule selected again restarts at the next slot start; `l_sch_set(NULL, 1)` is ignored while 0 parks it; `l_sch_set` and `l_sch_tick` on a responder do nothing. `tick_return_values`: two cycles of `Normal` plus NULL match LP-3.6 exactly (`lin_common_api.c:348` unreachable). `slot_shorter_than_frame` (1 ms tick against 2 ms declared): the core ignores the driver's refusal (`lin_common_api.c:321`); the frame never appears and nobody is told; only the generator's slot rule protects this.

**Handles and arrays.** Every index is bounded by a generated count. `g_lin_hardware_ifc` is sized max instance + 1 and filled with 255 (checked for (0,1), (3,5), (5,3), (0,7)). The only out-of-range indexing is via 0xFF (RV-D1-03) and via the NULL pointer after a failed init (RV-D1-04); `lin_process_id:102` forms `frame_tbl_ptr[0xFF]` (UB, never dereferenced). Roles reversed (`d1_rev.c`): the `session` scenario, sleep/wake, idle sleep and the 10-minute park all pass.

**Flag and data paths; data of a frame with an error.** A responder copies data first, then sets the flag: consistent (`flag_vs_data_responder_control`). Commander: **RV-D1-01**. The commander's received data is a two-step copy (`frm_offset` written before the bytes, `lin_common_proto.c:848-852`): a tick between the steps loses the rest of the frame (needs preemption). Data of a frame with an error never reaches a signal (checked: checksum error, truncation, PID error, injected framing error, short-response event).

**Transport and diagnostic layers compiled out (LP-1.1).** `transport/*.c` and `diagnostic/*.c` have no instrumented lines; a non-go-to-sleep id-60 frame reaches only the stub callback.

**`DEV_ASSERT`.** None of the 21 compiled assertions (12 in `lin.c`, 9 in `lin_common_api.c`) has a side effect. The bench defines it as a no-op (`tests/stubs/fsl_common.h:15`). With a live, aborting `DEV_ASSERT` all 75 runs of the existing benches and the audit scenarios pass with 0 hits (RV-D1-12). No assertion guards the indices of RV-D1-03/04.

**Port-contract notes (not repository defects).** `lin_driver.h:129` calls `rxSize` "remaining" while `lin.c:596` needs the requested size: a port that follows the header comment makes partial responses silent. The vendor `LIN_DRV_TimeoutService` leaves `timeoutCounterFlag` set (`lin_driver.c:469-474`); the model clears it; the core reads it at `lin.c:582`.

## B2. Patch 0001

| Check | Result |
|---|---|
| diff against README | `@@ -444,7 +444,10 @@`: `if (!(cnt-- > 0))` becomes `if (((bool)LIN_SLAVE == ...[iii].function) && !(cnt-- > 0))` plus two comment lines. Matches "idle supervision only for slaves"; a commander's counter is no longer decremented |
| how a commander is decided | by the interface's configured role (`g_lin_protocol_user_cfg_array[iii].function`), not by node type or a global; works in both layouts |
| hashes | `upstream/SHA256SUMS`: 27 of 27 OK, 27 files on disk; `git diff --stat -- upstream` empty; `lowlevel/lin.c` is the stock file. **The patch's own digest is recorded nowhere (RV-D1-11)** |
| responder sleeps | 4000, 5000, 10000 ms at timer phases 0/250/499 us: sleeps at cfg+0.02/+0.26/+0.50 ms; never early, never more than one tick late; always later than LP-8.3 at 10000 (RV-D1-06) |
| single transition | another node's header, a PID error, a sync error each restart the count; a wake pulse on an awake bus gives the model no event (model limit) |
| parked commander | 600 s (10 minutes): awake, the next schedule starts, the responder wakes and receives; reversed roles the same; **stock core: asleep at exactly 32.8 s on both layouts** |
| control test both ways | `test_patches.py` 9 tests OK; `BenchStockCoreControl` and `test_commander_no_idle_sleep_passes_with_patch_0001` OK (42 s); the audit's `commander_parked_long` and `rev_commander_parked_long` pass patched and fail stock |
| non-idle behaviour unchanged | `trace_for_patch_diff` (faults, go-to-sleep, wake, 7 s idle sleep): 126 identical lines; the repository's `bench_pair` (20 scenarios), `bench_dualcmd` (4), `bench_dualresp` (5): identical on both builds except `commander_no_idle_sleep` by design |
| mixed patched/unpatched build | impossible (one `lin.c`); `core.patches` is an unchecked claim (RV-D1-09); a build with no commander compiles and works |

## B3. Coverage

Method: `tests/review/d1/coverage.py`, `gcc-15 --coverage -O0`, `gcov-15 -b -c --json-format`, in a scratch directory. Every scenario, the 63-set timer sweep, the wake-pulse sweep and all parameter sets of the audit scenarios, each program run twice (first-header `lost` and `processed`). `lin.c` lines are in the vendored file's numbering (the build copy carries the patch, +3 lines). Runs: bench_pair 178, bench_dualcmd 8, bench_dualresp 10, d1_pair 90, d1_rev 8.

Line % / branch % per file:

| file | bench_pair | dualcmd | dualresp | union of the 3 benches | benches + audit scenarios |
|---|---|---|---|---|---|
| `lowlevel/lin.c` (191 lines, 59 branches) | 81.7 / 57.6 | 64.9 / 44.1 | 58.3 / 47.3 | 81.7 / 57.6 | 88.5 / 66.1 |
| `coreapi/lin_common_api.c` (184, 85) | 81.0 / 67.1 | 80.4 / 60.0 | 80.4 / 71.4 | 81.0 / 67.1 | 88.6 / 74.1 |
| `coreapi/lin_common_proto.c` (285, 161) | 69.8 / 62.7 | 62.5 / 49.6 | 65.9 / 47.1 | 69.8 / 63.4 | 70.5 / 67.1 |
| `coreapi/lin_lin21_proto.c` (67, 22) | 50.7 / 45.5 | 47.1 / 33.3 | 56.2 / 37.5 | 50.7 / 45.5 | 50.7 / 45.5 |
| `coreapi/lin_j2602_proto.c` (14, 2) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| `include/lin.h` (5 inline lines) | 100 | 100 | 100 | 100 | 100 |
| core total | 73.5 / 62.5 | 65.5 / 51.5 | 64.9 / 49.8 | **72.8 / 61.7** | **76.7 / 66.9** |
| `gen/lin_cfg.c` (65, 20) | 81.5 / 80.0 | 61.5 / 70.0 | 86.2 / 75.0 | per program | pair 81.5 / 80.0 |

`transport/*` and `diagnostic/*`: 0 instrumented lines. Uncovered generated lines are the plain-name multi-frame writers `lin_cfg_wr_*` of signals the benches never write. The benches use 28 of 100 generated names (pair), 17 of 102 (dual commander), 19 of 98 (dual responder).

Uncovered lines that do not matter (the generator cannot select the feature): event-triggered and sporadic frames (`lin_common_proto.c:121-150, 245-250, 473-476, 621-657, 692-701`, `lin_lin21_proto.c:169-213`); collision resolution (`lin_common_api.c:281-291`, `lin_lin21_proto.c:23-47, 107-109`, `lin_common_proto.c:583-591`); J2602 (whole file, `lin_common_api.c:364-369`, `lin_common_proto.c:305-307`); diagnostic interleave (`lin_common_api.c:260-268`, `lin_common_proto.c:158-169, 374-378`, `lin.c:585-589`); autobaud (`lin.c:103-109, 459-468, 577-580`); response-error signal, G-1 (`lin_common_proto.c:353-354, 776-815`, `lin_lin21_proto.c:146-154`); `lin_lld_deinit` (`lin.c:154-167`, nothing calls it); `lin_common_api.c:348` (unreachable); signal-flag loops (`lin_common_api.c:145-150`, `lin_common_proto.c:280-283`, need `signal_flags = "subscribed"`: `core_harness.c` covers them, the bench does not).

Still uncovered and relevant to LIN-CP:

| Lines | What | Scenario that would cover it |
|---|---|---|
| `lin.c:134, 246, 378, 415` (untaken else) | driver returns failure from `Init`, `SendWakeupSignal`, `SendFrameData`, `ReceiveFrameData` | a model hook `vb_fail_next(call)`; an `Init` failure is unsafe (RV-D1-04) |
| `lin.c:488-495` | SEND_DATA frame-timeout abort | dead while the driver counter is shorter |
| `lin.c:582` untaken | `LIN_NO_EVENT` with the flag false | one more `inject()` with the flag false (cheap, not written) |
| `lin_common_proto.c:234` untaken | RX completion for an unknown id | covered by the audit's injected completion; the model never emits one |
| generated `lin_cfg_wr_*` | writers never called | a loop over `lin_app_names.h` |

Scenarios written for this audit that moved coverage: `injected_events` (framing error and short response, `lin.c:554-561`), `goto_sleep_api` (`l_ifc_goto_sleep`), `irq_api_calls`, `commander_signal_write_in_progress` (`lin_common_api.c:211`), `gts_then_schedule_switch` (`lin_common_proto.c:362`), `status_saturation`, `header_cut_short`, `sch_set_edge_cases`.

## B4. Defect table

| ID | Sev | Comp | Title | Expected | Actual | Reproducer |
|---|---|---|---|---|---|---|
| RV-D1-01 | **MAJOR** | core | commander frame flag set before the data is visible | a set flag implies the signal holds the value (LP-6.1, 5.3; LIN 2.2A 7.2.3 with 2.2.4: a flag is set when the frame/signal is considered received, which for a master is at the next time base tick) | the flag is set at RX completion (`lin_common_proto.c:273`), the data reaches the signal at the next `l_sch_tick` (`lin_common_api.c:116-135`): 1.3 ms ahead on the pair; on the bench at 1.083 ms **58 of 291 consumed frames (19.9 %) were read with the previous frame's data** by an application that tests a flag before it ticks, in one timer interrupt (the flag test runs before `l_sch_tick`); with the two calls swapped 0 of 291 | `repro_RV-D1-01.py` |
| RV-D1-02 | MINOR | core | slot countdown kept across NULL, go-to-sleep and re-init | first header within one tick of `l_sch_set` (LP-3.3; spec silent on latency) | 7.0 / 8.0 ms late (n-1 ticks) | `repro_RV-D1-02.py` |
| RV-D1-03 | MINOR | core | index 0xFF ("frame not found") unchecked in `lin_update_tx` and `lin_handle_error` (`lin_common_proto.c:371-381, 440, 470, 507`) | no access outside the tables | a TX completion for a foreign id writes element 255 of the 13-element frame-flag table | `repro_RV-D1-03.py` |
| RV-D1-04 | MINOR | core | a failed `l_ifc_init` leaves `schedule_start_entry_ptr` NULL (`lin_common_api.c:430-451`); `l_sch_set` stores through it (`:95`) | no wild store | SIGSEGV on the host; a write at 0 + handle (the register block) on S12X | `repro_RV-D1-04.py` |
| RV-D1-05 | MINOR | core / port contract | `l_ifc_wake_up` does not restart the responder idle count | a woken node keeps its full 5 s | asleep again 0.1 s after waking itself (the model raises no event for the sender's own pulse) | `repro_RV-D1-05.py` |
| RV-D1-06 | MINOR | spec | `idle_timeout_ms = 10000` is allowed but the core cannot meet "at most 10 s" | LP-8.3 literally | asleep 10000.26 ms after the last event (n+1 expiry plus restart at the callback) | `repro_RV-D1-06.py` |
| RV-D1-07 | NIT | bench | the model uses classic checksum for ids 62 and 63; LP-2.4, BENCH.md and its own comment say 60 and 61 | all agree | E6 where enhanced would be E7 / 27 | `repro_RV-D1-07.py` |
| RV-D1-08 | NIT | core | commander status word shows bus activity every tick | only when there was activity | set after 500 ms of silence in NULL | `repro_RV-D1-08.py` |
| RV-D1-09 | MINOR | patch / generator | `core.patches` is unchecked: stock core + key = no warning, the commander sleeps at 32.8 s | the build notices | no warning | `repro_RV-D1-09.py` |
| RV-D1-10 | MINOR | bench | the model never emits framing error, short response, overrun, sync-OK; fixed 13-bit break | faults producing them; a break-length parameter | no emit site; `lin.c:554-561` untested before this review | `repro_RV-D1-10.py` (static) |
| RV-D1-11 | NIT | patch | the patch header cites `test_patches.py` for the control test (it is `test_bench.py`); no patch digest recorded | patches pinned like the snapshot | both wrong | `repro_RV-D1-11.py` |
| RV-D1-12 | NIT | bench | `DEV_ASSERT` is `((void)0)` in the stubs | live assertions | none checked (75 runs with live asserts: 0 hits) | `repro_RV-D1-12.py` (static) |

## B5. Ten ways the open core is most likely to misbehave on a real S12X board

| # | What goes wrong | Symptom | Caught on the bench |
|---|---|---|---|
| 1 | Port returns non-zero for success (LP-11.1) or init fails; the application ignores `l_ifc_init`; `l_sch_set` stores through NULL (RV-D1-04) | no LIN traffic and unrelated register or port values change; on a debugger a store near address 0 | return codes: `port_return_zero`; the wild write: audit scenario `ifc_init_failure` |
| 2 | Commander flag/data skew (RV-D1-01) in an application that tests a flag before it ticks, in one timer interrupt | the wire is perfect but the application acts on the previous status or page about one frame in five: page sequence errors, "page loss" | audit scenario `firmware_order_lincp_then_tick` only |
| 3 | UART break handling: the S12 SCI detects at its own threshold and generates 13 bits through a control bit; wrong setting or break-detect flag handling | scope: break too short or no delimiter; responders miss headers or the first header after wake; framing errors on the master | none (the model's break is fixed, RV-D1-10) |
| 4 | Driver contract details the model fixes by assumption: (a) sleep requested inside the RX/TX-complete callback undone because the driver sets IDLE after the callback; (b) `rxSize` decremented as the header comment says; (c) `timeoutCounterFlag` left set | (a) responder never sleeps after go-to-sleep, or the SE never sleeps the link; (b) short responses never set the error bit; (c) spurious short-response errors | none: a `vbus.c` variant with each the other way round is the test |
| 5 | Framing errors, and an id the node does not own reported with an error or completion (RV-D1-03) | sporadic wrong error status, unexplained flag changes, a write 242 bytes past a table, a hard-to-reproduce reset | audit scenarios `unknown_id_events`, `injected_events` only |
| 6 | Timer period: `lin_lld_timeout_service` must run every `TIME_OUT_UNIT_US` (500 us) per interface; an application's other ticks may be 1.083 ms | a LIN timer at 1.08 ms with a 500 us configuration: responder idle sleep at 10.8 s (above LP-8.3's 10 s), timeouts 2.2 times too long; faster: truncated frames | `timeout_phase` sweeps phase, not period; no period-mismatch scenario |
| 7 | Schedule tick differs from the declared time base (1.0833 ms against 1 ms) | T_act too small for the frame: slots silently lost, a frame never appears, no error; larger: slower schedule; J3068 period rules broken | audit scenario `slot_shorter_than_frame` (characterisation); generator rules on paper |
| 8 | Wake and sleep on the real transceiver: first header after wake lost or processed; own wake pulse not seen as an event (RV-D1-05); wake from the SCI break/0x80 byte while RX is off in sleep; forced sleep mid-frame leaves TXD dominant | wake-up loops (the SE restarts `Ver` repeatedly); the EV asleep again 0.1 s after waking itself; a second go-to-sleep keeps the EV awake 5 s (measured in an application); bus held dominant by a node that slept mid-byte | `wake_by_break`, `commander_header_from_sleep`, `wake_pulse_thresholds`; audit scenarios `second_gts_to_sleeping_node`, `sleep_mid_frame`, `wake_up_restarts_idle_count`; byte-level dominant hold: none |
| 9 | Preemption (XGATE or nested ISR against the timer ISR and the main loop): `l_sch_set` against `l_sch_tick` (G-4b); flag set against cleared (G-8); the commander's two-step data copy; counter read-modify-write; the 40-byte `lin_state_t` copy per tick on the ISR stack | rare, load-dependent stale or torn signal, lost flag, schedule restart, ISR stack overflow; never on a bench without preemption | none (needs hardware or threads) |
| 10 | Idle supervision on the commander: unpatched core (G-9) or a wrong `core.patches` claim (RV-D1-09); an SE parked for hours | the SE goes to bus sleep 32.8 s after parking in NULL; the first header of the next schedule is eaten as a wake-up break | `commander_no_idle_sleep` (patched only); audit scenario `commander_parked_long` (10 minutes, both layouts); the handshake gap is RV-D1-09 |

Also: the EV cannot tell a short response from none (LP-7.3). The core has no error counters, so a board needs its own: framing, overrun, checksum, break-detected, wake-detected. The vendor `lin_driver.c` in the snapshot is the best available description of `LIN_NO_EVENT`, `timeoutCounterFlag` and `rxSize`.

## B6. What this audit could not do

* The audit was done without the standard texts: every STD statement is from memory and marked (B8 checks them against LIN 2.2A); no defect depends on one except RV-D1-07.
* No real UART driver and no board: items 3, 4, 8 and 9 of B5 are predictions from reading the driver contract, not measurements.
* The 600 s park ran once per build and layout. The system `gcc` is Apple clang; coverage used Homebrew `gcc-15` and `gcov-15`.

## B7. Files

`tests/review/d1/` (`README.md`, `d1lib.py`, `d1_pair.c`, `d1_rev.c`, `d1_fw.c`, `fixtures/bus_1083.ldf`, `run_d1.py`, `coverage.py`), `tests/review/repro_RV-D1-01.py` .. `-12.py`.
Re-run: `python3 -I tests/review/d1/run_d1.py` (about 2 minutes; 59 of 59 runs behave as flagged on the audited tree and on the earlier bench version); `python3 -I tests/review/d1/coverage.py --cc gcc-15 --gcov gcov-15 --d1 --annotate --scratch DIR --out cov.md` (about 6 minutes); `LINTOOLS_PAIR_SNAPSHOT=<copy>` builds against a copy of the repository instead of the working tree. Nothing is written into the repository.

## B8. Addendum: checks against LIN 2.2A

The statements marked STD were checked against the text of LIN 2.2A: **checksum:** 2.3.1.5 (ids 60 and 61 always use the classic checksum; recalled at about 75 % confidence above: confirmed); ids 62 and 63 are reserved and not to be used in a LIN 2.x cluster (2.3.3.5), so the bench model's classic checksum for them (RV-D1-07) is a detail of an unused id: **severity lowered to NIT**.
**Status word:** 7.2.5.8 table 7.1 and text agree with the bit positions used above; the status of a master is updated in `l_sch_tick`; "bus activity" is set if the node detected bus activity (RV-D1-08 stands as a NIT). **Go-to-sleep:** 2.6.3 (first data byte 0, slaves interpret that byte only) agrees with the core (`lin_common_proto.c:254`). **Bus inactivity** (2.6.3): earliest 4 s, latest 10 s, no transitions: RV-D1-06 stands (the core sleeps 10.0003 s after the last event). **Flags:** 7.2.3 and 2.2.4 give RV-D1-01 its primary reference (above). **l_sch_tick / l_sch_set:** 7.2.4.1 and 7.2.4.2 agree with the reading of `sch_set_edge_cases` and `tick_return_values`. No other finding of this audit changes.

**Addendum (RV-D1-08).** The reproducer and the scenario first cited LIN 2.2A 7.2.5.4 from memory; the text is in 7.2.5.8 (`l_ifc_read_status`, p. 141): 'Bus activity will be set if the node has detected bus activity on the bus', activity as defined in 2.6.3 (a transition between recessive and dominant), and the status word is read-reset. The expectation (a silent bus is not activity) is unchanged and now rests on the standard's wording.
