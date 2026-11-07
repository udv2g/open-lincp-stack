<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Mutation and stress report: can the bench fail? (mutation testing) and stress / invariants (soak, CI under sanitizers) (review part d2)

This report covers mutation testing of the test bench (can the bench fail?) and a stress / invariant soak with a CI run under sanitizers. Harnesses, how to re-run and timings: `tests/review/d2/README.md`. Reproducers: `tests/review/repro_RV-D2-01..14.py`
(exit 1 while the defect is present, 0 when fixed; each under about 30 s).

## 0. Versions the results refer to

* **Freeze:** the sources (`src tests upstream patches tools spec`) were copied at one point in time. **All 211 mutants and the kill-rate tables use this frozen copy** (bench = `vbus.c`/`vbus.h`/`bench_pair.c`/`bench_dualresp.c`/`test_bench.py`: every scenario under both first-header modes, `wake_pulse_thresholds` sweep, `timeout_phase` sweep, stock-core control).
* **Later tree:** the 41 hand-chosen survivors were re-run on it: only C39 changed (now killed: two CHECKs were added to `bench_pair.c` after the freeze). Soak, sanitizer soak and independence runs use this later tree (its `vbus.c` is byte-identical to the freeze's).

## 1. Mutation testing

Machinery: `tests/review/d2/mutate.py` (stdlib, seeded, resumable log, 6 parallel processes, per-scenario timeout 90 s). A mutant is built by `tests/test_bench.py build()` itself (only `core_copy`, `generate_into`, `BENCH` redirected), so it is judged by the suite's own scenarios. KILLED = some scenario that passes on the unmutated build fails (or hangs, crashes) or a strict expected-fail starts passing; SURVIVED = whole result unchanged; DISCARDED = does not compile or draws a warning in the project's own files (the suite's build gate); EQUIV_OBJ = all object files byte-identical. Survivors get a second pass under ASan+UBSan (the suite's sanitized classes). `transport/*.c` and `diagnostic/*.c` compile to **empty objects** in the profile configuration (transport layer off): no mutants there.

| Family | generated | discarded | identical objects | killed | (only by sanitizers) | survived | kill rate raw | survivors judged equivalent by hand | kill rate without them | mutant CPU s |
|---|---|---|---|---|---|---|---|---|---|---|
| a core, hand-chosen (lin.c, lin_common_proto.c, lin_common_api.c, lin_lin21_proto.c, patch 0001 hunk) | 66 | 0 | 0 | 44 | 0 | 22 | 67 % | 9 | 77 % (44/57) | 5634 |
| b generated tables (`lin_cfg.c`/`.h` edited after generation) | 46 | 0 | 0 | 38 | 1 (B14, ASan) | 8 | 83 % | 5 | 93 % (38/41) | 1149 |
| c driver model (`vbus.c`/`vbus.h`) | 39 | 0 | 0 | 27 (28 on the later tree) | 0 | 12 (11) | 69 % | 7 | 84 % (27/32) | 1313 |
| r core, seeded mechanical (seed 20261017: operator, constant mutants) | 60 | 0 | 6 | 20 | 1 | 34 | 37 % | see 1.3 | 50 % on lines the bench executes | 1316 |
| total | 211 | 0 | 6 | 129 | 2 | 76 | | | | |

Wall time: first pass 1642 s (27 min) for all 211, sanitizer pass over 77 survivors 718 s, baselines 50 s. Three mutants (C04, C06, C12) first drew warnings and were rewritten so they compile cleanly; none is discarded in the final tables. The generated tables hold ids, not protected ids (no PID table exists): B05 (id 80 = PID of 16) and B01..B04 are the nearest forms of 'flip a parity bit, swap two entries'.

Kill matrix (full in `d2/` output of `mutate.py report`): the `session` scenario of `pair` kills 129, `pair/commander_header_from_sleep` 110, `dualcmd/fault_on_bus0_only` 110, `pair/checksum_error_rx` 106; `pair/response_error_set_clear` (strict xfail) kills 0 by design; `stock/commander_no_idle_sleep` only 2 (the control is one check); `pair/checksum_vectors` 6 and `pair/port_return_zero` 4 each guard only the driver's checksum / return codes. Mutants killed by exactly one scenario: `responder_idle_sleep_5s` 4, `sleep_and_wake` 4, `checksum_error_rx` 2, `session` 2, `no_response_characterization` 2, `wake_pulse_thresholds` 2, and one each for `break_lost`, `header_parity_error`, `commander_no_idle_sleep`, `model_first_header_switch`, `schedule_switch_at_slot_start`, `signal_write_in_progress`, `truncated_response`, `dualcmd/fault_on_bus0_only`: none of these is redundant.

### 1.1 Survivors judged equivalent or benign (hand analysis; not defects)
| Id | where (patched copy; upstream line) | change | why the bench cannot, and need not, see it |
|---|---|---|---|
| A02 | lin.c:450 (447) | idle supervision one tick (0.5 ms) early | inside the 4..10 s window of LP-8.3 |
| A03 | lin.c:456 (453) | idle counter not re-armed after the node slept | the wake-up event re-arms it in `CallbackHandler`; (the soak's counter-range invariant sees the transient 65535: white-box only) |
| A04 | lin.c:459 (456) | explicit GoToSleepMode in the timeout service dropped | `lin_bus_activity_timeout` sleeps the node too (redundant paths) |
| A08 | lin.c:491 (488) | SEND_DATA frame timeout never expires | a stuck transmitter cannot occur in the driver model |
| A10 | lin.c:567 (564) | frame budget without the header term (14 ticks = 7 ms) | a frame fits at the bench's response spaces (breaks only with spaces above about 14 bits) |
| A16 | lin.c:409 | every receive uses the 8-byte response timeout | spec has no upper bound; the error still falls inside the slot |
| A24 | lin.c:318 | `lin_lld_ignore_response` does not tell the driver | model treats 'no call' as ignore (BENCH.md contract item 4): a model weakness, not a core one |
| A25 | lin.c:218 | `lin_lld_tx_header` reports an error on success | `l_sch_tick` ignores the value (see observation O-1) |
| A63 | lin21_proto.c:83 | `\|=` becomes `=` on successful-transfer | state variable stays set until the status read |
| B13 | lin_cfg.c:94 | frame flag size 1 at offset 0 | in-bounds write to an unused byte |
| B22 | lin_cfg.c:141 | responder idle timeout 5.05 s | inside the 4..10 s window |
| B23 | lin_cfg.c:139 | commander idle counter 100 | with patch 0001 a commander never decrements it |
| B35, B36 | lin_cfg.h:27,28 | master interface count 1 to 2, interface count 2 to 3 | an unused zero-filled entry |
| C05 | vbus.c:288 | 'everyone' listener mask no longer special | 0xFFFFFFFF has every bit set anyway |
| C14, C15 | vbus.h:28 | default response space 12 or 0 bits | still legal; the sweep sets the space itself |
| C17 | vbus.c:734 | first timer tick one tick late | a phase shift; the phase sweep covers it |
| C28 | vbus.c:988 | MasterSendHeader never reports busy | valid schedules never overlap frames |
| C32 | vbus.c:533 | a new break no longer cuts a transfer short | no scenario starts a break inside a response |
| C35 | vbus.c:1129 | no response timeout while transmitting | a transmitter cannot get stuck in the model |

### 1.2 Survivors that are test gaps (defect rows RV-D2-01..11; each has a bench scenario in `tests/review/d2/kill_d2.c` that passes unmutated and kills the mutant: `python3 -I tests/review/d2/kill.py` prints both)
| Id | where | what it changes | why the bench misses it | killing scenario | soak sees it? |
|---|---|---|---|---|---|
| A12 | lin.c:612 (609) | bus activity no longer re-arms the idle counter | no scenario keeps a responder on a busy bus for more than 15 s of idle time (traffic is at most 300 ms) | `busy_bus_no_idle_sleep` (30 s of traffic, responder must never sleep) | yes (SLEEP_CAUSE) |
| A33 | lin_common_proto.c:254 | any id-60 frame sleeps a responder | the only id-60 frame ever sent is the real command | `id60_nonzero_first_byte_ignored` (dualresp) | yes |
| A41 | lin_common_proto.c:483 | a frame error clears the frame flag of an earlier good frame | every fault scenario faults the first instance of a frame | `flag_survives_a_later_error` | yes (FLAG) |
| A60 | lin_common_api.c:211 | commander ignores the torn-write protection | `signal_write_in_progress` pokes the responder path only; line never executed by any scenario | `commander_signal_write_in_progress` | no (no preemption in the model) |
| A20 | lin.c:435 | timeout service of every interface reads interface 0's node state | no scenario lets one responder interface idle out while the other sleeps | `idle_sleep_while_the_other_interface_sleeps` (dualresp) | yes (STUCK) |
| A07 | lin.c:480 (477) | header-state frame timeout never fires | no header byte is ever lost; a node stuck in RECV_SYNC never sleeps | `lost_sync_byte_returns_to_idle` | yes |
| A53 | lin_common_api.c:353 | `l_sch_tick` return value off by one (LP-3.6) | the value is never read | `sch_tick_return_value` | no |
| A57 | lin_common_api.c:125 | commander does not copy a received frame that ends exactly at the end of the frame buffer | the last frame of the buffer is the commander's own CmdC (published) in bench_pair and bench_dualcmd; no kill scenario possible with the fixtures | none (needs an LDF whose highest-id frame is subscribed by the commander) | no |
| A55, A65, A37, A38 | lin_common_api.c:485, lin21_proto.c:92, proto.c:221/338 | status word: last-PID byte, bus-activity bit, successful-transfer bit (rx or tx path alone) | bits never read (LP-7.4: optional) | none written (optional bits) | no |
| A05 | lin.c:453 (450) | bus-activity-timeout callback dropped | status word after an idle sleep not observed | none | no |
| B14 | lin_cfg.c:94 | flag offset 200 outside the flag table | only ASan (global redzone) kills it; the plain suite does not | (soak `table_check`) | yes (CONFIG) |
| B26 | lin_cfg.c:57 | go-to-sleep slot 4 ticks (8 ms < T_Frame_Maximum(8) 9.04 ms, LP-8.2) | bench does not time the slot; generator tests do | none | no |
| B31 | lin_cfg.c:23 | initial value of a subscribed signal (5 of 7 never read before reception, LP-5.3) | | none | no |
| B45 | lin_cfg.c:85 | second interface at 9600 baud | no failure is timed on the second interface | none | yes (CNT_FRAME bound from 19.2 kbit/s) |
| C04 | vbus.c:288 | a fault is seen by every node, listener mask ignored | scenarios assert only the node that must see it | `fault_for_one_listener_only` | n/a |
| C22 | vbus.c:698 | wired-AND replaced by 'last driver wins' | no scenario has two drivers in a slot | `two_publishers_arbitration` | n/a |
| C13, C19 | vbus.c:340, 859 | response bytes one byte-time early; ties tick-before-bus | model timing details no scenario pins | none | n/a |
| C39 | vbus.c:524 | commander woken by its own break loses its own header (LP-11.6) | survived on the freeze; **killed on the later tree** (new CHECK `frame_is(0, n, 1, W_CMDA, 9)`) | | |

### 1.3 Seeded batch (family r): 60 mutants, 6 compile to identical objects (DEV_ASSERT and dead branches)
34 survive. 14 sit on lines the bench never executes (gcov, `reach.py`): autobaud (`lin.c` 468/470), event-triggered and diagnostic branches, response_error, signal-flag loops (`flag_size` is 0 in the profile). 20 sit on executed lines: 5 are optional status bits (overrun `>`/`>=` R013 R014 R034, R057, R059), 1 return value (R056, same class as A53), 1 timeout index (R008, A10 class), 8 inert in this configuration (TL error path R020, collision/event R045 R047, flag copies R040 R054, esignal loops R039 R017 R031), 3 counters/boundaries with no observable effect (R024, R029 `0xFF` to 254, R028 saturation at 255, R042). **R023** (`action` initialised to 1 instead of 0) makes the core read the frame table at index 0xFF for an unknown id: undetected by the bench and by ASan (the access lands in another global): a note for the audit part (d1). Kill rate on executed lines 20/40 = 50 %.

## 2. Stress and invariants

`tests/review/d2/soak.c` + `soak.py`: the core, the generated tables of `bench_pair.toml`, `bench_dualcmd.toml`, `bench_dualresp.toml` and the **unmodified** `tests/bench/vbus.c`. Episodes (one forked process each, clean core state; 4096-entry frame log forces episodes) of ACTIVE phases (all random actions), PARK phases (NULL schedule, up to 35 s of silence), CLEAN phases (no faults, liveness). Per episode: random first-header mode, response space 0..8 bits, random timer phase, scripted bus masters (dualresp) or scripted responders. Every timer tick (500 us) the invariants below are checked; the oracle for LP-5.3 replicates what each node saw from the frame log plus the harness's own fault records.

Invariants (derived from `spec/lincp-profile.md`, not from the core): STATE, STUCK (no node in a header/response state beyond 12 ms after the last break), CNT_IDLE/CNT_FRAME/CNT_TICK (counters inside their ranges, no wrap; the commander's idle counter never moves), SCHED and SCH_SET (active schedule/entry in range; `l_sch_set` semantics incl. out-of-range entries), GRID (headers on the 2 ms grid, never closer than the shortest slot, never from the NULL schedule), STALL (a commander with a normal schedule sends within two slots), SLEEP_CAUSE/SLEEP_CMDR/SLEEP_EARLY/SLEEP_LIVE (sleep only by intact go-to-sleep, application request, or idle 4..10 s since the node's last event; a commander never by inactivity), WAKE_CAUSE/WAKE_LIVE, DEAF, GTS_RESP/GTS_CMDR, FRAME_EFFECT (after every frame each subscribed buffer holds the frame's data iff the node received it without error, unchanged otherwise, all other frames unchanged: LP-5.3, LP-9.1), PUB (wire data is a buffer state of the header phase: LP-5.2; checksum rule LP-2.4), FLAG (LP-6.1), CLEAN, CONFIG (table sanity: ranges, disjoint interface ranges), INDEP (LP-9.2: runs with a different fault/action plan on one bus leave the other bus's frame log, events, buffers, flags, counters bit-identical: 3 episodes per episode).

### 2.1 Numbers (later tree; plain `-O2`, 6 to 7 parallel processes; the plain and exposure rows use the final harness, the ASan and independence rows the harness one revision earlier, before the last two idle-reference changes of 2.2)
| Run | ticks (500 us) | bus time | seeds x configs | episodes | frames on the buses | frames evaluated | fault-free windows | violations |
|---|---|---|---|---|---|---|---|---|
| plain, default mask | 30 321 144 (pair 10.10 M, dualcmd 10.11 M, dualresp 10.10 M) | 15 160 s | 72 per configuration (seeds 5000..5071), 216 runs | 496 | 1 106 885 | 1 106 549 | 3 798 | **0** (305 s wall, 2121 CPU s) |
| ASan+UBSan | 10 365 125 | 5 183 s | 36 per configuration (seeds 6000..6035), 108 runs | 145 | 382 179 | 382 080 | 1 293 | **0**, no sanitizer report (140 s wall) |
| independence (`--indep`, dualcmd + dualresp) | 7 378 616 | 3 689 s | 72 per configuration (7000..7071) | 288 | 345 740 | 345 583 | 1 154 | **0** (576 digest comparisons: 0 differences) |
| exposure run `--mask 0x7FF` (adds application sleep requests and wake-ups in quiet phases) | 8.1 M (pair 4.05 M, dualresp 4.05 M) | 4 050 s | 24 per configuration (8000..8023) | 48 | | | | **19 SLEEP_CAUSE** (responder asleep again 0.1 to 3.2 s after its own wake-up): RV-D2-14 |

Faults injected in the plain run (all configurations): bit error at one node 26 847, bit error seen by all 14 920, sync byte error 11 872, PID bit error 14 386, break lost 9 416, byte dropped 17 814, short response 11 208, no response (node muted) 14 668, framing error (event through the callback seam) 3 705. Actions: signal writes 1 474 736, frame-flag clears 475 688, `l_sch_set` 92 220 (+10 363 out of range, 2 027 go-to-sleep), `l_ifc_wake_up` 64 623, wake pulses 100/150/250/5000/6000 us about 14 200 each (`vb_inject_pulse`; 100 and 150 us must not wake, the rest must), application sleep requests 8 762, status reads 151 452, scripted bus-master frames 288 814. Sleep entries by cause: go-to-sleep 12 606, idle 143 (all within 4..10 s), application 8 145; wakes by break 14 714, by pulse 6 157. Invariant checks (plain): STATE 60.6 M, STUCK 13.7 M, CNT_* 242 M, SCHED 47.2 M, GRID 2.5 M, STALL 16.9 M, SLEEP_LIVE 24.0 M, DEAF 2.3 M, WAKE_CAUSE 20 871, FRAME_EFFECT 4.02 M, PUB 0.59 M, CKSUM 1.0 M, FLAG 7.28 M, CLEAN 72 192, INDEP 576, GTS_RESP 9 781, SLEEP_EARLY 143, SLEEP_CMDR/SLEEP_CAUSE 0 violations. **Limit:** `INV_GTS_CMDR` is effectively off in these runs (0 checks): to avoid RV-D2-12 the harness does not call `l_sch_set` while a go-to-sleep frame is possible, and the guard also masks that check (it ran 130 times before the guard was widened, 0 violations). `stock core` not soaked (the commander idle counter invariant is for the patched core).

### 2.2 Candidate violations found, and what they were
Calibration took about a dozen iterations: every violation was triaged, and each one that was a fault of the invariant is listed because the invariants themselves are part of the harness. Harness errors (fixed, none left): counter reset on status read; wake cause observed one tick late; NULL-schedule header rule (GTS slot is delayed by a stale slot counter); a muted node cannot send a pulse; mute expiry race; application sleep inside a frame; pulse in flight; the frame in flight when the fault table is cleared; two equal xor faults cancelling at the transmitter; pulses counted as bus activity although the driver model gives awake nodes no event; the model gives the node that sends a wake pulse no event; drain length depending on bus state (broke the independence check); a shared script counter (independence). Real findings: **RV-D2-12** (found as dualcmd seed 5, GTS_CMDR: the commander did not sleep after an intact go-to-sleep frame) and **RV-D2-14** (an earlier plain run had 4 SLEEP_CAUSE violations in pair seeds 5006, 5011, 5036, 5046: 5006 and 5036 follow a wake-up of a sleeping responder, consistent with RV-D2-14; 5011 and 5046 were harness errors, an `l_ifc_wake_up` of an awake node counted as activity, since fixed). The later plain run has 0 violations because the harness then treated an awake node's `l_ifc_wake_up` and a sleeper's own wake-up as activity (see RV-D2-14: the exposure run is the one that reports it).

### 2.3 Is the soak able to see what the bench missed? (`soak.py --mutant ID`, 600 000 ticks per configuration)
Seen: A07 (CNT_FRAME wrap, STUCK), A12 (SLEEP_CAUSE), A20 (STUCK), A33 (SLEEP_CAUSE), A41 (FLAG), B14 (CONFIG: table range check), B45 (CNT_FRAME), A03 (CNT_IDLE: white-box transient). Not seen: A02 A04 A05 A08 A10 A16 A24 A25 A63 B13 B22 B23 B35 B36 (equivalent or benign), A37 A38 A53 A55 A57 A65 (status bits, return value, buffer-end boundary), A60 (torn write needs preemption), B26 B31.

### 2.4 CI run under sanitizers (`tools/ci/run_all.sh`)
Local suite **218 tests OK (9 skipped)**; on **FreeBSD 15.1-RELEASE-p5 amd64, clang 19.1.7, ASan+UBSan: 110 of 110 passed** (every scenario under both first-header settings, port-contract link checks, one expected failure `pair/response_error_set_clear`).

## 3. Defect table
| ID | Sev | Component | Title | Expected / actual | Reproducer |
|---|---|---|---|---|---|
| RV-D2-01 | MAJOR | bench | Idle counter re-arm by bus activity untested (A12) | a responder on a busy bus never sleeps (LP-8.3); mutant that sleeps it after 15 s of idle time passes the suite | `repro_RV-D2-01.py` |
| RV-D2-02 | MAJOR | bench | Non-zero-NAD id-60 frame never tried (A33) | only `00 FF..` sleeps a responder (LP-8.1); mutant sleeps on any id-60 frame, suite passes | `repro_RV-D2-02.py` |
| RV-D2-03 | MAJOR | bench | Frame flag kept across a later error untested (A41) | cleared only by the application (LP-6.1); mutant clears it on error, suite passes | `repro_RV-D2-03.py` |
| RV-D2-04 | MAJOR | bench | Commander torn-write protection untested (A60) | LP-5.2; the line is never executed by any scenario | `repro_RV-D2-04.py` |
| RV-D2-05 | MAJOR | bench | Per-interface node state in the timeout service untested (A20) | LP-9.1/9.2; mutant reading interface 0's state for both survives | `repro_RV-D2-05.py` |
| RV-D2-06 | MAJOR | bench | Lost sync/PID byte never injected (A07) | node must leave the header state and still sleep (LP-8.3); mutant stays in RECV_SYNC for ever, suite passes | `repro_RV-D2-06.py` |
| RV-D2-07 | MINOR | bench | Driver model's fault delivery not self-checked (C04 listener mask, C22 arbitration; C13, C19) | | `repro_RV-D2-07.py` |
| RV-D2-08 | MINOR | bench | `l_sch_tick` return value untested (A53, LP-3.6) | | `repro_RV-D2-08.py` |
| RV-D2-09 | MINOR | bench | No configuration has a commander-subscribed frame at the end of the frame buffer (A57) | | `repro_RV-D2-09.py` |
| RV-D2-10 | MINOR | bench | Status word bits never read (A55 A65 A37 A38; LP-7.4 optional) | | `repro_RV-D2-10.py` |
| RV-D2-11 | MINOR | bench | Table properties no scenario sees: flag offset range (B14, only ASan), GTS slot length (B26), initial values of subscribed signals (B31), baud of the second interface (B45) | | `repro_RV-D2-11.py` |
| RV-D2-12 | MINOR | core | Commander stays awake after its own go-to-sleep frame if the application selects another schedule while the frame is on the bus | LP-8.2: sleeps when the frame completed; actual: `lin_update_tx` tests the active schedule type, responders sleep, the commander does not | `repro_RV-D2-12.py` |
| RV-D2-13 | MINOR | bench | `vbus.h` offers no framing error (`LIN_FRAME_ERROR` never emitted: `LIN_LLD_FRAME_ERR` unreachable from the bench); `vb_add_fault` silently drops the 33rd fault; no query of consumed faults | | `repro_RV-D2-13.py` |
| RV-D2-14 | MINOR | core / port contract | A responder that wakes itself (`l_ifc_wake_up`) can fall asleep again after 0.03..2 s | LP-8.3: at least 4 s of inactivity; the idle counter is re-armed only in the driver callback and the model reports no event for the node's own pulse, so a counter left half-run by an application sleep is still low (`kill_d2.c idle_counter_rearmed_by_own_wake_up`); a port must report an event for its own wake-up, or `lin_lld_tx_wake_up` should re-arm | `repro_RV-D2-14.py` |
| RV-D2-15 | NIT | bench (test gap) | patch 0006: nothing in the repository's bench shows that `l_ifc_init` clears the commander's activity flag | expected: after traffic, a driver event that no tick has taken yet, then `l_ifc_init` on a silent bus, the first tick must not report bus activity (LIN 2.2A 7.2.5.8); mutant A77 (the clearing line removed) must be killed by a bench scenario; actual: mutant A77 survives all 52 + 4 + 7 scenarios of the three bench programs and the timer sweep; `kill_d2.c init_clears_commander_activity_flag` kills it (status 0x5010, bit 4 set, on the mutant) | `repro_RV-D2-15.py` |
| RV-D2-16 | NIT | bench (test gap) | patch 0006: nothing in the repository's tests shows that a responder's events and wake-up pulse stay out of a commander's activity record on another interface | expected: a commander on a silent bus must not report bus activity because the responder of the SAME core on another bus is busy or sends its own wake-up pulse (LIN 2.2A 7.2.5.8); actual: mutants A81 (the responder's callback also sets the commander block's flag) and A83 (the responder's own wake-up pulse sets it) survive every bench scenario, the stock-core and without-0006 controls and the status-trace comparison; `kill_d2.c responder_activity_is_not_commander_activity` kills both (a commander and a responder on separate buses) | `repro_RV-D2-16.py` |

## 4. Observations (not defects)
* **O-1** `l_sch_tick` ignores the value of `lin_lld_tx_header` (`lin_common_api.c:321` `(void)`): a refused header (LIN_BUS_BUSY: the model refuses while a wake-up pulse is on the bus) is a silently lost slot, no flag, no status. Spec silent (LP-11.6 covers only the sleep case).
* **O-2** `vbus.c` scans its 16 384-event array twice per event: about 40 us per tick, so 10^7 ticks cost 8 CPU minutes per configuration. A heap would make long runs 10x cheaper. The frame log caps at 4096 frames, which forces episodes.
* **O-3** Wake pulses: awake nodes get no event for a pulse (documented in `vbus.h`), so the bus-inactivity clock of LP-8.3 (any transition) is not what the core sees; the soak measures idle bounds from the node's own events.
* **O-4** The generated tables contain 6-bit ids, not protected ids; the core's parity comes from the driver (`LIN_ProcessParity`), which in the bench is `vbus.c`'s.
* **O-5** `transport/` and `diagnostic/` build to empty objects here; 14 of 34 random survivors are in code the LIN-CP profile never runs (autobaud, event-triggered frames, response_error, signal flags): candidates for a `core.kind = "lite"`-style trim, not for tests.

## 5. Not done, and why
No hardware, no CodeWarrior. Mutants of the generator source (`src/lingen`) are outside this report. `A57` has no kill scenario because no fixture LDF/role places a commander-subscribed frame last in the buffer. INV_GTS_CMDR is off in the final runs (above). The soak does not model preemption (no `T:signal_atomic_rw` read half, no XGATE). Equivalence judgements are by hand; the object-identity check only caught 6. Wall-clock and CPU numbers were measured with other jobs running.
