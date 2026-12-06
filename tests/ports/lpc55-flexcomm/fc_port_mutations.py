# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The tests of the LPC55 FLEXCOMM port can fail: each mutation below is a one-place change to a COPY of the port's sources (or of the models) of the kind a bring-up or a refactoring makes, and
the named runs of the port's scenarios must catch it (at least one run exits non-zero or stops on a model's violation). A control builds the unmutated copy the same way and every run of it must pass,
so a harness that cannot fail does not pass either. The static checks have their mutations in fc_port_checks.py (the layering lint and the configuration errors).
HOST-SIMULATED: a mutation the models cannot show is not in this list."""
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import fc_build  # noqa: E402
import fc_port_tests  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, run  # noqa: E402

OWN = os.path.join(HERE, "c", "port_bench_fc.c")
PAIR = os.path.join(support.FIXTURES, "bench_pair.toml")
HAL = "src/linp_hal_flexcomm.c"
ISR = "src/linp_isr_flexcomm.c"


def R(scenario, *args, mode="lost", **env):
    """one run of a scenario: name, its integer parameters, the first-header setting, the environment of the models"""
    return (scenario, args, mode, env)


# program: "own" (c/port_bench_fc.c) or a bench program of tests/bench/ ("bench_pair.c"); runs: the runs that must catch it (any one is enough); "all": every scenario of the program, once, in both modes;
# port_defines (optional): the build choice the mutated code exists in (the mutation and its control are both built with it)
MUTATIONS = [
    dict(name="the divider is left halted", file=HAL, old="FCW(LINP_SYSCON_BASE, reg, div & LINP_CLKDIV_DIV);", new="FCW(LINP_SYSCON_BASE, reg, (div & LINP_CLKDIV_DIV) | LINP_CLKDIV_HALT);",
         program="own", runs=[R("the_clocks_are_programmed")]),
    dict(name="CLKUNLOCK is raised for the clock writes (the part freezes its clocks with it)", file="include/linp_flexcomm_config.h", old="#define LINP_FC_CLKUNLOCK 0\n", new="#define LINP_FC_CLKUNLOCK 1\n",
         program="own", runs=[R("the_clocks_are_programmed")]),
    dict(name="the divider's read-back is not checked", file=HAL, old="    return ((FCR(LINP_SYSCON_BASE, reg) & (LINP_CLKDIV_DIV | LINP_CLKDIV_HALT)) == (div & LINP_CLKDIV_DIV)) ? 1UL : 0UL;\n", new="    return 1UL;\n",
         program="own", runs=[R("a_reading_the_build_is_not_made_for_is_counted_and_never_hangs", LINP_SIM_CLKUNLOCK="1")]),
    dict(name="the break character is not waited for its flag", file=HAL, old="                stat = break_flag_wait(slot, base, stat);\n", new="                (void)break_flag_wait;\n",
         program="own", runs=[R("the_break_character_policy_is_the_parts_reading")]),
    dict(name="BRGVAL is the divisor and not the divisor minus one", file=HAL, old="FCW(base, LINP_FC_BRG, (sbr > 0UL) ? (sbr - 1UL) : 0UL);", new="FCW(base, LINP_FC_BRG, (sbr > 0UL) ? sbr : 0UL);",
         program="own", runs=[R("fc_registers_after_init")]),
    dict(name="the oversampling is 8 clocks per bit", file=HAL, old="FCW(base, LINP_FC_OSR, LINP_OSR_16);", new="FCW(base, LINP_FC_OSR, 0x7UL);",
         program="own", runs=[R("fc_registers_after_init")]),
    dict(name="the NVIC priority is written without the shift into the implemented bits", file=HAL, old="v |= ((uint32_t)((prio << (8U - LINP_NVIC_PRIO_BITS)) & 0xFFU)) << shift;", new="v |= ((uint32_t)(prio & 0xFFU)) << shift;",
         program="own", runs=[R("interrupts_are_programmed")]),
    dict(name="the break interrupt is not enabled", file=HAL, old="FCW(base, LINP_FC_INTENSET, LINP_INTEN_DELTARXBRK);", new="FCW(base, LINP_FC_INTENSET, 0UL);",
         program="own", runs=[R("fc_registers_after_init")]),
    dict(name="the receive-level interrupt is not enabled", file=HAL, old="FCW(base, LINP_FC_FIFOINTENSET, LINP_FIFOINT_RXLVL | LINP_FIFOINT_RXERR);", new="FCW(base, LINP_FC_FIFOINTENSET, LINP_FIFOINT_RXERR);",
         program="bench_pair.c", runs=["all"]),
    dict(name="the pins are set after the Flexcomm has been touched", file=HAL, old="    linp_board_lin_pins((unsigned)slot);                                          /* the pads (the board's) */\n    if ((fc_clock(fc) == 0UL) && (slot < LINP_NSLOTS))                             /* source, divider, gate on, reset pulse */\n    {\n        clk_fail_note(slot);\n    }\n    FCW(base, LINP_FC_PSELID, LINP_PSELID_USART);                                  /* the USART function (LOCK left clear) */\n",
         new="    if ((fc_clock(fc) == 0UL) && (slot < LINP_NSLOTS))\n    {\n        clk_fail_note(slot);\n    }\n    FCW(base, LINP_FC_PSELID, LINP_PSELID_USART);\n    linp_board_lin_pins((unsigned)slot);\n",
         program="own", runs=[R("pins_are_set_before_the_flexcomm_is_touched")]),
    dict(name="the echo watchdog never runs out", file=HAL, old="    st = &fcs[slot];\n    if (st->echo_wait == 0U)", new="    st = &fcs[slot];\n    return 0U;\n    if (st->echo_wait == 0U)",
         program="own", runs=[R("a_dropped_echo_is_one_bit_error_and_the_next_header_goes_out"), R("a_bit_error_with_no_echo_in_the_pid_is_a_readback_error")]),
    dict(name="the transmit FIFO is not emptied when the echo watchdog fires", file=HAL, old="    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX);\n    st->berr_pend = 1U;", new="    st->berr_pend = 1U;",
         program="own", runs=[R("a_stalled_transmitter_leaves_nothing_queued_when_the_watchdog_fires")]),
    dict(name="a late break is not counted", file=HAL, old="diagc[slot].brk_late = (linp_u16)(diagc[slot].brk_late + 1U);", new="",
         program="own", runs=[R("the_break_order_budget", 1500)]),
    dict(name="the engine's bytes are not held behind TXBRKEN (the defect found in stage 3)", file=HAL, old="        if (fcs[slot].txbrk_on != 0U)\n        {\n            /* TXBRKEN may still be set", new="        if (0)\n        {\n            /* TXBRKEN may still be set",
         program="bench_pair.c", runs=[R("session", LINP_SIM_TXBRK_SELFCLEAR="0", LINP_SIM_XG_LAT_NS="100000"), R("sleep_and_wake", LINP_SIM_TXBRK_SELFCLEAR="0", LINP_SIM_XG_LAT_NS="100000"), "all-with-env"], env_all=dict(LINP_SIM_TXBRK_SELFCLEAR="0", LINP_SIM_XG_LAT_NS="100000")),
    dict(name="the dummy character kept behind a held break is not emptied", file=HAL, old="    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX);   /* the dummy character, if the part kept it behind a break that ran on until now */\n",
         new="", program="bench_pair.c", runs=["all-with-env"], env_all=dict(LINP_SIM_TXBRK_READING="1")),
    dict(name="the tick is moved on from the counter and not from its own last match", file=HAL, old="    mr = FCR(LINP_CT_BASE, LINP_CT_MR0) + TPT;", new="    mr = FCR(LINP_CT_BASE, LINP_CT_TC) + TPT;",
         program="own", runs=[R("the_tick_period_is_what_the_registers_say", LINP_SIM_CPU_LAT_NS="25000"), R("diag_part", LINP_SIM_CPU_LAT_NS="25000")]),
    dict(name="the critical section does not mask", file=HAL, old="    return (uint8_t)linp_host_irq_save();", new="    return 0U;",
         program="own", runs=[R("an_interrupt_never_enters_a_critical_section"), R("the_engine_is_never_entered_from_a_preemptible_context")]),
    dict(name="the LIN interrupt does not hand the events to the core", file=ISR, old="        linp_cpu_handoff();\n        n++;", new="        n++;",
         program="bench_pair.c", runs=["all"]),
    dict(name="the LIN interrupt serves one entry and stops (the receive level does not come again)", file=ISR, old="(n < (linp_u8)LINP_FC_DRAIN_MAX)", new="(n < 1U)",
         program="own", runs=[R("the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call"), R("the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call", LINP_SIM_RXLVL_EDGE="1")]),
    dict(name="the break one-shots are never served", file=ISR, old="        linp_hal_oneshot_service(ir);                    /* the end of a break, before anything that could take a bit time */\n", new="",
         program="bench_pair.c", runs=["all-with-env"], env_all=dict(LINP_SIM_TXBRK_READING="1")),
    dict(name="the model's STAT-race injection does nothing (the scenario must notice)", file="sim/sim.c", old="if ((sim.cfg.stat_race != 0U) && ((v & LINP_STAT_DELTARXBRK) != 0U) && f->rxbrk)", new="if ((0U) && ((v & LINP_STAT_DELTARXBRK) != 0U) && f->rxbrk)",
         program="own", runs=[R("a_break_that_ends_between_the_read_and_the_clear_is_recovered")]),
    dict(name="the model's held-dominant line is never held (the scenario must notice)", file="sim/sim.c", old="    return (sim.hold_to != 0ULL) && (vb_now_ns() >= sim.hold_from) && (vb_now_ns() < sim.hold_to);", new="    return 0;",
         program="own", runs=[R("a_line_held_dominant_holds_nothing_and_the_link_recovers")]),
    # ---- receive noise, switching off and on, the break detector's and the watchdog's corner cases, the delimiter, the HAL's counters and bounds ----
    dict(name="the noise flag of the head entry is not reported (NF)", file=HAL, old="r = (linp_u8)(r | LINP_SR1_NF);", new="r = (linp_u8)(r | 0U);",
         program="own", runs=[R("receive_noise_is_counted_as_noise_and_a_framing_error_is_not")]),
    dict(name="NF is taken from the framing-error bit", file=HAL, old="if ((v & LINP_FIFORD_RXNOISE) != 0UL)", new="if ((v & LINP_FIFORD_FRAMERR) != 0UL)",
         program="own", runs=[R("receive_noise_is_counted_as_noise_and_a_framing_error_is_not")]),
    dict(name="DEINIT leaves the USART enabled", file=HAL, old="        FCW(base, LINP_FC_CFG, 0UL);                                               /* ENABLE = 0: silent until the next INIT */\n", new="",
         program="own", runs=[R("switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent")]),
    dict(name="DEINIT leaves the module's interrupts enabled", file=HAL, old="        FCW(base, LINP_FC_INTENCLR, LINP_INTEN_ALL);\n        FCW(base, LINP_FC_FIFOINTENCLR, LINP_FIFOINT_ALL);\n        FCW(base, LINP_FC_CTL, 0UL);",
         new="        FCW(base, LINP_FC_CTL, 0UL);", program="own", runs=[R("switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent")]),
    dict(name="DEINIT leaves a break held", file=HAL, old="        FCW(base, LINP_FC_CTL, 0UL);                                               /* no break held, the transmitter free */\n", new="",
         program="own", runs=[R("switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent")]),
    dict(name="DEINIT leaves the slot's one-shot armed", file=HAL, old="    oneshot_cancel(slot);\n    st->echo_wait = 0U;\n    st->berr_pend = 0U;", new="    st->echo_wait = 0U;\n    st->berr_pend = 0U;",
         program="own", runs=[R("switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent")]),
    dict(name="INIT leaves the stale STAT flags", file=HAL, old="    FCW(base, LINP_FC_STAT, LINP_STAT_CLEAR_ALL);", new="",
         program="own", runs=[R("a_stale_break_flag_is_not_a_break_after_switching_on")]),
    dict(name="DEINIT keeps a pending bit error", file=HAL, old="    st->echo_wait = 0U;\n    st->berr_pend = 0U;\n    st->txbrk_on = 0U;", new="    st->echo_wait = 0U;\n    st->txbrk_on = 0U;",
         program="own", runs=[R("the_hal_switched_off_keeps_no_bit_error")]),
    dict(name="a new break read while the detector still reads 'in break' is not reported", file=HAL, old="((rb != 0U) && ((st->in_break == 0U) || (d != 0U)))", new="((rb != 0U) && (st->in_break == 0U))",
         program="own", runs=[R("a_second_break_read_late_while_the_first_still_reads_in_break_is_reported")]),
    dict(name="a line held dominant at INIT is taken for a break", file=HAL, old="st->in_break = ((FCR(base, LINP_FC_STAT) & LINP_STAT_RXBRK) != 0UL) ? 1U : 0U;", new="st->in_break = 0U;",
         program="own", runs=[R("a_line_held_dominant_at_init_is_no_break_event")]),
    dict(name="a reported break does not disarm the echo watchdog", file=HAL, old="                st->echo_wait = 0U;                                              /* a reported break is an answer */\n", new="",
         program="own", runs=[R("a_foreign_break_is_an_answer_to_the_echo_watchdog")]),
    dict(name="the late-break note is never re-armed", file=HAL, old="                st->late_noted = 0U;\n", new="",
         program="own", runs=[R("a_late_break_is_counted_again_after_a_break_in_time")]),
    dict(name="the echo watchdog fires although the echo is waiting in the module", file=HAL,
         old="if (((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL) || ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL))", new="if ((FCR(base, LINP_FC_FIFOSTAT) & 0UL) != 0UL)",
         program="own", runs=[R("the_echo_watchdog_waits_for_an_echo_the_module_holds")]),
    dict(name="mode 1: the delimiter is half a bit", file=HAL, old="oneshot_arm(slot, (TPB * 3UL) / 2UL, 2U);", new="oneshot_arm(slot, (TPB * 1UL) / 2UL, 2U);", port_defines=("LINP_FC_BREAK_MODE=1",),
         program="own", runs=[R("the_delimiter_after_the_hals_break_is_at_least_one_bit", LINP_SIM_TXBRK_READING="1")]),
    dict(name="the divisor's high byte is shifted by 7", file=HAL, old="sbr = ((uint32_t)sbr_hi << 8) | (uint32_t)sbr_lo;", new="sbr = ((uint32_t)sbr_hi << 7) | (uint32_t)sbr_lo;",
         program="own", runs=[R("a_divisor_above_255_is_programmed_whole")]),
    dict(name="the drain bound is 2 calls, not 4", file="include/linp_flexcomm_config.h", old="#define LINP_FC_DRAIN_MAX 4 ", new="#define LINP_FC_DRAIN_MAX 2 ",
         program="own", runs=[R("a_full_fifo_is_emptied_by_one_interrupt")]),
    dict(name="the drain loop makes one call more than its bound", file=ISR, old="(n < (linp_u8)LINP_FC_DRAIN_MAX)", new="(n <= (linp_u8)LINP_FC_DRAIN_MAX)",
         program="own", runs=[R("a_fifo_that_refills_while_it_is_served_holds_the_interrupt_for_the_bound_only")]),
    dict(name="the drain loop goes on while no break change is pending", file=HAL, old="return ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL) ? 1U : 0U;", new="return ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) == 0UL) ? 1U : 0U;",
         program="own", runs=[R("the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call")]),
    dict(name="a divider that did not take is counted down", file=HAL, old="diagc[slot].clk_fail = (linp_u8)(diagc[slot].clk_fail + 1U);", new="diagc[slot].clk_fail = (linp_u8)(diagc[slot].clk_fail - 1U);",
         program="own", runs=[R("a_divider_that_does_not_take_is_counted_once_for_each")]),
    dict(name="a break the backstop ended is counted down", file=HAL, old="diagc[slot].brk_clr = (linp_u16)(diagc[slot].brk_clr + 1U);", new="diagc[slot].brk_clr = (linp_u16)(diagc[slot].brk_clr - 1U);",
         program="own", runs=[R("the_backstop_counts_each_break_it_ends")]),
    # ---- the tick against the CTIMER's readings ----
    dict(name="the tick's catch-up margin is zero counts, not two", file=HAL, old="if (((int32_t)(mr - tc)) > 1)", new="if (((int32_t)(mr - tc)) > 0)",
         program="own", runs=[R("a_tick_acknowledged_one_count_before_its_next_match_keeps_ticking")]),
    dict(name="the tick's catch-up margin is one count, not two", file=HAL, old="if (((int32_t)(mr - tc)) > 1)", new="if (((int32_t)(mr - tc)) >= 1)",
         program="own", runs=[R("a_tick_acknowledged_one_count_before_its_next_match_keeps_ticking")]),
    dict(name="the tick flag is cleared before MR0 moves on", file=HAL, old="    FCW(LINP_CT_BASE, LINP_CT_MR0, mr);\n    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));\n    for",
         new="    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));\n    FCW(LINP_CT_BASE, LINP_CT_MR0, mr);\n    for",
         program="own", runs=[R("a_tick_acknowledged_on_its_own_count_is_one_tick")]),
    dict(name="a break flag with no start since INIT (the part's view of a line held dominant at INIT) is taken for a break", file=HAL,
         old="            if ((stat & LINP_STAT_START) == 0UL)\n            {", new="            if (0)\n            {",
         program="own", runs=[R("a_line_held_dominant_at_init_is_no_break_event_on_the_part")]),
]


def copy_tree(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))


@unittest.skipUnless(compilers(), "no C compiler found")
class FcMutations(unittest.TestCase):
    cc = None

    def prepare(self, d, mutation):
        """a copy of the port and of the models in `d`, the mutation applied; returns (port, sim)"""
        port = os.path.join(d, "port")
        sim = os.path.join(d, "sim")
        copy_tree(fc_build.PORT, port)
        copy_tree(fc_build.SIM, sim)
        if mutation is not None:
            root = sim if mutation["file"].startswith("sim/") else port
            rel = mutation["file"][4:] if mutation["file"].startswith("sim/") else mutation["file"]
            path = os.path.join(root, rel)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            count = mutation.get("count", 1)
            self.assertEqual(text.count(mutation["old"]), count, "the text of the mutation is not in %s (the sources changed): %s" % (mutation["file"], mutation["name"]))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace(mutation["old"], mutation["new"]))
        return port, sim

    def build(self, d, mutation, program, port_defines=()):
        port, sim = self.prepare(d, mutation)
        cc = compilers()[0]
        bench = OWN if program == "own" else program
        return fc_build.build(cc, os.path.join(d, "b"), PAIR, bench, port=port, sim=sim, port_defines=list(port_defines))

    def exec(self, exe, scenario, args, mode, env):
        e = dict(os.environ, VB_FIRST_HEADER=mode, ASAN_OPTIONS="detect_leaks=0")
        e.update(env)
        r = run([exe, scenario] + [str(a) for a in args], env=e, timeout=600)
        return r.returncode != 0 or "SIM VIOLATION" in r.stdout, r.stdout + r.stderr

    def scenario_names(self, exe):
        rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
        skip = ("status_and_events_from_the_model", "rx_data_bytes_are_events")
        return [name for name, *flags in rows if ("args" not in flags) and ("xfail" not in flags) and name not in skip]

    def killed(self, exe, run_spec, env_all):
        """did a run of the spec catch the mutation: (True, name) for the first that did"""
        if run_spec in ("all", "all-with-env"):
            env = env_all if run_spec == "all-with-env" else {}
            for name in self.scenario_names(exe):
                if self.does_not_apply(name, env):
                    continue
                for mode in ("lost", "processed"):
                    bad, out = self.exec(exe, name, (), mode, dict(env, **self.scenario_env(name)))
                    if bad:
                        return True, "%s (%s)" % (name, mode)
            return False, ""
        scenario, args, mode, env = run_spec
        bad, out = self.exec(exe, scenario, args, mode, dict(env, **self.scenario_env(scenario)))
        return bad, scenario

    @staticmethod
    def does_not_apply(name, env):
        """the exclusions of the test classes for the same environment (fc_port_tests): the scenarios that assert the bus model's exact times do not hold under an interrupt latency, and the ones that
        take the node's break to be the bus's parameter do not hold where it is the HAL's"""
        if ("LINP_SIM_XG_LAT_NS" in env or "LINP_SIM_CPU_LAT_NS" in env) and (name in fc_port_tests.EXACT_TIME or "two_publishers" in name):
            return True
        if env.get("LINP_SIM_TXBRK_READING") == "1" and name in fc_port_tests.BREAK_LENGTH_IS_THE_HALS:
            return True
        return False

    @staticmethod
    def scenario_env(name):
        return {"two_publishers_arbitration": {"LINP_SIM_CPU_LAT_NS": "208332"}, "break_lost": {"LINP_SIM_OWN_BREAK_EARLY": "0"}, "commander_header_from_sleep": {"LINP_SIM_OWN_BREAK_EARLY": "0"}}.get(name, {})

    def test_the_unmutated_copy_passes_every_run_of_every_mutation(self):
        """the control: the same builds and the same runs, nothing changed: a mutation that is 'caught' by a harness that always fails would be no proof"""
        with TempDir() as d_own, TempDir() as d_pair:
            exes = {"own": self.build(d_own, None, "own"), "bench_pair.c": self.build(d_pair, None, "bench_pair.c")}
            built = {}
            for m in MUTATIONS:
                exe = exes[m["program"]]
                if m.get("port_defines"):
                    key = (m["program"],) + tuple(m["port_defines"])
                    if key not in built:
                        built[key] = self.build(os.path.join(d_own, "pd%d" % len(built)), None, m["program"], m["port_defines"])
                    exe = built[key]
                for spec in m["runs"]:
                    with self.subTest(mutation=m["name"], run=spec if isinstance(spec, str) else spec[0]):
                        killed, what = self.killed(exe, spec, m.get("env_all", {}))
                        self.assertFalse(killed, "the unmutated copy fails %s: the harness is broken" % what)

    def test_each_mutation_is_caught(self):
        for m in MUTATIONS:
            with self.subTest(mutation=m["name"]), TempDir() as d:
                exe = self.build(d, m, m["program"], m.get("port_defines", ()))
                caught = []
                for spec in m["runs"]:
                    killed, what = self.killed(exe, spec, m.get("env_all", {}))
                    if killed:
                        caught.append(what)
                        break
                self.assertTrue(caught, "not caught by any of its runs: %s" % m["name"])


if __name__ == "__main__":
    unittest.main()
