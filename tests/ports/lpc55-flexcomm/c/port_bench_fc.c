/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * port_bench_fc.c - the FLEXCOMM port's own scenarios (ports/lpc55-flexcomm/): what the bench's scenarios cannot say about a port because they never see a USART, a FIFO, a timer or an
 * interrupt controller. Same conventions as tests/ports/s12x-xgate/c/port_bench.c, whose scenarios that do not depend on an S12 SCI or the XGATE are used as they are (the file is included,
 * its main renamed, and the scenarios this table does not list are compiled and not run: each names an S12 register or the XGATE and has a counterpart below or does not apply); each
 * scenario names the bring-up failure, the requirement or the design rule it shows. One program: a commander on LI0 and a responder on LI1 on one virtual bus, on the Flexcomm modules of
 * the slots of the bench's hardware instances (tests/ports/lpc55-flexcomm/fc_build.py: modules 5, 2 and 3 for slots 0, 1 and 2).
 */

#include "linp_flexcomm_config.h"            /* the port's configuration before anything that includes the shared linp_config.h */

#include "bench_common.h"

#include "linp_diag.h"
#include "vbus_ext.h"
#include "linp_hal.h"
#include "sim.h"
#include "s12_names.h"

/* The XGATE port's scenarios about the XGATE itself call these; they are compiled with the file and not run here. */
static void sim_set_xgate_enabled(int on) { (void)on; }
static void sim_set_xgie(int on) { (void)on; }
static void sim_set_addr_skew(unsigned long skew) { (void)skew; }
static unsigned long sim_xgate_runs(unsigned ch) { (void)ch; return 0UL; }
static void sim_run_xgate_now(void) { sim_irq_now(); }

#define main xgate_port_bench_main                  /* the XGATE port's table and main are not used */
#define scenarios xgate_port_scenarios
#include "../../s12x-xgate/c/port_bench.c"
#undef scenarios
#undef main

/* ======================================================================================================================================================================== */
/* The FLEXCOMM port's own scenarios                                                                                                                                        */
/* ======================================================================================================================================================================== */

#define FC_OF(hw) ((unsigned)LINP_SLOT_FLEXCOMM_OF(hw))
#define IRQ_OF(hw) ((unsigned)LINP_PART_FC_IRQ(FC_OF(hw)))

/* ---- the part table and the registers, from the reference manual, typed here and not read from the macros ----------------------------------------------------------------- */
static int part_table_matches_the_manual(void)
{
    /* The port's macros and the models read the same table, so a wrong base address or interrupt number is wrong in both and every other scenario agrees with itself. These are the numbers of
       the LPC553x Reference Manual Rev. 4 (table 340 Flexcomm bases, table 13 interrupts, 33.6.1.1 CTIMER bases, 8.5.1 SYSCON, 7.6.1 IOCON, 5.1.1 priority bits), typed out here. */
    static const unsigned long fcbase[8] = { 0x40086000UL, 0x40087000UL, 0x40088000UL, 0x40089000UL, 0x4008A000UL, 0x40096000UL, 0x40097000UL, 0x40098000UL };
    static const unsigned long ctbase[5] = { 0x40008000UL, 0x40009000UL, 0x40028000UL, 0x40029000UL, 0x4002A000UL };
    static const unsigned long ctirq[5] = { 10UL, 11UL, 36UL, 13UL, 37UL };
    static const unsigned long ctgate_bit[5] = { 26UL, 27UL, 22UL, 21UL, 22UL };       /* AHBCLKCTRL1 bits 26, 27, 22; AHBCLKCTRL2 bits 21, 22 */
    static const uint32_t basetab[8] = LINP_PART_FC_BASES;
    unsigned n;

    for (n = 0U; n < 8U; n++)
    {
        CHECK_EQ((unsigned long)basetab[n], fcbase[n]);
        CHECK_EQ((unsigned long)LINP_PART_FC_IRQ(n), 14UL + n);                          /* FLEXCOMM0_IRQ is IRQ 14 (vector 30), FLEXCOMM7_IRQ is IRQ 21 */
        CHECK_EQ((unsigned long)LINP_PART_FC_GATE_BIT(n), 11UL + n);                     /* AHBCLKCTRL1 and PRESETCTRL1: FC0 at bit 11 ... FC7 at bit 18 */
    }
    for (n = 0U; n < 5U; n++)
    {
        CHECK_EQ((unsigned long)LINP_PART_CT_BASE((int)n), ctbase[n]);
        CHECK_EQ((unsigned long)LINP_PART_CT_IRQ((int)n), ctirq[n]);
        CHECK_EQ((unsigned long)LINP_PART_CT_GATE_BIT((int)n), ctgate_bit[n]);
        CHECK_EQ((unsigned long)LINP_PART_CT_GATE_SET((int)n), (n <= 2U) ? 0x224UL : 0x228UL);
    }
    CHECK_EQ((unsigned long)LINP_PART_FC_MAX_HZ, 48000000UL);
    CHECK_EQ((unsigned long)LINP_PART_NFC, 8UL);
    CHECK_EQ((unsigned long)LINP_NVIC_PRIO_BITS, 3UL);
    return 0;
}

static int fc_register_constants_match_the_manual(void)
{
    static const struct { const char *name; unsigned long got; unsigned long want; } k[] = {
        { "CFG", LINP_FC_CFG, 0x000UL }, { "CTL", LINP_FC_CTL, 0x004UL }, { "STAT", LINP_FC_STAT, 0x008UL }, { "INTENSET", LINP_FC_INTENSET, 0x00CUL },
        { "INTENCLR", LINP_FC_INTENCLR, 0x010UL }, { "BRG", LINP_FC_BRG, 0x020UL }, { "INTSTAT", LINP_FC_INTSTAT, 0x024UL }, { "OSR", LINP_FC_OSR, 0x028UL },
        { "FIFOCFG", LINP_FC_FIFOCFG, 0xE00UL }, { "FIFOSTAT", LINP_FC_FIFOSTAT, 0xE04UL }, { "FIFOTRIG", LINP_FC_FIFOTRIG, 0xE08UL },
        { "FIFOINTENSET", LINP_FC_FIFOINTENSET, 0xE10UL }, { "FIFOINTENCLR", LINP_FC_FIFOINTENCLR, 0xE14UL }, { "FIFOINTSTAT", LINP_FC_FIFOINTSTAT, 0xE18UL },
        { "FIFOWR", LINP_FC_FIFOWR, 0xE20UL }, { "FIFORD", LINP_FC_FIFORD, 0xE30UL }, { "FIFORDNOPOP", LINP_FC_FIFORDNOPOP, 0xE40UL }, { "FIFOSIZE", LINP_FC_FIFOSIZE, 0xE48UL },
        { "PSELID", LINP_FC_PSELID, 0xFF8UL }, { "PID", LINP_FC_PID, 0xFFCUL }, { "PSELID.PERSEL USART", LINP_PSELID_USART, 0x1UL },
        { "CFG.ENABLE", LINP_CFG_ENABLE, 0x1UL }, { "CFG.DATALEN 8 bits", LINP_CFG_DATALEN_8, 0x4UL }, { "CFG.LINMODE", LINP_CFG_LINMODE, 0x100UL }, { "CFG.LOOP", LINP_CFG_LOOP, 0x8000UL },
        { "CTL.TXBRKEN", LINP_CTL_TXBRKEN, 0x2UL }, { "CTL.TXDIS", LINP_CTL_TXDIS, 0x40UL },
        { "STAT.RXIDLE", LINP_STAT_RXIDLE, 0x2UL }, { "STAT.TXIDLE", LINP_STAT_TXIDLE, 0x8UL }, { "STAT.DELTACTS", LINP_STAT_DELTACTS, 0x20UL }, { "STAT.TXDISSTAT", LINP_STAT_TXDISSTAT, 0x40UL },
        { "STAT.RXBRK", LINP_STAT_RXBRK, 0x400UL }, { "STAT.DELTARXBRK", LINP_STAT_DELTARXBRK, 0x800UL }, { "STAT.START", LINP_STAT_START, 0x1000UL },
        { "STAT.FRAMERRINT", LINP_STAT_FRAMERRINT, 0x2000UL }, { "STAT.PARITYERRINT", LINP_STAT_PARITYERRINT, 0x4000UL }, { "STAT.RXNOISEINT", LINP_STAT_RXNOISEINT, 0x8000UL }, { "STAT.ABERR", LINP_STAT_ABERR, 0x10000UL },
        { "INTENSET.DELTARXBRKEN", LINP_INTEN_DELTARXBRK, 0x800UL }, { "OSR 16 clocks", LINP_OSR_16, 0xFUL },
        { "FIFOCFG.ENABLETX", LINP_FIFOCFG_ENABLETX, 0x1UL }, { "FIFOCFG.ENABLERX", LINP_FIFOCFG_ENABLERX, 0x2UL }, { "FIFOCFG.EMPTYTX", LINP_FIFOCFG_EMPTYTX, 0x10000UL }, { "FIFOCFG.EMPTYRX", LINP_FIFOCFG_EMPTYRX, 0x20000UL },
        { "FIFOSTAT.TXERR", LINP_FIFOSTAT_TXERR, 0x1UL }, { "FIFOSTAT.RXERR", LINP_FIFOSTAT_RXERR, 0x2UL }, { "FIFOSTAT.TXEMPTY", LINP_FIFOSTAT_TXEMPTY, 0x10UL }, { "FIFOSTAT.TXNOTFULL", LINP_FIFOSTAT_TXNOTFULL, 0x20UL },
        { "FIFOSTAT.RXNOTEMPTY", LINP_FIFOSTAT_RXNOTEMPTY, 0x40UL }, { "FIFOSTAT.RXFULL", LINP_FIFOSTAT_RXFULL, 0x80UL }, { "FIFOTRIG.RXLVLENA", LINP_FIFOTRIG_RXLVLENA, 0x2UL },
        { "FIFOINT.TXERR", LINP_FIFOINT_TXERR, 0x1UL }, { "FIFOINT.RXERR", LINP_FIFOINT_RXERR, 0x2UL }, { "FIFOINT.TXLVL", LINP_FIFOINT_TXLVL, 0x4UL }, { "FIFOINT.RXLVL", LINP_FIFOINT_RXLVL, 0x8UL },
        { "FIFORD.FRAMERR", LINP_FIFORD_FRAMERR, 0x2000UL }, { "FIFORD.PARITYERR", LINP_FIFORD_PARITYERR, 0x4000UL }, { "FIFORD.RXNOISE", LINP_FIFORD_RXNOISE, 0x8000UL },
        { "SYSCON base", LINP_SYSCON_BASE, 0x40000000UL }, { "PRESETCTRL1", LINP_SYSCON_PRESETCTRL1, 0x104UL }, { "PRESETCTRLSET1", LINP_SYSCON_PRESETCTRLSET1, 0x124UL },
        { "PRESETCTRLCLR1", LINP_SYSCON_PRESETCTRLCLR1, 0x144UL }, { "AHBCLKCTRL1", LINP_SYSCON_AHBCLKCTRL1, 0x204UL }, { "AHBCLKCTRL2", LINP_SYSCON_AHBCLKCTRL2, 0x208UL },
        { "AHBCLKCTRLSET1", LINP_SYSCON_AHBCLKCTRLSET1, 0x224UL }, { "AHBCLKCTRLSET2", LINP_SYSCON_AHBCLKCTRLSET2, 0x228UL }, { "AHBCLKCTRLCLR1", LINP_SYSCON_AHBCLKCTRLCLR1, 0x244UL },
        { "AHBCLKCTRLCLR2", LINP_SYSCON_AHBCLKCTRLCLR2, 0x248UL }, { "CTIMERCLKSEL0", LINP_SYSCON_CTIMERCLKSEL0, 0x26CUL }, { "FCCLKSEL0", LINP_SYSCON_FCCLKSEL0, 0x2B0UL },
        { "CTIMER0CLKDIV", LINP_SYSCON_CTIMER0CLKDIV, 0x3D0UL }, { "CLKUNLOCK", LINP_SYSCON_CLKUNLOCK, 0x3FCUL }, { "FLEXCOMM0CLKDIV", LINP_SYSCON_FLEXCOMM0CLKDIV, 0x850UL },
        { "CLKDIV.DIV", LINP_CLKDIV_DIV, 0xFFUL }, { "CLKDIV.RESET", LINP_CLKDIV_RESET, 0x20000000UL }, { "CLKDIV.HALT", LINP_CLKDIV_HALT, 0x40000000UL }, { "CLKDIV.UNSTABLE", LINP_CLKDIV_UNSTABLE, 0x80000000UL },
        { "CT.IR", LINP_CT_IR, 0x00UL }, { "CT.TCR", LINP_CT_TCR, 0x04UL }, { "CT.TC", LINP_CT_TC, 0x08UL }, { "CT.PR", LINP_CT_PR, 0x0CUL }, { "CT.PC", LINP_CT_PC, 0x10UL },
        { "CT.MCR", LINP_CT_MCR, 0x14UL }, { "CT.MR0", LINP_CT_MR0, 0x18UL }, { "TCR.CEN", LINP_TCR_CEN, 0x1UL }, { "TCR.CRST", LINP_TCR_CRST, 0x2UL },
        { "IOCON base", LINP_IOCON_BASE, 0x40001000UL }, { "IOCON PIO0_2", LINP_IOCON_PIO(0, 2) - LINP_IOCON_BASE, 0x08UL }, { "IOCON PIO1_20", LINP_IOCON_PIO(1, 20) - LINP_IOCON_BASE, 0xD0UL },
        { "IOCON PIO1_29", LINP_IOCON_PIO(1, 29) - LINP_IOCON_BASE, 0xF4UL }, { "IOCON.MODE pull-down", LINP_IOCON_MODE_PULLDOWN, 0x10UL }, { "IOCON.MODE pull-up", LINP_IOCON_MODE_PULLUP, 0x20UL },
        { "IOCON.DIGIMODE", LINP_IOCON_DIGIMODE, 0x100UL }, { "IOCON.OD", LINP_IOCON_OD, 0x200UL },
        { "NVIC ISER0", LINP_NVIC_ISER0, 0xE000E100UL }, { "NVIC ICER0", LINP_NVIC_ICER0, 0xE000E180UL }, { "NVIC ICPR0", LINP_NVIC_ICPR0, 0xE000E280UL }, { "NVIC IPR0", LINP_NVIC_IPR0, 0xE000E400UL },
    };
    unsigned i;

    for (i = 0U; i < sizeof(k) / sizeof(k[0]); i++)
    {
        if (k[i].got != k[i].want)
        {
            printf("  %s: the port has 0x%lX, the manual 0x%lX\n", k[i].name, k[i].got, k[i].want);
        }
        CHECK_EQ(k[i].got, k[i].want);
    }
    CHECK_EQ((unsigned long)LINP_IR_MR(2), 0x4UL);
    CHECK_EQ((unsigned long)LINP_MCR_I(0), 0x1UL);
    CHECK_EQ((unsigned long)LINP_MCR_I(1), 0x8UL);                                      /* MRnI at bit 3 n */
    CHECK_EQ((unsigned long)LINP_MCR_I(3), 0x200UL);
    return 0;
}

/* The engine's three virtual registers keep the S12 SCI's names and numbers (the shared sources read them); typed from RM chapter 20 of the S12 manuals, which the shared sources were written from. */
static int virtual_view_constants_are_the_engines(void)
{
    CHECK_EQ((unsigned long)LINP_SCI_ASR1, 0x00UL);
    CHECK_EQ((unsigned long)LINP_SCI_SR1, 0x04UL);
    CHECK_EQ((unsigned long)LINP_SCI_DRL, 0x07UL);
    CHECK_EQ((unsigned long)LINP_SR1_RDRF, 0x20UL);
    CHECK_EQ((unsigned long)LINP_SR1_OR, 0x08UL);
    CHECK_EQ((unsigned long)LINP_SR1_NF, 0x04UL);
    CHECK_EQ((unsigned long)LINP_SR1_FE, 0x02UL);
    CHECK_EQ((unsigned long)LINP_ASR1_RXEDGIF, 0x80UL);
    CHECK_EQ((unsigned long)LINP_ASR1_BERRIF, 0x02UL);
    CHECK_EQ((unsigned long)LINP_ASR1_BKDIF, 0x01UL);
    return 0;
}

/* ---- the registers after init, the clocks, the NVIC ---------------------------------------------------------------------------------------------------------------------- */
/* the divisor for a function clock, from the rule of DESIGN.md 5.8 typed again here (16 clocks per bit at 19200 bit/s, rounded to the nearest), for the clocks the tests build for */
static unsigned long fc_divisor_for(unsigned long hz)
{
    CHECK(hz == 12000000UL || hz == 24000000UL || hz == 48000000UL);
    return (hz == 12000000UL) ? 39UL : ((hz == 24000000UL) ? 78UL : 156UL);
}

static int fc_registers_after_init(void)
{
    /* DESIGN.md 5.8: ENABLE, LIN mode, 8 data bits; 16 clocks per bit; BRGVAL = sbr - 1 (38 at 12 MHz: 19230.8 bit/s); both FIFOs on with a trigger at one entry; only the break change in
       INTENSET and only the receive level and error in FIFOINTENSET: transmission is echo-driven, nothing else raises an interrupt. */
    unsigned long sbr = fc_divisor_for(LINP_FC_HZ);

    setup();
    vb_run_for_us(MS(1));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CFG), (unsigned long)(LINP_CFG_LINMODE | LINP_CFG_DATALEN_8 | LINP_CFG_ENABLE));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_OSR), 0xFUL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_BRG), sbr - 1UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SBR), sbr);
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_BRG), sbr - 1UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_FIFOCFG), (unsigned long)(LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_FIFOTRIG), (unsigned long)LINP_FIFOTRIG_RXLVLENA);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_INTENSET), (unsigned long)LINP_INTEN_DELTARXBRK);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_FIFOINTENSET), (unsigned long)(LINP_FIFOINT_RXLVL | LINP_FIFOINT_RXERR));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CTL) & (unsigned long)LINP_CTL_TXDIS, 0UL);        /* the transmitter is free */
    CHECK_EQ(sim_fc_peek(HW1, LINP_FC_PSELID) & 7UL, (unsigned long)LINP_PSELID_USART);
    return 0;
}

static int the_clocks_are_programmed(void)
{
    /* The function clock of each module: FCCLKSEL as the build names it (the 12 MHz FRO by default), divider with HALT cleared (it resets halted), the module's bus clock gate on and its reset released;
       the tick CTIMER: source selected, divider released, gate on, prescaler as the counter's rate needs. CLKUNLOCK is back as the application left it (0). The CTIMER's register numbers are typed from
       the manual (RM 8.5.1.26 to .30 select, 8.5.1.63 divider, 8.5.1.19 and .20 gates), whichever CTIMER the build counts on. */
    static const unsigned long ct_sel[5] = { 0x26CUL, 0x270UL, 0x274UL, 0x278UL, 0x27CUL };
    static const unsigned long ct_div[5] = { 0x3D0UL, 0x3D4UL, 0x3D8UL, 0x3DCUL, 0x3E0UL };
    static const unsigned long ct_gate_reg[5] = { 0x204UL, 0x204UL, 0x204UL, 0x208UL, 0x208UL };
    static const unsigned long ct_gate_bit[5] = { 26UL, 27UL, 22UL, 21UL, 22UL };
    unsigned hw;
    unsigned n = (unsigned)LINP_TICK_CTIMER;
    unsigned long tc_pr = (LINP_CTIMER_HZ >= 24000000UL) ? ((LINP_CTIMER_HZ / 24000000UL) - 1UL) : 0UL;

    setup();
    vb_run_for_us(MS(1));
    for (hw = HW1; hw <= HW0; hw++)          /* the bench pair's two slots (hardware 1 and 2): the third slot is not initialised, so its module is left alone */
    {
        unsigned fc = FC_OF(hw);

        CHECK_EQ(sim_syscon_peek(0x2B0UL + 4UL * fc) & 7UL, (unsigned long)LINP_FC_CLKSEL);
        CHECK_EQ(sim_syscon_peek(0x850UL + 4UL * fc) & 0x40000000UL, 0UL);                 /* not halted */
        CHECK_EQ(sim_syscon_peek(0x850UL + 4UL * fc) & 0xFFUL, (unsigned long)LINP_FC_CLKDIV);
        CHECK_EQ((sim_syscon_peek(0x204UL) >> (11U + fc)) & 1UL, 1UL);                     /* the gate is on */
        CHECK_EQ((sim_syscon_peek(0x104UL) >> (11U + fc)) & 1UL, 0UL);                     /* out of reset */
    }
    CHECK_EQ(sim_syscon_peek(0x3FCUL), 0UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->clk_fail + linp_fc_diag((linp_u8)HW1)->clk_fail, 0UL);       /* every divider read back as written */
    CHECK_EQ(sim_syscon_peek(ct_sel[n]) & 7UL, (unsigned long)LINP_CTIMER_CLKSEL);
    CHECK_EQ(sim_syscon_peek(ct_div[n]) & 0x40000000UL, 0UL);
    CHECK_EQ(sim_syscon_peek(ct_div[n]) & 0xFFUL, (unsigned long)LINP_CTIMER_CLKDIV);
    CHECK_EQ((sim_syscon_peek(ct_gate_reg[n]) >> ct_gate_bit[n]) & 1UL, 1UL);              /* the CTIMER's gate */
    CHECK_EQ(sim_ctimer_peek(0x0CUL), tc_pr);                                              /* PR */
    CHECK_EQ(sim_ctimer_peek(0x04UL) & 1UL, 1UL);                                          /* counting */
    CHECK_EQ(sim_ctimer_peek(0x14UL) & 1UL, 1UL);                                          /* MR0 interrupt */
    return 0;
}

static int interrupts_are_programmed(void)
{
    /* Each LIN slot's module interrupt and the tick CTIMER's are enabled at the build's NVIC priority and nothing else is touched (the model's priorities start at zero and an enable at off). */
    unsigned hw;
    unsigned irq;
    unsigned prio_of_others = 0U;

    setup();
    vb_run_for_us(MS(1));
    for (hw = HW1; hw <= HW0; hw++)
    {
        CHECK(sim_nvic_enabled(IRQ_OF(hw)) != 0);
        CHECK_EQ(sim_nvic_prio(IRQ_OF(hw)), (unsigned long)LINP_NVIC_PRIO);
    }
    CHECK(sim_nvic_enabled((unsigned)LINP_CT_IRQ) != 0);
    CHECK_EQ(sim_nvic_prio((unsigned)LINP_CT_IRQ), (unsigned long)LINP_NVIC_PRIO);
    for (irq = 0U; irq < 64U; irq++)
    {
        if ((irq != IRQ_OF(HW0)) && (irq != IRQ_OF(HW1)) && (irq != (unsigned)LINP_CT_IRQ))
        {
            CHECK(!sim_nvic_enabled(irq));
            prio_of_others += sim_nvic_prio(irq);
        }
    }
    CHECK_EQ((unsigned long)prio_of_others, 0UL);                                          /* no other interrupt's priority was written */
    CHECK_EQ(diag(HW1).xgprio, (unsigned long)LINP_NVIC_PRIO);                             /* the diagnostics report the slot's priority as the hardware has it */
    return 0;
}

static int pins_are_set_before_the_flexcomm_is_touched(void)
{
    /* the board's pin hook runs at every LIN_DRV_Init of a slot, before anything of the module is touched (the model stops the run if a Flexcomm is accessed first) */
    setup();
    vb_run_for_us(MS(1));
    CHECK_EQ(sim_board_pin_calls(HW0), 1UL);
    CHECK_EQ(sim_board_pin_calls(HW1), 1UL);
    CHECK_EQ(sim_bus_faults(), 0UL);
    return 0;
}

static int diag_part(void)
{
    linp_diag_t d0;
    linp_diag_t d1;
    linp_diag_t dx;
    linp_trace_t t;

    setup();
    start_normal();
    vb_run_for_us(MS(250));
    d0 = diag(HW0);
    d1 = diag(HW1);
    CHECK_EQ(d0.enabled, 1UL);
    CHECK(d0.mode >= LINP_M_IDLE && d0.mode <= LINP_M_TX);
    CHECK_EQ(d0.xgprio, (unsigned long)LINP_NVIC_PRIO);
    CHECK_EQ(d0.xgie, 1UL);
    CHECK_EQ(d0.shared_even, 1UL);
    CHECK(d0.xg.brk >= 20U);
    CHECK(d0.xg.tx_ok >= 8U);
    CHECK(d0.xg.rx_ok >= 8U);
    CHECK_EQ(d0.xg.fe + d0.xg.ovr + d0.xg.nf + d0.xg.csum + d0.xg.rdbk + d0.xg.berr + d0.xg.hdr + d0.xg.evdrop, 0UL);   /* a clean run counts nothing */
    CHECK_EQ(d1.xg.fe + d1.xg.ovr + d1.xg.nf + d1.xg.csum + d1.xg.rdbk + d1.xg.berr + d1.xg.hdr + d1.xg.evdrop, 0UL);
    CHECK_EQ(d0.tick_lost + d0.tick_merged + d1.tick_lost + d1.tick_merged, 0UL);
    printf("  after 250 ms: tick %u merged %u lost %u replayed %u\n", (unsigned)d0.tick, (unsigned)d0.tick_merged, (unsigned)d0.tick_lost, (unsigned)d0.tick_replayed);
    CHECK(d0.tick >= 490U && d0.tick <= 501U);                           /* 250 ms of 500 us ticks */
    CHECK(d0.xg.dec_n >= 20U);
    CHECK_EQ(LINP_DiagGet(5U, &dx), 1UL);
    CHECK_EQ(dx.enabled, 0UL);
    CHECK(LINP_DiagTrace(1U, 0U, &t) >= 30U);                            /* the CPU side's trace ring has what the core was told */
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_late + linp_fc_diag((linp_u8)HW1)->brk_late + linp_fc_diag((linp_u8)HW0)->wd_fire + linp_fc_diag((linp_u8)HW1)->wd_fire, 0UL);   /* the HAL's own counters: a clean run drops and fires nothing */
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->tx_drop, 0UL);
#if LINP_FC_BREAK_MODE == 0
    if (sim_config()->txbrk_reading == 0U)
    {
        CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_clr, 0UL);               /* the reading the mode is made for never needs the backstop */
    }
#endif
    return 0;
}

/* ---- the tick ------------------------------------------------------------------------------------------------------------------------------------------------------------ */
static int the_tick_period_is_what_the_registers_say(void)
{
    /* The tick is MR0 of the CTIMER, moved on by LINP_TC_PER_TICK counts from its own last value, the counter free-running (no reset on match), the interrupt on MR0 only. The counter counts at
       24 MHz when the timer's clock allows and at 12 MHz when it is that: 500 us is 12000 or 6000 counts, typed here. 500 us, to the count: the registers are read back from the model. */
    linp_diag_t d;
    uint32_t mr0;
    uint32_t tc;
    unsigned long rate = (LINP_CTIMER_HZ >= 24000000UL) ? 24000000UL : 12000000UL;
    unsigned long per_tick = rate / 2000UL;

    setup();
    vb_run_for_us(MS(1));
    CHECK_EQ(sim_ctimer_peek(0x14UL), 1UL);                                              /* MCR: MR0I only: no reset, no stop, no other match */
    CHECK_EQ(sim_ctimer_peek(0x04UL), 1UL);                                              /* TCR: counting */
    CHECK_EQ(sim_tick_timer_hz(), rate);
    vb_run_for_us(MS(100));
    d = diag(HW1);
    CHECK(d.tick >= 199U && d.tick <= 203U);                                             /* 101 ms of 500 us ticks */
    mr0 = sim_ctimer_peek(0x18UL);
    tc = sim_ctimer_peek(0x08UL);
    printf("  after 101 ms: tick %u, TC %lu, MR0 %lu (MR0 - TC = %lu)\n", (unsigned)d.tick, (unsigned long)tc, (unsigned long)mr0, (unsigned long)(uint32_t)(mr0 - tc));
    CHECK((uint32_t)(mr0 - tc) <= per_tick);                                             /* the next match is at most one period ahead */
    CHECK(tc > 101UL * (rate / 1000UL) - rate / 1000UL && tc < 101UL * (rate / 1000UL) + 4UL * (rate / 1000UL));   /* 101 ms of counts, within the 1 ms of start-up and a few ticks */
    return 0;
}

static int a_held_off_tick_is_counted_and_the_rate_comes_back(void)
{
    /* A 1.2 ms pass at the core's own priority holds the tick interrupt off for two periods. The CTIMER cannot raise two interrupts for one match register: the port moves MR0 on by whole periods
       (one and at most five more; past that, one period after the counter) so the next match is not a counter wrap away, and the engine's counter, which compares time stamps, counts the periods that are gone as merged (tick_merged, part of
       tick_lost: the core's timeouts ran slow by that many; DESIGN.md 5.6). (The engine's lateness detector works on the 16-bit counter: a pass of 1.36 ms or more aliases and is not counted.) */
    linp_diag_t d;
    unsigned long t0;
    unsigned long dt;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    sim_cpu_busy_until(vb_now_ns() + 1200000ULL);
    vb_run_for_us(MS(100));
    d = diag(HW1);
    printf("  after the hold-off: tick %u merged %u lost %u replayed %u\n", (unsigned)d.tick, (unsigned)d.tick_merged, (unsigned)d.tick_lost, (unsigned)d.tick_replayed);
    CHECK(d.tick_merged >= 1UL);
    CHECK_EQ(d.tick_lost, (unsigned long)d.tick_merged);
    t0 = d.tick;
    vb_run_for_us(MS(100));
    dt = (unsigned long)(diag(HW1).tick - t0);
    CHECK(dt >= 199UL && dt <= 201UL);                                                   /* 2000 ticks a second again */
    return 0;
}

/* The tick routine held off for `periods2` half periods from the instant of a match (PRIMASK, or code above the LIN priority): returns 0 and the ticks counted from just before the routine
   runs to 0.4 ms and to 0.7 ms after it, and MR0 less the match it was held off from. */
static int tick_held_off_from_a_match(unsigned periods2, unsigned long *n04, unsigned long *n07, uint32_t *mr_moved)
{
    uint32_t m;
    vb_time_t at;
    vb_time_t end;
    unsigned long t0;

    setup();
    start_normal();
    vb_run_for_us(MS(20) + 130UL);                                                       /* off the grid of the ticks: the last match is served */
    m = sim_ctimer_peek(0x18UL);                                                         /* the next match */
    at = sim_ctimer_time_of_count(m);
    CHECK(at > vb_now_ns());
    end = at + ((vb_time_t)periods2 * (vb_time_t)LINP_TICK_US * 1000ULL) / 2ULL;
    sim_cpu_busy_until(end);
    vb_run_for_us((unsigned long)((end - vb_now_ns()) / 1000ULL) - 50UL);                /* to 50 us before the routine can run: it has not run since the match */
    t0 = diag(HW1).tick;
    vb_run_for_us(450UL);
    *n04 = (unsigned long)diag(HW1).tick - t0;
    *mr_moved = (uint32_t)(sim_ctimer_peek(0x18UL) - m);
    vb_run_for_us(300UL);
    *n07 = (unsigned long)diag(HW1).tick - t0;
    printf("  held off %u.%u periods from a match: %lu tick(s) by 0.4 ms after, %lu by 0.7 ms; MR0 moved %lu counts (%lu periods and %lu counts), MR0 - TC = %ld\n", periods2 / 2U,
           (periods2 % 2U) * 5U, *n04, *n07, (unsigned long)*mr_moved, (unsigned long)(*mr_moved / (uint32_t)LINP_TC_PER_TICK), (unsigned long)(*mr_moved % (uint32_t)LINP_TC_PER_TICK),
           (long)(int32_t)(sim_ctimer_peek(0x18UL) - sim_ctimer_peek(0x08UL)));
    return 0;
}

static int a_tick_held_off_past_the_catch_up_bound_comes_back_one_period_later(void)
{
    /* DESIGN.md 5.6: the acknowledgement moves MR0 on by whole periods, one and at most five more; a routine that runs six periods or more after its match still finds the compare behind the
       counter, and a compare left there would match only a 32-bit counter wrap later (179 s at 24 MHz, 71.6 min at 1 MHz): no tick, no echo watchdog, no core timeouts until then. Past the
       bound the port sets the compare one period after the counter. Held off 6.5 periods from a match: one tick when the routine runs, the next one a period later, and the rate is back. */
    unsigned long n04;
    unsigned long n07;
    unsigned long t0;
    unsigned long dt;
    uint32_t moved;

    CHECK_EQ(tick_held_off_from_a_match(13U, &n04, &n07, &moved), 0);
    CHECK_EQ(n04, 1UL);                                                                  /* the routine that was held off, and nothing else yet */
    CHECK_EQ(n07, 2UL);                                                                  /* the next tick a period after it, not a counter wrap */
    CHECK((int32_t)(sim_ctimer_peek(0x18UL) - sim_ctimer_peek(0x08UL)) > 0);              /* the compare is ahead of the counter */
    CHECK((uint32_t)(sim_ctimer_peek(0x18UL) - sim_ctimer_peek(0x08UL)) <= (uint32_t)LINP_TC_PER_TICK);
    t0 = diag(HW1).tick;
    vb_run_for_us(MS(100));
    dt = (unsigned long)(diag(HW1).tick - t0);
    CHECK(dt >= 199UL && dt <= 201UL);                                                   /* 2000 ticks a second again */
    return 0;
}

static int a_tick_held_off_within_the_catch_up_bound_keeps_its_place(void)
{
    /* The control of the case above: held off 2.5 periods from a match, the compare moves on by whole periods from its own last value (three of them), so the tick keeps its place on the
       grid and the next one comes at the grid's next point, half a period after the routine ran. A port that always set the compare from the counter would fail this. */
    unsigned long n04;
    unsigned long n07;
    uint32_t moved;

    CHECK_EQ(tick_held_off_from_a_match(5U, &n04, &n07, &moved), 0);
    CHECK_EQ(n04, 2UL);                                                                  /* the routine that was held off, then the grid's next point 0.25 ms later */
    CHECK_EQ(n07, 2UL);                                                                  /* and the one after that is 0.75 ms after the routine */
    CHECK_EQ((unsigned long)moved, 4UL * (unsigned long)LINP_TC_PER_TICK);                /* whole periods from the match it was held off from: three by the routine, one by the next tick */
    return 0;
}

static int the_timer_rate_that_is_not_500_us_is_visible(void)
{
    /* Bring-up failure: a tick source slower than configured makes the responder sleep late; the tick counter in the diagnostics shows it. Same scenario as the XGATE port's wrong_timer_period,
       with the model's counter rate scaled instead of a PIT's period. */
    return wrong_timer_period();
}

/* ---- where the engine and the core run ------------------------------------------------------------------------------------------------------------------------------ */
static int callbacks_run_in_the_expected_interrupts(void)
{
    /* DESIGN.md section 3: the interrupt that ran the engine hands the core its events at once, in the same interrupt, and the tick interrupt runs the core's timeout service; no event reaches the
       core outside an interrupt. */
    unsigned long in_fc;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    CHECK(asleep(LI1));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(10));
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(200));
    in_fc = sim_events_in_isr(0) + sim_events_in_isr(1) + sim_events_in_isr(2);
    CHECK_EQ(sim_events_in_isr(-1), 0UL);
    CHECK(in_fc > 50UL);
    return 0;
}

static int init_from_sleep_fc(void)
{
    /* An application calls l_ifc_init on a node that went to sleep and expects it idle with the USART enabled again (on the bench a slept node stayed deaf to every header). The XGATE port's
       scenario init_from_sleep, with the registers of the FLEXCOMM instead of the S12's SCICR2. */
    unsigned long rx;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    CHECK(asleep(LI1));
    vb_run_for_us(MS(30));
    CHECK(l_ifc_init(LI1) == 0);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(130));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CFG), (unsigned long)(LINP_CFG_LINMODE | LINP_CFG_DATALEN_8 | LINP_CFG_ENABLE));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_FIFOINTENSET), (unsigned long)(LINP_FIFOINT_RXLVL | LINP_FIFOINT_RXERR));
    return 0;
}

static int break_length_fc(void)
{
    /* The profile's receive-side limits (LP-2.3, T:break_detect_threshold): a dominant stretch of 9.3 bit times or less is never a break (9 bits are the byte 0x00: no header, the commander's own
       read-back of it fails), one of 13 to 26.6 is always one; between 11 and 12.9 "to be documented". FLEXCOMM LIN mode flags a break at 11 bit times (RM 41.3.2.5, DESIGN.md O-1): 11, 12 and 13
       are breaks; 10 is documented as NOT one here (the XGATE port's break_length takes 10: the S12 SCI's detector). The bench sets the break of every node, the port's own included. */
    unsigned long rx;
    unsigned bits;

    setup();
    vb_set_break_bits(9U);
    start_normal();
    vb_run_for_us(MS(150));
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW0, LIN_RECV_BREAK_FIELD_OK), 0UL);
    CHECK(count_of(HW0, LIN_READBACK_ERROR) >= 5UL);
    vb_set_break_bits(10U);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(150));
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), rx);                             /* 10 bit times: not a break to the LIN-mode detector (threshold 11) */
    for (bits = 11U; bits <= 14U; bits++)
    {
        vb_set_break_bits(bits);
        rx = count_of(HW1, LIN_RX_COMPLETED);
        vb_run_for_us(MS(150));
        CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);                       /* 11 or more: a break, the frames flow */
    }
    return 0;
}

static int the_engine_is_never_entered_from_a_preemptible_context(void)
{
    /* The engine is entered by an interrupt at the core's NVIC priority or by the command producer inside its critical section (PRIMASK set): nothing else. The model stops the run if it is
       entered from any other context; the count is the report. */
    setup();
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(30));
    CHECK(l_ifc_init(LI1) == 0);
    CHECK(LIN_DRV_GoToSleepMode(HW1) == 0);
    CHECK(LIN_DRV_GotoIdleState(HW1) == 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(sim_engine_entries_unmasked(), 0UL);
    CHECK(sim_ownership_checks() > 100UL);
    return 0;
}

static unsigned long cs_points;
static unsigned long cs_violations;

static unsigned long all_isr_runs(void)
{
    return sim_cpu_isr_runs(0U) + sim_cpu_isr_runs(1U) + sim_cpu_isr_runs(2U) + sim_cpu_isr_runs(SIM_CH_TICK);
}

static void tp_interrupts_now(unsigned n)
{
    unsigned long before = all_isr_runs();

    (void)n;
    cs_points++;
    sim_irq_now();                          /* the interrupts that are requested are taken now if the CPU would take them: inside a critical section or an interrupt it does not */
    if (all_isr_runs() != before)
    {
        cs_violations++;
    }
}

static int an_interrupt_never_enters_a_critical_section(void)
{
    /* DESIGN.md section 4: the producer of a ring and the engine's command entry run with PRIMASK set; at every test point of the CPU side the model offers every pending interrupt to the CPU, and
       none starts. The run is the same as without the offers. */
    unsigned long frames;
    unsigned long rx;

    setup();
    sim_set_testpoint(tp_interrupts_now);
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    CHECK(asleep(LI1));
    CHECK(asleep(LI0));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(10));
    l_sch_set(LI0, LI0_Normal, 0U);
    frames = vb_frame_count(0U);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(200));
    CHECK(vb_frame_count(0U) > frames + 6UL);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    CHECK_EQ(diag(HW0).xg.fe + diag(HW0).xg.csum + diag(HW0).xg.rdbk + diag(HW1).xg.fe + diag(HW1).xg.csum + diag(HW1).xg.rdbk, 0UL);
    CHECK(cs_points > 200UL);
    CHECK_EQ(cs_violations, 0UL);
    return 0;
}

static void unroute_responder_vector(void)
{
    sim_unroute(chan_of(HW1));
}

static int a_vector_the_table_does_not_name_is_a_deaf_interface(void)
{
    /* Bring-up failure ("no frames at all"): the application's vector table does not name the port's routine for the Flexcomm, so its interrupt goes to the default handler and the engine never
       runs. The commander side works; the responder never hears anything. The models count the request that found no routine. */
    setup_with(unroute_responder_vector);
    start_normal();
    vb_run_for_us(MS(150));
    CHECK_EQ(sim_cpu_isr_runs(chan_of(HW1)), 0UL);
    CHECK(sim_cpu_vector_hits(chan_of(HW1)) > 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    CHECK(sim_cpu_isr_runs(chan_of(HW0)) > 20UL);
    return 0;
}

/* ---- the receive FIFO against hold-offs (DESIGN.md 5.5) ----------------------------------------------------------------------------------------------------------------- */
/* run until the commander's next break has begun (polled every 100 us) and return the instant it began */
static vb_time_t run_to_the_next_break(void)
{
    unsigned long n = vb_frame_count(0U);
    unsigned guard = 0U;

    while ((vb_frame_count(0U) == n) && (guard < 600U))
    {
        vb_run_for_us(100UL);
        guard++;
    }
    CHECK(guard < 600U);
    return vb_frame(0U, vb_frame_count(0U) - 1UL)->break_start_ns;
}

static int the_fifo_rides_out_a_tick_pass(void)
{
    /* The receive FIFO holds 16 entries, so the interrupt can wait: a pass of the application's code at the core's own priority that keeps every LIN interrupt off for a tick pass's length (1.1 ms,
       two byte times and a bit) loses nothing, at any phase of a frame: twelve hold-offs, from 0.8 ms to 6.5 ms after the start of a break, so they fall in the sync byte, the PID and the
       response. The FIFO of one of the nodes has held more than one entry by the end (the hold-offs were felt) and the traffic goes on. */
    unsigned phase;
    unsigned long rx;
    unsigned long frames;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    frames = vb_frame_count(0U);
    for (phase = 0U; phase < 12U; phase++)
    {
        vb_time_t t0 = run_to_the_next_break();
        vb_time_t at = t0 + 800000ULL + 518000ULL * (vb_time_t)phase;

        if (at > vb_now_ns())
        {
            vb_run_for_us((unsigned long)((at - vb_now_ns()) / 1000ULL));
        }
        sim_cpu_busy_until(vb_now_ns() + 1100000ULL);
        vb_run_for_us(MS(3));
    }
    vb_run_for_us(MS(60));
    printf("  deepest FIFO: %lu and %lu entries; %lu frames\n", sim_fc_rxfifo_max(HW0), sim_fc_rxfifo_max(HW1), vb_frame_count(0U) - frames);
    CHECK_EQ(sim_sci_lost_bytes(HW0) + sim_sci_lost_bytes(HW1), 0UL);
    CHECK_EQ(diag(HW0).xg.ovr + diag(HW1).xg.ovr, 0UL);
    CHECK(sim_fc_rxfifo_max(HW0) >= 2UL || sim_fc_rxfifo_max(HW1) >= 2UL);
    CHECK(vb_frame_count(0U) > frames + 12UL);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    return 0;
}

static int a_hold_off_longer_than_the_fifo_loses_entries_and_the_link_recovers(void)
{
    /* Eleven entries fit (sync, PID, eight data bytes and the checksum of one frame): a hold-off of 14 ms that covers one frame loses nothing. A hold-off of 24 ms covers the first frame and
       five bytes of the second: the FIFO is full at 16 entries, the one that arrives is lost, the overflow flag is set, the engine counts it (OR) and the frame fails; the link is whole again when
       the interrupt is back. (The XGATE port's real_overrun, with the FIFO's depth: the S12 SCI's one-byte buffer overflows after one byte time.) */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_diag_t before;
    linp_diag_t d1;
    unsigned long ok;
    unsigned i;

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(70));
    before = diag(HW1);
    CHECK_EQ(before.xg.rx_ok, 6UL);
    CHECK_EQ(before.xg.ovr, 0UL);
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    sim_cpu_busy_until(vb_now_ns() + 14000000ULL);
    vb_run_for_us(14500UL);
    CHECK((sim_fc_peek(HW1, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) == 0UL);   /* the interrupt that waited emptied the FIFO in one go (the drain loop, not the next break's interrupt) */
    vb_run_for_us(MS(55) + 500UL);
    CHECK_EQ(sim_sci_lost_bytes(HW1), 0UL);                                 /* nothing lost: the first frame fits, the others came after */
    CHECK_EQ(diag(HW1).xg.ovr, 0UL);
    CHECK(sim_fc_rxfifo_max(HW1) >= 11UL);
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    sim_cpu_busy_until(vb_now_ns() + 24000000ULL);
    vb_run_for_us(MS(70));
    d1 = diag(HW1);
    CHECK(sim_sci_lost_bytes(HW1) > 0UL);
    CHECK(d1.xg.ovr > 0U);
    CHECK_EQ(sim_fc_rxfifo_max(HW1), 16UL);
    sim_config()->xg_latency_ns = 0ULL;
    ok = diag(HW1).xg.rx_ok;
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(70));
    CHECK_EQ(diag(HW1).xg.rx_ok, ok + 6UL);                                 /* whole again, every one */
    return 0;
}

/* ---- the order of a break and the bytes behind it (DESIGN.md 5.3) --------------------------------------------------------------------------------------------------------- */
static int the_break_order_budget(void)
{
    /* The break is flagged in the status register and the bytes behind it are in the FIFO, two things the engine reads one after the other: if the interrupt starts after the sync byte has
       arrived, the engine is given the bytes first and the break last. The first byte after the break is complete 24 bit times after the break began (13 break, 1 delimiter, 10 of the byte:
       1.25 ms): an interrupt held off for up to that long after the start of the break reports it first (and counts nothing); one held off longer is counted by the HAL (brk_late) and its header is
       lost. Parameter: the hold-off, in us after the start of the break. The next three frames are whole whatever it was. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    unsigned long hold = (unsigned long)bench_arg(0, 400L);
    unsigned long pid;
    unsigned long late;
    unsigned i;

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 10000UL, 1U, d, 8U);
    vb_run_for_us(9900UL);                                                  /* 100 us before the break */
    sim_cpu_busy_until(vb_now_ns() + (100UL + hold) * 1000ULL);
    vb_run_for_us(MS(30));
    pid = count_of(HW1, LIN_PID_OK);
    late = (unsigned long)linp_fc_diag((linp_u8)HW1)->brk_late;
    printf("  held off %lu us after the start of the break: header %s, brk_late %lu\n", hold, (pid != 0UL) ? "seen" : "lost", late);
    if (hold <= 1200UL)
    {
        CHECK_EQ(late, 0UL);
        CHECK_EQ(pid, 1UL);
    }
    else if (hold >= 1300UL)
    {
        CHECK(late >= 1UL);
        CHECK_EQ(pid, 0UL);
    }
    else
    {
        CHECK(late <= 1UL);                                                 /* the byte arrives inside this range: either, and nothing else */
    }
    for (i = 0U; i < 3U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 20000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(80));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), pid + 3UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->brk_late, late);    /* no further late break */
    return 0;
}

/* ---- the echo watchdog and a line held dominant (DESIGN.md 5.4) -------------------------------------------------------------------------------------------------------------- */
static int a_dropped_echo_is_one_bit_error_and_the_next_header_goes_out(void)
{
    /* The USART has no bit-error detector: the HAL counts the ticks since a byte was queued, and when none comes back it raises the bit error itself (BERRIF in the engine's view), releases a held
       break, empties the transmit FIFO (a byte queued behind the lost one must not leave later) and the engine abandons the header. Once, at the PID: the watchdog fires once, within three
       to four ticks of the loss, the header is a read-back error, the transmit FIFO is empty and the next header goes out. */
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };
    unsigned long rx;

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, 1UL);
    CHECK(diag(HW0).xg.berr >= 1U);
    CHECK((sim_fc_peek(HW0, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXEMPTY) != 0UL);
    CHECK_EQ(sim_fc_stray_chars(HW0), 0UL);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(100));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, 1UL);       /* once, not at every header */
    return 0;
}

static int a_line_held_dominant_holds_nothing_and_the_link_recovers(void)
{
    /* A short to ground for 40 ms in the middle of the traffic (T:line_held_dominant): no receiver sees a character, the commander's headers get no echo; the engines abandon each header at the
       echo watchdog and the HAL's waits all end (the run reaches its end: a wait without a bound would not). When the line is released the traffic is whole again. */
    unsigned long rx;
    unsigned long wd;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    CHECK(rx >= 3UL);
    sim_hold_dominant(vb_now_ns() + 5000000ULL, vb_now_ns() + 45000000ULL);
    vb_run_for_us(MS(100));
    wd = (unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire;
    CHECK(wd >= 1UL);                                                        /* the commander found no echo while the line was held */
    CHECK_EQ(sim_bus_faults(), 0UL);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(200));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 4UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, wd);        /* nothing more once the line is free */
    CHECK_EQ(diag(HW0).mode == LINP_M_OFF, 0);
    return 0;
}

/* ---- the clocks (DESIGN.md 5.1) --------------------------------------------------------------------------------------------------------------------------------------------- */
static void dividers_never_settle(void)
{
    sim_config()->clkdiv_unstable_reads = 0xFFFFU;                           /* UNSTABLE reads 1 for ever */
}

static void dividers_settle_slowly(void)
{
    sim_config()->clkdiv_unstable_reads = 40U;
}

static int a_divider_that_never_settles_holds_no_cpu(void)
{
    /* A divider whose UNSTABLE bit never falls: the HAL's wait for it is bounded (LINP_FC_CLK_WAIT reads) and it goes on; the model's clock runs regardless, so the frames flow, and the run
       reaches its end. One that settles after 40 reads is waited for. */
    unsigned long rx;

    setup_with(dividers_never_settle);
    start_normal();
    vb_run_for_us(MS(130));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) >= 3UL);
    CHECK_EQ(sim_bus_faults(), 0UL);
    setup_with(dividers_settle_slowly);
    start_normal();
    vb_run_for_us(MS(130));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    CHECK(rx >= 3UL);
    return 0;
}

static void wrong_function_clock(void)
{
    sim_config()->phys_bus_hz = (unsigned long)LINP_FC_HZ / 2UL;           /* the part's function clock is half of what the registers claim */
}

static int a_function_clock_that_is_not_the_one_programmed_is_counted(void)
{
    /* Bring-up failure: the divisor is computed for LINP_FC_HZ and the clock is half of it: 9615 bit/s, every byte arrives with a bad stop bit. The engine counts the framing errors, decodes
       nothing, and the node recovers when the clock is right (what the bench shows: the divisor against the clock). The XGATE port's wrong_clock for the FLEXCOMM's function clock. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_diag_t dg;
    unsigned long rx_ok_before;
    unsigned i;

    vb_reset();
    wrong_function_clock();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 10U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(120));
    dg = diag(HW1);
    CHECK(dg.xg.fe >= 10U);
    CHECK_EQ(dg.xg.rx_ok, 0UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    sim_config()->phys_bus_hz = 0UL;                                          /* the registers' clock is the real one again */
    CHECK(l_ifc_init(LI1) == 0);
    rx_ok_before = diag(HW1).xg.rx_ok;
    for (i = 0U; i < 5U; i++)
    {
        vb_script_frame(0U, 1000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(60));
    CHECK(diag(HW1).xg.rx_ok > rx_ok_before + 2UL);
    return 0;
}

/* ---- the break the HAL sends, in each of its two forms (DESIGN.md 5.2) ---------------------------------------------------------------------------------------------------------- */
static int the_break_the_hal_sends_is_the_buses_break(void)
{
    /* Whatever the form (LINP_FC_BREAK_MODE), a break on the bus is at least the bus's 13 bit times, never held for ever, one per header, and no character follows it before its delimiter: the
       model counts the dominant stretches that were too short to be a break (short), the dummy or sync characters that went out while the line was held (stray), and the breaks. */
    unsigned long bit = (unsigned long)vb_ext_bit_ns();
    unsigned long len;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    CHECK(sim_fc_tx_breaks(HW0) >= 20UL);
    CHECK_EQ(sim_fc_short_breaks(HW0), 0UL);
    CHECK_EQ(sim_fc_stray_chars(HW0), 0UL);
    len = (unsigned long)sim_fc_last_break_len_ns(HW0);
    printf("  the last break: %lu ns = %lu.%02lu bit times\n", len, len / bit, ((len % bit) * 100UL) / bit);
    CHECK(len >= 13UL * bit);
    CHECK(len <= 14UL * bit + bit / 2UL);                                    /* 13 bit times in LIN mode, 13.5 timed in software: neither is held beyond the backstop */
    CHECK_EQ(diag(HW0).xg.berr + diag(HW0).xg.rdbk + diag(HW0).xg.fe, 0UL);
    printf("  backstop breaks: %u\n", (unsigned)linp_fc_diag((linp_u8)HW0)->brk_clr);
#if LINP_FC_BREAK_MODE == 0
    if (sim_config()->txbrk_reading == 0U)
    {
        CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_clr, 0UL);   /* the reading the mode is made for: the receiver's report ends the break, the backstop is never needed */
    }
    else
    {
        CHECK(linp_fc_diag((linp_u8)HW0)->brk_clr >= 20U);                    /* the other reading (TXBRKEN holds the line until cleared): every break ends at the backstop, 14 bit times, and is counted */
    }
#endif
    return 0;
}


static int the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call(void)
{
    /* The engine takes one entry per round and at most six rounds per call; the FIFO holds sixteen. An interrupt that waited (a hold-off of the core's own priority) finds a whole frame's eleven
       entries and no flag but the FIFO's level: the interrupt routine calls the engine again while the module holds an entry (LINP_FC_DRAIN_MAX calls), because whether the level interrupt comes
       again by itself is not known (DESIGN.md O-3: in the reading where it comes on the edge only, nothing else would). The break was served before the hold-off began, so no break flag is
       pending that would bring the interrupt back by itself. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 5000UL, 1U, d, 8U);
    vb_run_for_us(5900UL);                                                  /* the break (flagged 0.73 ms in) has been served */
    sim_cpu_busy_until(vb_now_ns() + 6600000ULL);                           /* until 12.5 ms: the frame, 11.5 ms, is over */
    vb_run_for_us(6600UL + 200UL);
    printf("  deepest FIFO %lu entries, most calls of the engine in one interrupt %u\n", sim_fc_rxfifo_max(HW1), (unsigned)linp_fc_diag((linp_u8)HW1)->drain_max);
    CHECK(sim_fc_rxfifo_max(HW1) >= 10UL);
    CHECK((sim_fc_peek(HW1, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) == 0UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->drain_max, 2UL);   /* eleven entries, six a call: two calls, and no empty third (the loop asks the module, not a guess) */
    CHECK_EQ(sim_sci_lost_bytes(HW1), 0UL);
    return 0;
}

static int a_stalled_transmitter_leaves_nothing_queued_when_the_watchdog_fires(void)
{
    /* The echo watchdog empties the transmit FIFO when it fires (DESIGN.md 5.4): a byte queued behind the one that never came back must not leave when the transmitter wakes up, minutes later in the
       bus's time, in the middle of somebody else's header. The model's transmitter takes nothing from its FIFO for a while (a fault with no register to show it): the commander's next break and its
       dummy character wait in the FIFO, the watchdog fires 3 to 3.5 ms after, and when the transmitter is released the FIFO is empty and TXBRKEN is clear: nothing goes out. */
    unsigned long wd;
    unsigned long chars;
    unsigned long guard = 0UL;

    setup();
    start_normal();
    vb_run_for_us(MS(55));
    wd = (unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire;
    sim_stall_transmitter(HW0, 1);
    while (((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire == wd) && (guard < 60UL))
    {
        vb_run_for_us(250UL);
        guard++;
    }
    printf("  the watchdog fired %lu us after the stall began\n", guard * 250UL);
    CHECK(guard < 60UL);
    CHECK((sim_fc_peek(HW0, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXEMPTY) != 0UL);   /* emptied by the watchdog */
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_CTL) & (unsigned long)LINP_CTL_TXBRKEN, 0UL);
    chars = sim_fc_tx_chars(HW0) + sim_fc_tx_breaks(HW0);
    sim_stall_transmitter(HW0, 0);
    vb_run_for_us(1000UL);
    CHECK_EQ(sim_fc_tx_chars(HW0) + sim_fc_tx_breaks(HW0), chars);                 /* nothing went out of what had been queued */
    vb_run_for_us(MS(100));
    CHECK(diag(HW1).xg.rx_ok >= 3U);                                               /* and the link is whole again */
    return 0;
}

static int a_dropped_echo_of_the_sync_byte_is_a_readback_error(void)
{
    /* The same watchdog for the second byte of the header: the commander's sync byte never comes back. One bit error, the header abandoned, the transmit FIFO empty, the next header goes out. */
    vb_fault_t f = { 0, -1, -1, 0, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };
    unsigned long rx;

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, 1UL);
    CHECK((sim_fc_peek(HW0, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXEMPTY) != 0UL);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(100));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    return 0;
}

static int a_wake_up_pulse_the_transceiver_does_not_return_ends_the_wake_mode(void)
{
    /* The wake-up pulse is sent as the byte 0x80 and its echo is absorbed (mode WK). A node whose transceiver is off sends nothing and hears nothing: the watchdog gives the engine its bit error and
       the engine leaves the wake mode instead of absorbing for ever. (The vbus's mute is the transceiver off.) With the transceiver back the same call wakes the bus. */
    unsigned long frames;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    CHECK(asleep(LI0));
    CHECK(asleep(LI1));
    vb_set_mute(HW1, 1);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(10));
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->wd_fire, 1UL);
    CHECK(diag(HW1).mode != LINP_M_WK);
    CHECK(asleep(LI0));                                                       /* nothing reached the bus */
    vb_set_mute(HW1, 0);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(5));
    CHECK(!asleep(LI0));
    l_sch_set(LI0, LI0_Normal, 0U);
    frames = vb_frame_count(0U);
    vb_run_for_us(MS(100));
    CHECK(vb_frame_count(0U) > frames + 6UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->wd_fire, 1UL);       /* the second call needed no watchdog */
    return 0;
}

static void stat_race_on(void)
{
    sim_config()->stat_race = 1U;
}

static int a_break_that_ends_between_the_read_and_the_clear_is_recovered(void)
{
    /* DESIGN.md 5.3: STAT holds the break's change flag and its level in one word, and the change flag clears by writing 1. The HAL reads the word once and clears with a write of the flag it read.
       If the break ends between that read and the write, the clear wipes the flag of the end: the model does exactly that at every break the software reports (stat_race), and the end is then
       only visible as the level. The link works all the same: no phantom break, nothing counted late, and a break the HAL sends is released by the backstop where the end's interrupt does not come. */
    unsigned long rx;
    unsigned long frames;

    setup_with(stat_race_on);
    start_normal();
    vb_run_for_us(MS(60));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    frames = vb_frame_count(0U);
    vb_run_for_us(MS(300));
    printf("  the injection hit %lu times; the backstop released %u breaks of the commander\n", sim_stat_race_hits(), (unsigned)linp_fc_diag((linp_u8)HW0)->brk_clr);
    CHECK(sim_stat_race_hits() >= 20UL);                                     /* the injection was live: without this the scenario would pass for any code */
    CHECK(vb_frame_count(0U) > frames + 25UL);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 10UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_late + linp_fc_diag((linp_u8)HW1)->brk_late, 0UL);
    CHECK_EQ(diag(HW0).xg.fe + diag(HW0).xg.csum + diag(HW0).xg.rdbk + diag(HW1).xg.fe + diag(HW1).xg.csum + diag(HW1).xg.rdbk, 0UL);
    CHECK_EQ(sim_bus_faults(), 0UL);
    return 0;
}

static int the_break_character_policy_is_the_parts_reading(void)
{
    /* DESIGN.md O-1: whether LIN mode also pushes a 0x00 entry with a framing error for a break is the part's (the model: LINP_SIM_BREAK_CHAR); what the HAL does with it is the build's
       (LINP_FC_BREAK_CHAR). Matched, the engine never sees the entry: the HAL discards one per break it was given and the engine counts no framing error. With no entry, the discard has nothing to do. */
    setup();
    start_normal();
    vb_run_for_us(MS(300));
    printf("  the HAL discarded %u break characters at the responder and %u at the commander (build %d, part %u)\n", (unsigned)linp_fc_diag((linp_u8)HW1)->brk_char, (unsigned)linp_fc_diag((linp_u8)HW0)->brk_char,
           (int)LINP_FC_BREAK_CHAR, sim_config()->break_char);
    if (sim_config()->break_char == 0U)
    {
        CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->brk_char, 0UL);
        CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_char, 0UL);
    }
    else if (LINP_FC_BREAK_CHAR != 0)
    {
        CHECK(linp_fc_diag((linp_u8)HW1)->brk_char >= 20U);
        CHECK(linp_fc_diag((linp_u8)HW0)->brk_char >= 20U);
    }
    else
    {
        CHECK(diag(HW1).xg.fe >= 10U);                                       /* the entry is taken for a frame error and counted: never silent */
    }
    return 0;
}

static int a_reading_the_build_is_not_made_for_is_counted_and_never_hangs(void)
{
    /* The part has one reading of each open point (DESIGN.md section 11) and the build is made for one: the other combinations are run (LINP_SIM_* against the port's defines) and must end in one
       of two ways, never a third: the link works, or what failed is counted (the engine's error counters or the HAL's watchdog). The break the HAL sends is never held beyond its backstop, the
       models refuse no access, and the run reaches its end. */
    unsigned long bit = (unsigned long)vb_ext_bit_ns();
    unsigned long len;
    unsigned long errors;
    unsigned long clkf;
    unsigned long rx;
    linp_diag_t d0;
    linp_diag_t d1;

    setup();
    start_normal();
    vb_run_for_us(MS(400));
    d0 = diag(HW0);
    d1 = diag(HW1);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    errors = d0.xg.fe + d0.xg.ovr + d0.xg.nf + d0.xg.csum + d0.xg.rdbk + d0.xg.berr + d0.xg.hdr + d1.xg.fe + d1.xg.ovr + d1.xg.nf + d1.xg.csum + d1.xg.rdbk + d1.xg.berr + d1.xg.hdr +
             linp_fc_diag((linp_u8)HW0)->wd_fire + linp_fc_diag((linp_u8)HW1)->wd_fire;
    clkf = (unsigned long)linp_fc_diag((linp_u8)HW0)->clk_fail + linp_fc_diag((linp_u8)HW1)->clk_fail;
    len = (unsigned long)sim_fc_last_break_len_ns(HW0);
    printf("  responder frames %lu, counted errors %lu, clock failures %lu, backstop breaks %u, last break %lu ns\n", rx, errors, clkf, (unsigned)linp_fc_diag((linp_u8)HW0)->brk_clr, len);
    CHECK_EQ(sim_bus_faults(), 0UL);
    CHECK(len <= 14UL * bit + bit / 2UL);
    CHECK(rx >= 4UL || errors >= 4UL || clkf >= 1UL);                        /* the link works, or what failed is counted: the engine's errors, the echo watchdog, a clock that did not take */
    return 0;
}

/* ---- receive noise (DESIGN.md section 2: SR1.NF from the head entry's FIFORD.RXNOISE) ------------------------------------------------------------------------------------- */
static void responder_alone(void)
{
    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
}

static int receive_noise_is_counted_as_noise_and_a_framing_error_is_not(void)
{
    /* A noisy line: the receiver keeps the byte and flags its entry (RXNOISE); the HAL reports it as the S12's NF and the engine counts it (nf), and the frame is whole. A byte with a bad stop bit
       is a framing error and not noise. Three noisy bytes are three NF and no FE; one framing error is one FE and no NF. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    vb_fault_t fe = { 0, -1, -1, 4, 0U, 0xFFU, VB_FAULT_FRAMING, 1U << HW1, 1 };
    linp_diag_t a;
    linp_diag_t b;
    linp_diag_t c;

    responder_alone();
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    a = diag(HW1);
    CHECK_EQ(a.xg.rx_ok, 1UL);
    CHECK_EQ(a.xg.nf + a.xg.fe, 0UL);
    sim_fc_noise_next(HW1, 3U);                                             /* the sync byte, the PID and the first data byte of the next frame */
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    b = diag(HW1);
    printf("  noisy bytes: nf %lu, fe %lu, frames %lu\n", (unsigned long)(b.xg.nf - a.xg.nf), (unsigned long)(b.xg.fe - a.xg.fe), (unsigned long)(b.xg.rx_ok - a.xg.rx_ok));
    CHECK_EQ((unsigned long)(b.xg.nf - a.xg.nf), 3UL);
    CHECK_EQ((unsigned long)(b.xg.fe - a.xg.fe), 0UL);
    CHECK_EQ((unsigned long)(b.xg.rx_ok - a.xg.rx_ok), 1UL);                /* noise alone loses nothing */
    CHECK(vb_add_fault(&fe) >= 0);
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    c = diag(HW1);
    printf("  a framing error: nf %lu, fe %lu\n", (unsigned long)(c.xg.nf - b.xg.nf), (unsigned long)(c.xg.fe - b.xg.fe));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ((unsigned long)(c.xg.fe - b.xg.fe), 1UL);
    CHECK_EQ((unsigned long)(c.xg.nf - b.xg.nf), 0UL);
    return 0;
}

/* ---- switching a slot off and on again (DESIGN.md 5.8) ---------------------------------------------------------------------------------------------------------------------- */
static void txbrk_continuous(void)
{
    sim_config()->txbrk_reading = 1U;                                       /* TXBRKEN holds the line until it is cleared: the break is held long enough to switch the slot off inside it */
}

static int switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent(void)
{
    /* DEINIT: INTENCLR and FIFOINTENCLR all, CTL = 0 (no break held, the transmitter free), CFG = 0 (ENABLE = 0), and the slot's one-shot cancelled. The commander is switched off while it holds
       its break and its one-shot is armed: afterwards the module is disabled, raises no interrupt, holds no break, the CTIMER has no compare interrupt for the slot, and the bus is quiet. */
    unsigned long slot = (unsigned long)HW0;
    unsigned guard = 0U;
    unsigned long breaks;

    setup_with(txbrk_continuous);
    start_normal();
    vb_run_for_us(MS(40));
    while (((sim_sci_regs(HW0, SIM_REG_CTL) & (unsigned long)LINP_CTL_TXBRKEN) == 0UL) && (guard < 400U))
    {
        vb_run_for_us(50UL);
        guard++;
    }
    CHECK(guard < 400U);                                                      /* the commander is holding its break ... */
    CHECK((sim_ctimer_peek(0x14UL) & (unsigned long)LINP_MCR_I(1UL + slot)) != 0UL);    /* ... and its one-shot is armed */
    CHECK_EQ((unsigned long)LIN_DRV_Deinit(HW0), 0UL);
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_CFG) & (unsigned long)LINP_CFG_ENABLE, 0UL);
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_INTENSET), 0UL);
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_FIFOINTENSET), 0UL);
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_CTL), 0UL);
    CHECK_EQ(sim_ctimer_peek(0x14UL) & (unsigned long)LINP_MCR_I(1UL + slot), 0UL);
    breaks = sim_fc_tx_breaks(HW0);
    vb_run_for_us(MS(50));
    CHECK_EQ(sim_fc_tx_breaks(HW0), breaks);                                 /* nothing more from the switched-off commander */
    CHECK_EQ(sim_bus_faults(), 0UL);
    return 0;
}

static int a_stale_break_flag_is_not_a_break_after_switching_on(void)
{
    /* A break flagged while the interrupt is held off, and the slot switched off and on again before it is served: the switched-on slot reports no break that happened before it was switched on
       (the next frame's break is reported as usual). Through LIN_DRV_Init the module's reset is pulsed before the INIT, which clears STAT by itself; INIT's own clear of the stale flags (DESIGN.md
       5.8) is then shown by driving the HAL's sequences directly, as the engine drives them (interrupts masked, the engine marked as running): DEINIT, INIT, the engine's read of ASR1. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_inst_t *p = blk(HW1);
    unsigned long brk;
    unsigned long pid;
    unsigned long sbr;
    linp_u8 asr1;
    linp_u8 save;

    responder_alone();
    vb_script_frame(0U, 5000UL, 1U, d, 8U);
    vb_run_for_us(4900UL);
    sim_cpu_busy_until(vb_now_ns() + 10000000ULL);                           /* held off from 4.9 ms to 14.9 ms: the frame comes and goes unserved */
    vb_run_for_us(MS(8));
    CHECK((sim_fc_peek(HW1, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL);    /* its break is flagged and not served */
    brk = diag(HW1).xg.brk;
    pid = count_of(HW1, LIN_PID_OK);
    CHECK_EQ((unsigned long)LIN_DRV_Deinit(HW1), 0UL);
    CHECK(l_ifc_init(LI1) == 0);
    vb_run_for_us(MS(10));                                                   /* the hold-off is over */
    printf("  breaks before %lu after %lu\n", brk, (unsigned long)diag(HW1).xg.brk);
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, brk);
    CHECK_EQ(sim_fc_peek(HW1, LINP_FC_STAT) & LINP_STAT_DELTARXBRK, 0UL);
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), pid + 1UL);                          /* and the next frame is heard */
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(1900UL);
    sim_cpu_busy_until(vb_now_ns() + 10000000ULL);
    vb_run_for_us(MS(8));
    CHECK((sim_fc_peek(HW1, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL);
    sbr = sim_sci_regs(HW1, SIM_REG_SBR);
    save = linp_host_irq_save();
    linp_host_engine_enter();
    linp_fc_deinit(p, 1U);
    linp_fc_init(p, (linp_u8)(sbr >> 8), (linp_u8)(sbr & 0xFFUL));
    asr1 = linp_fc_rd8(p, LINP_SCI_ASR1);
    linp_host_engine_leave();
    linp_host_irq_restore(save);
    CHECK_EQ((unsigned long)(asr1 & LINP_ASR1_BKDIF), 0UL);
    return 0;
}

static int the_hal_switched_off_keeps_no_bit_error(void)
{
    /* DEINIT also drops what the HAL kept for the engine: a bit error the echo watchdog raised and the engine has not read is not reported by the switched-off slot. Through the shared engine of
       today this never arises (the tick routine has the engine read the bit error in the same call that raised it), so the HAL's sequences are driven here as the engine drives them, with the
       interrupts masked and the engine marked as running: a byte queued, the watchdog run out, DEINIT, then the engine's read of ASR1. */
    linp_inst_t *p = blk(HW1);
    linp_u8 fired = 0U;
    linp_u8 asr1;
    linp_u8 save;
    unsigned i;

    responder_alone();
    vb_run_for_us(MS(2));
    save = linp_host_irq_save();
    linp_host_engine_enter();
    linp_fc_wr8(p, LINP_SCI_DRL, 0x55U);                                      /* armed: the echo must come back */
    for (i = 0U; i < (unsigned)LINP_FC_ECHO_TICKS; i++)
    {
        fired = (linp_u8)(fired | linp_hal_echo_tick((linp_u8)HW1));          /* no time passes: the echo is not back when the bound runs out */
    }
    linp_fc_deinit(p, 1U);
    asr1 = linp_fc_rd8(p, LINP_SCI_ASR1);
    linp_host_engine_leave();
    linp_host_irq_restore(save);
    CHECK_EQ((unsigned long)fired, 1UL);
    CHECK_EQ((unsigned long)(asr1 & LINP_ASR1_BERRIF), 0UL);
    return 0;
}

/* ---- the break detector's and the echo watchdog's corner cases (DESIGN.md 5.3, 5.4, 5.8) ---------------------------------------------------------------------------------- */
static int a_second_break_read_late_while_the_first_still_reads_in_break_is_reported(void)
{
    /* Two breaks with nothing between them, the second read late: the end of the first and the start of the second are seen in one read of STAT (DELTARXBRK set, RXBRK = 1) by a HAL that last saw
       'in break'. That is a new break and is reported. The line is held dominant twice (0 to 1 ms, then from 1.2 ms); the interrupt is held off from 0.8 ms to 3.8 ms. */
    vb_time_t t;
    unsigned long b1;
    unsigned long b2;

    responder_alone();
    vb_run_for_us(MS(5));
    t = vb_now_ns();
    sim_hold_dominant(t, t + 1000000ULL);
    vb_run_for_us(800UL);
    b1 = diag(HW1).xg.brk;
    CHECK(b1 >= 1UL);                                                         /* the first is reported at its start */
    sim_cpu_busy_until(vb_now_ns() + 3000000ULL);
    sim_hold_dominant(t + 1200000ULL, t + 6000000ULL);
    vb_run_for_us(MS(4));
    b2 = diag(HW1).xg.brk;
    vb_run_for_us(MS(10));
    printf("  breaks: %lu at the first, %lu after the late read, %lu after the release\n", b1, b2, (unsigned long)diag(HW1).xg.brk);
    CHECK_EQ(b2, b1 + 1UL);
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, b2);                            /* the release is no break */
    return 0;
}

static void detector_shows_the_line_at_enable(void)
{
    sim_config()->rxbrk_at_enable = 2U;
}

static int a_line_held_dominant_at_init_is_no_break_event(void)
{
    /* DESIGN.md 5.8: a line held dominant at INIT is not a break event; in_break starts at the line's state. In the reading where the detector shows the line's state when the receiver is enabled
       (sim_config_t.rxbrk_at_enable = 2: RXBRK = 1 at once, no change flag), a slot switched on while the line is held dominant reports no break when the line is released, also when its
       interrupt is held off across the release and a byte arrives first (the byte sets STAT.START, and the release's flag is read only once the FIFO is empty: then only in_break tells). */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    vb_time_t t;
    unsigned long brk;
    unsigned long pid;

    vb_reset();
    detector_shows_the_line_at_enable();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_run_for_us(MS(5));
    t = vb_now_ns();
    sim_hold_dominant(t, t + 20000000ULL);
    vb_run_for_us(MS(5));
    CHECK(l_ifc_init(LI1) == 0);                                              /* INIT while the line is held */
    CHECK((sim_fc_peek(HW1, LINP_FC_STAT) & LINP_STAT_RXBRK) != 0UL);          /* (this reading: the detector reads 'in break' at once) */
    brk = diag(HW1).xg.brk;
    pid = count_of(HW1, LIN_PID_OK);
    vb_run_for_us((unsigned long)((t + 19500000ULL - vb_now_ns()) / 1000ULL));
    sim_cpu_busy_until(t + 22000000ULL);                                      /* the interrupt held off from 0.5 ms before the release (at 20 ms) to 2 ms after it */
    vb_run_for_us((unsigned long)((t + 21000000ULL - vb_now_ns()) / 1000ULL));
    sim_fc_fill(HW1, 1U);                                                     /* a byte after the release, before the interrupt is served */
    vb_run_for_us(MS(4));
    printf("  breaks at INIT %lu, after the release %lu\n", brk, (unsigned long)diag(HW1).xg.brk);
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, brk);
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), pid + 1UL);
    return 0;
}

static int a_line_held_dominant_at_init_is_no_break_event_on_the_part(void)
{
    /* DESIGN.md 5.8 in the part's reading (sim_config_t.rxbrk_at_enable = 1, observed on a part; no published record): INIT on a line held dominant reads RXBRK = 0; the detector flags the line the
       threshold after the enable (DELTARXBRK, RXBRK = 1) with STAT.START still clear, since the receiver saw no start. That flag is no break event, nor is the release; the next frame is heard. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    vb_time_t t;
    unsigned long brk;
    unsigned long pid;
    uint32_t stat;

    vb_reset();
    sim_config()->rxbrk_at_enable = 1U;
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_run_for_us(MS(5));
    t = vb_now_ns();
    sim_hold_dominant(t, t + 20000000ULL);
    vb_run_for_us(MS(5));
    brk = diag(HW1).xg.brk;
    CHECK(brk >= 1UL);                                                        /* the hold that began while the slot was on is a break */
    CHECK(l_ifc_init(LI1) == 0);                                              /* INIT while the line is held */
    CHECK((sim_fc_peek(HW1, LINP_FC_STAT) & (LINP_STAT_RXBRK | LINP_STAT_DELTARXBRK | LINP_STAT_START)) == 0UL);
    pid = count_of(HW1, LIN_PID_OK);
    vb_run_for_us(MS(2));                                                     /* past the threshold after the enable */
    stat = sim_fc_peek(HW1, LINP_FC_STAT);
    CHECK((stat & LINP_STAT_RXBRK) != 0UL);                                   /* the detector did flag the held line (so the check below is not empty) */
    CHECK((stat & LINP_STAT_START) == 0UL);
    printf("  breaks before INIT %lu, after the flag %lu\n", brk, (unsigned long)diag(HW1).xg.brk);
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, brk);
    vb_run_for_us(MS(18));                                                    /* released at 20 ms */
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, brk);
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    CHECK_EQ((unsigned long)diag(HW1).xg.brk, brk + 1UL);                     /* the next frame's break is one */
    CHECK_EQ(count_of(HW1, LIN_PID_OK), pid + 1UL);
    return 0;
}

static void commander_alone(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    publish();
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
}

static int a_foreign_break_is_an_answer_to_the_echo_watchdog(void)
{
    /* The echo of the commander's PID never comes back, and 2.2 ms after the header began another node's break (a dominant pulse of 15 bit times) arrives: the break is an answer, the watchdog is
       disarmed and does not fire on top of it (it would raise a bit error in whatever comes next). */
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };
    unsigned long bit_us = ((unsigned long)vb_ext_bit_ns() + 999UL) / 1000UL;
    vb_time_t t0;
    vb_time_t at;
    unsigned long frames;

    commander_alone();
    CHECK(vb_add_fault(&f) >= 0);
    start_normal();
    t0 = run_to_the_next_break();
    at = t0 + 2200000ULL;
    CHECK(at > vb_now_ns());
    vb_inject_pulse(0U, (unsigned long)((at - vb_now_ns()) / 1000ULL), 15UL * bit_us);
    vb_run_for_us(MS(8));
    printf("  fault hits %lu, watchdog %u, breaks %lu\n", vb_fault_hits(0), (unsigned)linp_fc_diag((linp_u8)HW0)->wd_fire, (unsigned long)diag(HW0).xg.brk);
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, 0UL);
    frames = vb_frame_count(0U);
    vb_run_for_us(MS(100));
    CHECK(vb_frame_count(0U) > frames + 5UL);                                 /* and the headers go on */
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire, 0UL);
    return 0;
}

static unsigned long late_header(unsigned long hold_us)
{
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };

    vb_script_frame(0U, 10000UL, 1U, d, 8U);
    vb_run_for_us(9900UL);                                                    /* 100 us before the break */
    sim_cpu_busy_until(vb_now_ns() + (100UL + hold_us) * 1000ULL);
    vb_run_for_us(MS(20));
    return (unsigned long)linp_fc_diag((linp_u8)HW1)->brk_late;
}

static int a_late_break_is_counted_again_after_a_break_in_time(void)
{
    /* the_break_order_budget, twice: a late break is counted once (late_noted), the next break in time re-arms the note, and the next late break is counted again: two late breaks, two counts */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    unsigned long pid;

    responder_alone();
    CHECK_EQ(late_header(1500UL), 1UL);
    pid = count_of(HW1, LIN_PID_OK);
    vb_script_frame(0U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(15));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), pid + 1UL);                          /* a break in time between them */
    CHECK_EQ(late_header(1500UL), 2UL);
    return 0;
}

static void isr_late_by_almost_the_watchdog(void)
{
    sim_config()->xg_latency_ns = 2900000ULL;                                 /* every Flexcomm interrupt starts 2.9 ms after its request: the tick runs first */
}

static int the_echo_watchdog_waits_for_an_echo_the_module_holds(void)
{
    /* DESIGN.md 5.4: the watchdog's bound (6 ticks, 2.5 to 3 ms) can run out while the echo is in the module and its interrupt has not run yet (a tick served before a Flexcomm interrupt pending
       at the same priority). With every Flexcomm interrupt 2.9 ms late that happens at every byte and every break: the watchdog looks again at the next tick instead of firing. */
    unsigned long frames;

    setup_with(isr_late_by_almost_the_watchdog);
    start_normal();
    frames = vb_frame_count(0U);
    vb_run_for_us(MS(200));
    printf("  headers %lu, watchdog %u and %u\n", vb_frame_count(0U) - frames, (unsigned)linp_fc_diag((linp_u8)HW0)->wd_fire, (unsigned)linp_fc_diag((linp_u8)HW1)->wd_fire);
    CHECK(vb_frame_count(0U) > frames + 10UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->wd_fire + linp_fc_diag((linp_u8)HW1)->wd_fire, 0UL);
    CHECK_EQ(diag(HW0).xg.berr + diag(HW1).xg.berr, 0UL);
    return 0;
}

/* ---- the delimiter after the HAL's break (DESIGN.md 5.2) ------------------------------------------------------------------------------------------------------------------- */
static void no_delimiter_of_the_transmitters_own(void)
{
#if LINP_FC_BREAK_MODE == 1
    sim_config()->break_delim_bits = 0U;                                      /* the software times the delimiter: the transmitter adds none of its own after TXBRKEN is cleared */
#endif
}

static int the_delimiter_after_the_hals_break_is_at_least_one_bit(void)
{
    /* LIN's break delimiter is at least one bit time. In LIN mode (LINP_FC_BREAK_MODE 0) the transmitter leaves it; timed in software (mode 1) the HAL gates the transmitter for 1.5 bit times after
       TXBRKEN, and the transmitter is taken to add nothing of its own. The model measures the recessive time from the end of each break to the next start bit. */
    unsigned long bit = (unsigned long)vb_ext_bit_ns();
    unsigned long delim;

    setup_with(no_delimiter_of_the_transmitters_own);
    start_normal();
    vb_run_for_us(MS(100));
    delim = (unsigned long)sim_fc_last_delimiter_ns(HW0);
    printf("  the last delimiter: %lu ns = %lu.%02lu bit times\n", delim, delim / bit, ((delim % bit) * 100UL) / bit);
    CHECK(sim_fc_tx_breaks(HW0) >= 5UL);
    CHECK(delim >= bit);
    CHECK(delim <= 4UL * bit);
    return 0;
}

/* ---- the HAL's own counters and bounds, exactly ---------------------------------------------------------------------------------------------------------------------------- */
static int a_divisor_above_255_is_programmed_whole(void)
{
    /* The divisor is (hi << 8) | lo of the CPU side's INIT: at 2400 bit/s (a LIN rate) it is above 255 at every function clock the build allows, so its high byte counts: 313 at 12 MHz
       (2396.2 bit/s), 625 at 24 MHz, 1250 at 48 MHz; BRGVAL is one less. Typed from the rule of DESIGN.md 5.8 for the clocks the tests build for. */
    static lin_state_t st;
    lin_user_config_t cfg;
    unsigned long hz = (unsigned long)LINP_FC_HZ;
    unsigned long want;

    CHECK(hz == 12000000UL || hz == 24000000UL || hz == 48000000UL);
    want = (hz == 12000000UL) ? 313UL : ((hz == 24000000UL) ? 625UL : 1250UL);
    vb_reset();
    vb_attach(HW1, 0U);
    memset(&cfg, 0, sizeof(cfg));
    cfg.baudRate = 2400UL;
    cfg.nodeFunction = 0U;
    CHECK_EQ((unsigned long)LIN_DRV_Init(HW1, &cfg, &st), 0UL);
    vb_run_for_us(1000UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SBR), want);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_BRG), want - 1UL);
    return 0;
}

static int a_fifo_that_refills_while_it_is_served_holds_the_interrupt_for_the_bound_only(void)
{
    /* The drain loop is bounded: an interrupt calls the engine at most LINP_FC_DRAIN_MAX times however much the FIFO holds. Here each entry the engine reads is replaced by a new one (a receiver
       that keeps up with its reader, sim_fc_feed): the first interrupt calls the engine exactly LINP_FC_DRAIN_MAX times and returns with the FIFO not empty, and the next ones take the rest. */
    responder_alone();
    vb_run_for_us(MS(2));
    sim_fc_feed(HW1, 60U);
    vb_run_for_us(MS(2));
    printf("  most calls of the engine in one interrupt %u (bound %d)\n", (unsigned)linp_fc_diag((linp_u8)HW1)->drain_max, (int)LINP_FC_DRAIN_MAX);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->drain_max, (unsigned long)LINP_FC_DRAIN_MAX);
    CHECK((sim_fc_peek(HW1, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) == 0UL);
    return 0;
}

static int a_full_fifo_is_emptied_by_one_interrupt(void)
{
    /* Whether the receive-level interrupt comes again while the FIFO stays above its trigger is open (DESIGN.md O-3): where it comes on the edge only, entries an interrupt leaves behind wait
       for the next byte. So one interrupt must empty a full FIFO: sixteen entries, six a call of the engine, three calls within the drain bound, and the module's interrupt runs once. */
    unsigned long runs;

    responder_alone();
    vb_run_for_us(MS(2));
    runs = sim_cpu_isr_runs(chan_of(HW1));
    sim_fc_fill(HW1, 16U);
    vb_run_for_us(MS(1));
    printf("  %lu interrupt(s), most calls of the engine in one %u\n", sim_cpu_isr_runs(chan_of(HW1)) - runs, (unsigned)linp_fc_diag((linp_u8)HW1)->drain_max);
    CHECK_EQ(sim_cpu_isr_runs(chan_of(HW1)) - runs, 1UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->drain_max, 3UL);
    CHECK((sim_fc_peek(HW1, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) == 0UL);
    CHECK_EQ(sim_sci_lost_bytes(HW1), 0UL);
    return 0;
}

static void clock_writes_are_lost(void)
{
    sim_config()->clkunlock_enforced = (LINP_FC_CLKUNLOCK != 0) ? 2U : 1U;   /* the reading of CLKUNLOCK the build is NOT made for: every clock select and divider write is lost */
}

static int a_divider_that_does_not_take_is_counted_once_for_each(void)
{
    /* clk_fail counts each divider that did not read back as written: each slot's Flexcomm divider at its LIN_DRV_Init, and the tick CTIMER's once for every slot (DESIGN.md 5.1). Every write lost:
       two on each of the two slots, exactly. */
    setup_with(clock_writes_are_lost);
    vb_run_for_us(MS(2));
    printf("  clk_fail %u and %u\n", (unsigned)linp_fc_diag((linp_u8)HW0)->clk_fail, (unsigned)linp_fc_diag((linp_u8)HW1)->clk_fail);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW0)->clk_fail, 2UL);
    CHECK_EQ((unsigned long)linp_fc_diag((linp_u8)HW1)->clk_fail, 2UL);
    return 0;
}

static int the_backstop_counts_each_break_it_ends(void)
{
    /* LIN mode (LINP_FC_BREAK_MODE 0) where TXBRKEN holds the line until it is cleared: every break the commander sends ends at the backstop and is counted in brk_clr, one for one. (Mode 1 times
       its break and has no backstop.) */
    unsigned long sent;
    unsigned long clr;

#if LINP_FC_BREAK_MODE == 0
    setup_with(txbrk_continuous);
    start_normal();
    vb_run_for_us(MS(203));
    sent = sim_fc_tx_breaks(HW0);
    clr = (unsigned long)linp_fc_diag((linp_u8)HW0)->brk_clr;
    printf("  breaks %lu, ended by the backstop %lu\n", sent, clr);
    CHECK(sent >= 15UL);
    CHECK(clr <= sent && clr + 1UL >= sent);
#else
    (void)sent;
    (void)clr;
    printf("  software-timed break: no backstop\n");
#endif
    return 0;
}

/* ---- the tick against the CTIMER's readings (DESIGN.md 5.6) ------------------------------------------------------------------------------------------------------------- */
static void match_as_a_level(void)
{
    sim_config()->ct_match_level = 1U;
}

static int a_tick_acknowledged_on_its_own_count_is_one_tick(void)
{
    /* With no latency the tick routine runs on the very count of the match. Where the match is a level for that count (sim_config_t.ct_match_level), a flag cleared while the counter still
       equals the compare is set again at once, and the routine would run twice for one tick. The port moves MR0 on before it clears the flag (linp_hal_tick_ack): nothing is set again, and the
       rate is 2000 ticks a second. */
    linp_diag_t d;

    setup_with(match_as_a_level);
    start_normal();
    vb_run_for_us(MS(101));
    d = diag(HW1);
    printf("  tick %u after 101 ms, flags set again %lu\n", (unsigned)d.tick, sim_ctimer_flag_reasserts());
    CHECK_EQ(sim_ctimer_flag_reasserts(), 0UL);
    CHECK(d.tick >= 199U && d.tick <= 203U);
    return 0;
}

static void compare_takes_effect_a_count_late(void)
{
    sim_config()->ct_mr_late_counts = 1U;
}

static int a_tick_acknowledged_one_count_before_its_next_match_keeps_ticking(void)
{
    /* DESIGN.md 5.6: the acknowledgement keeps a margin of two counts, because a compare the counter is about to reach may be missed. Where a compare register write takes effect one count late
       (sim_config_t.ct_mr_late_counts), a next match one count ahead is passed before it exists and the next one is a counter wrap away. The tick routine is held off to the instant the counter is
       one count before the next period's match: the port skips that period, and the tick goes on. */
    linp_diag_t d;
    uint32_t m;
    vb_time_t at;
    unsigned long t0;

    setup_with(compare_takes_effect_a_count_late);
    start_normal();
    vb_run_for_us(MS(20));
    m = sim_ctimer_peek(0x18UL);                                              /* the next match */
    at = sim_ctimer_time_of_count((uint32_t)(m + (uint32_t)LINP_TC_PER_TICK - 1U));
    CHECK(at > vb_now_ns());
    sim_cpu_busy_until(at);                                                   /* the routine runs when the counter is one count before the following match */
    vb_run_for_us((unsigned long)((at - vb_now_ns()) / 1000ULL) + 100UL);
    t0 = diag(HW1).tick;
    vb_run_for_us(MS(20));
    d = diag(HW1);
    printf("  ticks in the next 20 ms: %lu (compares missed %lu)\n", (unsigned long)d.tick - t0, sim_ctimer_missed());
    CHECK(sim_ctimer_missed() >= 1UL);                                        /* the window was reached: a compare one count ahead was written (and passed) */
    CHECK((unsigned long)d.tick - t0 >= 38UL);
    return 0;
}

static const scenario_t scenarios[] = {
    /* the XGATE port's scenarios that name neither an S12 register nor the XGATE, as they are */
    { "init_results", init_results, SC_ARGS },
    { "seam_vectors", seam_vectors, 0U },
    { "driver_calls_return_zero", driver_calls_return_zero, 0U },
    { "cpu_never_touches_the_sci", cpu_never_touches_the_sci, 0U },
    { "errors_are_counted", errors_are_counted, 0U },
    { "wake_pulse_uart", wake_pulse_uart, SC_ARGS },
    { "ownership_checker_trips", ownership_checker_trips, SC_ARGS },
    { "counters_saturate_and_totals_carry", counters_saturate_and_totals_carry, 0U },
    { "totals_pass_an_hours_traffic", totals_pass_an_hours_traffic, 0U },
    { "a_lone_break_restarts_the_idle_count", a_lone_break_restarts_the_idle_count, 0U },
    { "a_lone_byte_restarts_the_idle_count", a_lone_byte_restarts_the_idle_count, 0U },
    { "orphan_means_no_frame_at_all", orphan_means_no_frame_at_all, 0U },
    { "a_header_that_finds_no_response_yet_is_no_short_response", a_header_that_finds_no_response_yet_is_no_short_response, 0U },
    { "a_bit_error_with_no_echo_in_the_pid_is_a_readback_error", a_bit_error_with_no_echo_in_the_pid_is_a_readback_error, 0U },
    { "a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error", a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error, 0U },
    { "a_framing_error_in_the_pid_abandons_the_header", a_framing_error_in_the_pid_abandons_the_header, 0U },
    { "a_response_cut_off_after_one_byte_is_a_partial_response", a_response_cut_off_after_one_byte_is_a_partial_response, 0U },
    { "the_node_is_idle_after_a_response_timeout", the_node_is_idle_after_a_response_timeout, 0U },
    { "the_engine_is_told_to_abort_after_a_response_timeout", the_engine_is_told_to_abort_after_a_response_timeout, 0U },
    { "transmit_status_of_a_two_byte_response", transmit_status_of_a_two_byte_response, 0U },
    { "transmit_status_of_an_eight_byte_response", transmit_status_of_an_eight_byte_response, 0U },
    /* this port's */
    { "part_table_matches_the_manual", part_table_matches_the_manual, 0U },
    { "fc_register_constants_match_the_manual", fc_register_constants_match_the_manual, 0U },
    { "virtual_view_constants_are_the_engines", virtual_view_constants_are_the_engines, 0U },
    { "fc_registers_after_init", fc_registers_after_init, 0U },
    { "the_clocks_are_programmed", the_clocks_are_programmed, 0U },
    { "interrupts_are_programmed", interrupts_are_programmed, 0U },
    { "pins_are_set_before_the_flexcomm_is_touched", pins_are_set_before_the_flexcomm_is_touched, 0U },
    { "diag_part", diag_part, 0U },
    { "the_tick_period_is_what_the_registers_say", the_tick_period_is_what_the_registers_say, 0U },
    { "a_held_off_tick_is_counted_and_the_rate_comes_back", a_held_off_tick_is_counted_and_the_rate_comes_back, 0U },
    { "a_tick_held_off_past_the_catch_up_bound_comes_back_one_period_later", a_tick_held_off_past_the_catch_up_bound_comes_back_one_period_later, 0U },
    { "a_tick_held_off_within_the_catch_up_bound_keeps_its_place", a_tick_held_off_within_the_catch_up_bound_keeps_its_place, 0U },
    { "the_timer_rate_that_is_not_500_us_is_visible", the_timer_rate_that_is_not_500_us_is_visible, 0U },
    { "callbacks_run_in_the_expected_interrupts", callbacks_run_in_the_expected_interrupts, 0U },
    { "the_engine_is_never_entered_from_a_preemptible_context", the_engine_is_never_entered_from_a_preemptible_context, 0U },
    { "an_interrupt_never_enters_a_critical_section", an_interrupt_never_enters_a_critical_section, 0U },
    { "a_vector_the_table_does_not_name_is_a_deaf_interface", a_vector_the_table_does_not_name_is_a_deaf_interface, 0U },
    { "init_from_sleep_fc", init_from_sleep_fc, 0U },
    { "break_length_fc", break_length_fc, 0U },
    { "the_fifo_rides_out_a_tick_pass", the_fifo_rides_out_a_tick_pass, 0U },
    { "a_hold_off_longer_than_the_fifo_loses_entries_and_the_link_recovers", a_hold_off_longer_than_the_fifo_loses_entries_and_the_link_recovers, 0U },
    { "the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call", the_interrupt_serves_a_fifo_the_engine_cannot_empty_in_one_call, 0U },
    { "the_break_order_budget", the_break_order_budget, SC_ARGS },
    { "a_dropped_echo_is_one_bit_error_and_the_next_header_goes_out", a_dropped_echo_is_one_bit_error_and_the_next_header_goes_out, 0U },
    { "a_line_held_dominant_holds_nothing_and_the_link_recovers", a_line_held_dominant_holds_nothing_and_the_link_recovers, 0U },
    { "a_stalled_transmitter_leaves_nothing_queued_when_the_watchdog_fires", a_stalled_transmitter_leaves_nothing_queued_when_the_watchdog_fires, 0U },
    { "a_dropped_echo_of_the_sync_byte_is_a_readback_error", a_dropped_echo_of_the_sync_byte_is_a_readback_error, 0U },
    { "a_wake_up_pulse_the_transceiver_does_not_return_ends_the_wake_mode", a_wake_up_pulse_the_transceiver_does_not_return_ends_the_wake_mode, 0U },
    { "a_divider_that_never_settles_holds_no_cpu", a_divider_that_never_settles_holds_no_cpu, 0U },
    { "a_function_clock_that_is_not_the_one_programmed_is_counted", a_function_clock_that_is_not_the_one_programmed_is_counted, 0U },
    { "the_break_the_hal_sends_is_the_buses_break", the_break_the_hal_sends_is_the_buses_break, 0U },
    { "a_break_that_ends_between_the_read_and_the_clear_is_recovered", a_break_that_ends_between_the_read_and_the_clear_is_recovered, 0U },
    { "the_break_character_policy_is_the_parts_reading", the_break_character_policy_is_the_parts_reading, 0U },
    { "a_reading_the_build_is_not_made_for_is_counted_and_never_hangs", a_reading_the_build_is_not_made_for_is_counted_and_never_hangs, 0U },
    { "receive_noise_is_counted_as_noise_and_a_framing_error_is_not", receive_noise_is_counted_as_noise_and_a_framing_error_is_not, 0U },
    { "switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent", switching_a_slot_off_in_the_middle_of_its_break_leaves_the_module_silent, 0U },
    { "a_stale_break_flag_is_not_a_break_after_switching_on", a_stale_break_flag_is_not_a_break_after_switching_on, 0U },
    { "the_hal_switched_off_keeps_no_bit_error", the_hal_switched_off_keeps_no_bit_error, 0U },
    { "a_second_break_read_late_while_the_first_still_reads_in_break_is_reported", a_second_break_read_late_while_the_first_still_reads_in_break_is_reported, 0U },
    { "a_line_held_dominant_at_init_is_no_break_event", a_line_held_dominant_at_init_is_no_break_event, 0U },
    { "a_line_held_dominant_at_init_is_no_break_event_on_the_part", a_line_held_dominant_at_init_is_no_break_event_on_the_part, 0U },
    { "a_foreign_break_is_an_answer_to_the_echo_watchdog", a_foreign_break_is_an_answer_to_the_echo_watchdog, 0U },
    { "a_late_break_is_counted_again_after_a_break_in_time", a_late_break_is_counted_again_after_a_break_in_time, 0U },
    { "the_echo_watchdog_waits_for_an_echo_the_module_holds", the_echo_watchdog_waits_for_an_echo_the_module_holds, 0U },
    { "the_delimiter_after_the_hals_break_is_at_least_one_bit", the_delimiter_after_the_hals_break_is_at_least_one_bit, 0U },
    { "a_divisor_above_255_is_programmed_whole", a_divisor_above_255_is_programmed_whole, 0U },
    { "a_fifo_that_refills_while_it_is_served_holds_the_interrupt_for_the_bound_only", a_fifo_that_refills_while_it_is_served_holds_the_interrupt_for_the_bound_only, 0U },
    { "a_full_fifo_is_emptied_by_one_interrupt", a_full_fifo_is_emptied_by_one_interrupt, 0U },
    { "a_divider_that_does_not_take_is_counted_once_for_each", a_divider_that_does_not_take_is_counted_once_for_each, 0U },
    { "the_backstop_counts_each_break_it_ends", the_backstop_counts_each_break_it_ends, 0U },
    { "a_tick_acknowledged_on_its_own_count_is_one_tick", a_tick_acknowledged_on_its_own_count_is_one_tick, 0U },
    { "a_tick_acknowledged_one_count_before_its_next_match_keeps_ticking", a_tick_acknowledged_one_count_before_its_next_match_keeps_ticking, 0U },
};

/* The XGATE port's scenarios that name an S12 register, the XGATE or the S12's interrupt module are compiled with the file above and not run: this reference keeps them from being reported unused. */
static const scenario_t not_run_s12_only[] = {
    { "bit_error_counted_s12", bit_error_counted, 0U }, { "sleep_beats_older_events", sleep_beats_older_events, 0U }, { "sci_registers_after_init", sci_registers_after_init, 0U }, { "diag_and_trace", diag_and_trace, 0U },
    { "wrong_clock", wrong_clock, 0U }, { "real_overrun_s12", real_overrun, 0U }, { "break_length_s12", break_length, 0U }, { "init_from_sleep_s12", init_from_sleep, 0U }, { "decision_latency", decision_latency, 0U }, { "holdoff_overflow", holdoff_overflow, 0U }, { "tick_replay", tick_replay, 0U },
    { "race_at_every_testpoint", race_at_every_testpoint, 0U }, { "stale_decision", stale_decision, 0U }, { "xgate_off_init_fails_safe", xgate_off_init_fails_safe, 0U },
    { "channel_not_routed", channel_not_routed, 0U }, { "rx_event_carries_all_eight_bytes", rx_event_carries_all_eight_bytes, 0U },
    { "stale_decision_puts_nothing_on_the_bus", stale_decision_puts_nothing_on_the_bus, 0U }, { "sleep_drops_the_events_still_in_the_ring", sleep_drops_the_events_still_in_the_ring, 0U },
    { "the_tick_backlog_is_counted", the_tick_backlog_is_counted, 0U }, { "a_late_xgate_tick_thread_is_counted", a_late_xgate_tick_thread_is_counted, 0U },
    { "a_timeout_armed_during_a_replay_ignores_older_ticks", a_timeout_armed_during_a_replay_ignores_older_ticks, 0U }, { "xgie_off_init_fails_safe", xgie_off_init_fails_safe, 0U },
    { "shared_blocks_at_odd_addresses_are_refused", shared_blocks_at_odd_addresses_are_refused, 0U }, { "hal_constants_match_the_manual", hal_constants_match_the_manual, 0U },
};

int main(int argc, char **argv)
{
    (void)IDS;
    (void)frame_is;
    (void)not_run_s12_only;
    (void)blk;
    (void)total;
    return run_main(argc, argv, scenarios, (unsigned)(sizeof(scenarios) / sizeof(scenarios[0])));
}
