# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The lite core's review: classification of every mutant that survived the lite bench: a bench gap (its RV-LC row, with a kill scenario that fails
on the mutant and passes on the core), or equivalent (the reason). No survivor was classed a gap in the core. Writes the per-family kill rates on non-equivalent mutants.

    python3 -I tests/review/lite/classify_lc.py MUTATION_WORK KILL_MATRIX_JSON UNIT_JSON OUT_JSON"""
import json
import sys

sys.dont_write_bytecode = True

# kill scenario -> RV-LC row
ROW = {"kill_null_keeps_slot_in_progress": "01", "kill_init_keeps_countdown": "02", "kill_refused_header_retried": "03", "kill_signal_read_atomic": "04",
       "kill_flag_take_atomic": "05", "kill_tst_clr_pair_loses_nothing": "06", "kill_take_clears": "07", "kill_init_keeps_flags": "08",
       "kill_nostart_timeout_not_activity": "09", "kill_refused_header_not_activity": "10", "kill_own_wake_up_awake_restarts_idle": "11",
       "kill_refused_wake_pulse_stays_asleep": "12", "kill_partial_timeout_upper_bound": "13", "kill_partial_timeout_from_response_start": "14",
       "kill_header_timeout_upper_bound": "15", "kill_idle_sleep_reaches_the_port": "16", "kill_commander_ignores_foreign_gts_header": "17",
       "kill_completion_of_another_id_while_receiving": "18", "kill_tx_completion_of_another_id_while_sending": "19", "kill_overrun_is_an_error_at_once": "20",
       "kill_own_header_echo_sets_no_error": "21", "kill_responder_activity_bit_header_only": "22", "kill_model_header_timing": "23",
       "kill_sch_tick_return_value_full_cycle": "26", "kill_gts_with_any_entry": "27", "kill_init_keeps_status": "28", "kill_invalid_schedule_handle_ignored": "29",
       "kill_no_activity_after_gts_sleep": "30", "kill_dropped_partial_is_error": "31"}
# survivors no kill_lc.inc scenario kills: equivalent (reason), or a gap shown by another kill scenario
EXTRA_GAP = {"LD13": "32"}          # carriers_lc.inc on fixtures/bus2carriers.ldf
ARTEFACT = {"LR256", "LR257"}       # killed only because kill_dropped_partial_is_error re-runs l_sys_init in one process (real use runs it once, on zeroed storage)
E_CONTRACT = "equivalent under the seam contract (spec/lite-core.md section 5): the port never delivers the event sequence the mutant changes the handling of"
E_STATE = "equivalent: changes only the internal node state between an event and the next tick or timeout (only the sleep value is part of the interface, interface-names.md section 1); a second error report is invisible (bit 0 and response_error already set)"
E_TOL = "equivalent within the spec's tolerance: a count one tick off that is still never early (LP-11.4) and inside the window of section 8 (the count starts at a tick after the first byte, so k_response carries about two ticks of margin); core_unit.c checks the exact count"
E_ZERO = "equivalent: a field written at power-up or l_ifc_init that is overwritten before use, or static storage that is already zero (l_sys_init runs once, at power-up)"
E_MASK = "equivalent: the read goes through the multi-byte path or one byte further and is masked to the signal's width; no read leaves a buffer (ASan silent)"
E_UNUSED = "equivalent: a timeout count written in a state that never reads it (IDLE, SLEEP, UNINIT); every state that uses it arms its own"
E_BOUND = "equivalent: a bound for a value the API never receives (interface handles are generated, identifiers are 6 bits)"
REASON = {
    "LA22": "equivalent: a countdown held at 1 instead of 0 under NULL gives the entry point at the same next tick and the same return value",
    "LB04": E_STATE, "LB05": "equivalent: a header-phase error without an id reaches error_frame only when the frame in progress is that id's frame or none", "LB08": E_CONTRACT,
    "LB09": E_STATE, "LB10": "equivalent: decide() overwrites or clears the frame index at the next PID", "LB11": E_CONTRACT + " (no ACTIVITY in sleep)", "LB13": E_CONTRACT + " (rule 5 of the seam, lite/include/lite_seam.h: no event for an interface the port refused)",
    "LB16": "equivalent: NOTIFY falls into the default branch, which does nothing", "LC06": E_MASK, "LC08": "equivalent: data and flag are written inside one critical section; the order inside it is not observable",
    "LC17": E_CONTRACT + " (RX_COMPLETED carries the n the core asked for)", "LE10": E_CONTRACT + " (WAKEUP always precedes BREAK_OK in sleep)",
    "LE11": "equivalent: a sleeping node re-enters sleep at each tick; leaving sleep restarts the count", "LF01": E_TOL, "LF14": E_TOL, "LF15": E_TOL,
    "LG09": E_ZERO, "LI07": "equivalent: the core tests rx_count for zero and for n only", "LI17": "equivalent by itself: the model's balance check only prints and never fails a run (the cause of RV-LC-04 and RV-LC-05)",
    "LR001": E_MASK, "LR002": E_BOUND, "LR003": E_MASK, "LR007": "equivalent: the frame index is never equal to the frame count (LITE_NONE is 255)", "LR008": E_BOUND,
    "LR013": "equivalent on the host (32-bit int: 1U << 16 is defined); on a 16-bit int target the shift by the width is undefined: an item for an audit on the HCS08 target, not for the host bench",
    "LR014": "equivalent: the go-to-sleep command always carries 8 bytes", "LR021": E_TOL, "LR022": E_TOL + " (the no-start abort is quiet: no status, the idle window runs on)", "LR026": "equivalent: entry 0 and entry 1 both start at the first slot",
    "LR051": E_STATE, "LR052": E_STATE, "LR053": "equivalent: a commander's failed go-to-sleep transmission is reported by that transmission's own timeout inside the slot (bit 0 at the same read)",
    "LR068": E_STATE, "LR072": E_STATE, "LR073": E_STATE, "LR087": "equivalent on the fixtures: a commander still waiting for a response that never started at the end of its slot (the no-start abort always fires first: every slot is longer than k_nostart)",
    "LR089": "equivalent: a commander's own response is always over before its slot ends (LP-3.2)", "LR091": "equivalent on the fixtures: as LR087 (a response that never started is never pending at a slot end)",
    "LR092": "equivalent on the bench: a retried header still goes out and its frame is identified at its PID_OK (only a retried go-to-sleep slot would differ, and none is retried)",
    "LR111": E_CONTRACT + " (completion events always name their frame)", "LR117": E_CONTRACT + " (WAKEUP always precedes BREAK_OK in sleep)", "LR119": E_CONTRACT + " (the port reports SHORT_RESPONSE before the BREAK_OK that cut the response: one error counted once)",
    "LR135": E_CONTRACT + " (completion events always name their frame)", "LR137": "equivalent: a commander has no carriers; a responder's error in id 60 has no further effect on the bench",
    "LR145": E_STATE, "LR148": "equivalent on the bench: the port takes a header only while idle, so a taken header with a response still awaited does not occur",
    "LR149": "equivalent: the frame index set for a refused header is set again at the next PID_OK", "LR151": E_CONTRACT + " (RX_COMPLETED carries the n the core asked for)",
    "LR153": "equivalent: as LR053", "LR154": "equivalent: NOTIFY does nothing either way; the interface pointer is never null for a generated handle",
    "LR167": "equivalent: l_sch_tick is never called for a responder interface (it has no schedule tick)", "LR172": E_MASK, "LR178": E_ZERO, "LR179": E_ZERO, "LR206": "equivalent: no signal is 15 bits wide; 16 bits give the same mask",
    "LR210": E_MASK, "LR222": E_UNUSED, "LR223": E_UNUSED, "LR224": E_UNUSED, "LR225": E_CONTRACT + " (completion events always name their frame)",
    "LR227": "equivalent: a header the commander does not answer stays in the header state until the header timeout instead of going idle at once; only internal state differs",
    "LR232": "equivalent: the go-to-sleep command always carries 8 bytes", "LR236": E_UNUSED, "LR237": E_CONTRACT + " (completion events always name their frame)",
    "LR238": E_CONTRACT + " (completion events always name their frame)", "LR239": E_UNUSED, "LR241": E_TOL, "LR243": E_TOL + " (the no-start abort is quiet)", "LR246": E_UNUSED,
    "LR250": E_ZERO, "LR251": E_ZERO, "LR252": E_ZERO, "LR254": E_ZERO, "LR255": E_ZERO, "LR256": E_ZERO + " (killed only by a kill scenario that re-runs l_sys_init after traffic)",
    "LR257": E_ZERO + " (killed only by a kill scenario that re-runs l_sys_init after traffic)", "LR259": E_BOUND,
    "LR264": "equivalent: the return value of the compatibility call for an invalid or uninitialised interface is not specified; it stays a no-op", "LR265": "equivalent: as LR264",
    "LR268": E_BOUND, "LR271": "equivalent on the bench: as LR092", "LR289": "equivalent: l_sch_tick is never called for a responder interface", "LR298": "equivalent: entry 0 and entry 1 both start at the first slot",
    "LH14": "equivalent on bus.ldf: the Normal schedule begins with the two slots of Fast, so a Fast that starts at Normal's first slot plays the same frames",
}


def main(work, kmp, unitp, out):
    done = {}
    with open(work + "/results.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                done[d["id"]] = d
    km = json.load(open(kmp, encoding="utf-8"))
    unit = json.load(open(unitp, encoding="utf-8"))
    cls = {}
    for mid, d in sorted(done.items()):
        if d["verdict"] != "SURVIVED":
            continue
        kills = sorted(km.get(mid, {}))
        if mid in ARTEFACT:
            cls[mid] = {"class": "equivalent", "reason": REASON[mid]}
        elif kills:
            rows = sorted(set(ROW[k] for k in kills))
            cls[mid] = {"class": "bench gap", "rows": ["RV-LC-" + r for r in rows], "kill": kills}
        elif mid in EXTRA_GAP:
            cls[mid] = {"class": "bench gap", "rows": ["RV-LC-" + EXTRA_GAP[mid]], "kill": ["kill_every_carrier_carries_it"]}
        else:
            cls[mid] = {"class": "equivalent", "reason": REASON[mid]}
        cls[mid]["line"] = d["applied"][0][1] if d.get("applied") else None
        cls[mid]["where"] = d["applied"][0][0] if d.get("applied") else d["target"]
        cls[mid]["change"] = d["desc"]
        cls[mid]["core_unit"] = unit.get(mid, "n/a (not a core mutant)")
    fams = {}
    for mid, d in done.items():
        f = fams.setdefault(d["fam"], {"generated": 0, "killed": 0, "discarded": 0, "equiv_obj": 0, "survived": 0, "equivalent": 0, "gap": 0, "core_gap": 0})
        f["generated"] += 1
        v = d["verdict"]
        f[{"KILLED": "killed", "DISCARDED": "discarded", "EQUIV_OBJ": "equiv_obj", "SURVIVED": "survived"}[v]] += 1
        if v == "SURVIVED":
            f["equivalent" if cls[mid]["class"] == "equivalent" else "gap"] += 1
    for f in fams.values():
        ne = f["killed"] + f["gap"]
        f["raw_rate"] = round(100.0 * f["killed"] / (f["killed"] + f["survived"]), 1)
        f["rate_non_equivalent"] = round(100.0 * f["killed"] / ne, 1) if ne else None
        f["rate_with_kill_scenarios"] = round(100.0 * (f["killed"] + f["gap"]) / ne, 1) if ne else None
    json.dump({"families": fams, "survivors": cls}, open(out, "w", encoding="utf-8"), indent=1, sort_keys=True)
    for k in sorted(fams):
        print(k, fams[k])


if __name__ == "__main__":
    main(*sys.argv[1:5])
