/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_flexcomm.h - the hardware layer of the LPC55 FLEXCOMM port: the VIRTUAL SCI VIEW the shared byte engine is given (DESIGN.md section 2), the part table, the time base, and the
 * macros the shared sources use, defined in terms of
 *   - six functions of src/linp_hal_flexcomm.c that give the engine its three registers (SR1, ASR1, DRL) and its three register sequences (initialise, break, switch off) from the
 *     FLEXCOMM USART's FIFO, status and control registers,
 *   - the tick timer, the NVIC and the critical section (the same file),
 *   - a plain 32-bit register access, which the host build maps onto the register-level models of tests/ports/lpc55-flexcomm/sim/ (linp_host.h).
 * The engine names the three virtual registers and the flags below and nothing else about the USART; the flag names and numbers are those of the S12 SCI it was written for.
 */
#ifndef LINP_HAL_FLEXCOMM_H
#define LINP_HAL_FLEXCOMM_H

#include <stdint.h>

#if !defined(LINP_TARGET_HOST)
/* ---- a target build takes the part's module bases and interrupt numbers by the names of the SDK's device header (docs/PORT-CONTRACT.md 2.3): fsl_device_registers.h of the
   project's MCUXpresso SDK, which selects the part's header (LPC55S36.h for the LPC553x family) from the project's CPU macro, used where the SDK is installed.
   The part table (linp_part_lpc5536.h) stays for the host models; src/linp_hal_flexcomm.c checks at compile time that it agrees with the header. ---- */
#include "fsl_device_registers.h"
#if !defined(SYSCON_BASE) || !defined(IOCON_BASE)
#error "the SDK's device header names no SYSCON_BASE or IOCON_BASE: fsl_device_registers.h must select an LPC55 part (the project's CPU macro)"
#endif
#define LINP_SYSCON_BASE ((unsigned long)SYSCON_BASE)
#define LINP_IOCON_BASE ((unsigned long)IOCON_BASE)
#endif

#include "linp_regs_lpc553x.h"
#include "linp_part_lpc5536.h"
#include "linp_board.h"

/* ---- the engine's view: three virtual registers, offsets and flags as the S12 SCI's (SCI-DESIGN 1.4). What each is made of is DESIGN.md section 2. ---- */
#define LINP_SCI_ASR1 0x00U          /* BKDIF (a break was seen), BERRIF (the echo watchdog: nothing came back), RXEDGIF (never set) */
#define LINP_SCI_SR1 0x04U           /* RDRF (the FIFO holds an entry), OR (the FIFO overflowed), NF and FE of the entry at the head */
#define LINP_SCI_DRL 0x07U           /* read: remove one entry and return its data; write: one byte to the transmit FIFO */
#define LINP_SR1_RDRF 0x20U
#define LINP_SR1_OR 0x08U
#define LINP_SR1_NF 0x04U
#define LINP_SR1_FE 0x02U
#define LINP_ASR1_RXEDGIF 0x80U
#define LINP_ASR1_BERRIF 0x02U
#define LINP_ASR1_BKDIF 0x01U

/* ---- the time base. The engine and the CPU side time-stamp with a 16-bit counter that runs at 24 MHz (linp_cpu.c checks LINP_TCNT_PER_TICK against it). The CTIMER counts at its own rate,
   LINP_CTIMER_HZ divided by the prescaler; LINP_TIME16() is the counter scaled to 24 MHz-equivalent counts, which needs the scale to be a whole number (DESIGN.md section 5.6). ---- */
#if LINP_CTIMER_HZ == 0UL
#error "LINP_CTIMER_HZ is the CTIMER's function clock in Hz"
#endif
#if (LINP_CTIMER_HZ % 24000000UL) == 0UL
#define LINP_TC_PR ((LINP_CTIMER_HZ / 24000000UL) - 1UL)     /* the prescaler register: the counter runs at 24 MHz */
#define LINP_TC_SCALE 1UL
#elif (24000000UL % LINP_CTIMER_HZ) == 0UL
#define LINP_TC_PR 0UL
#define LINP_TC_SCALE (24000000UL / LINP_CTIMER_HZ)          /* 12 MHz: 2 */
#else
#error "LINP_CTIMER_HZ must be a multiple of 24 MHz or a whole fraction of it (24, 12, 8, 6, 4, 3, 2, 1 MHz): the engine's time stamp is a 24 MHz counter (DESIGN.md section 5.6)"
#endif
#define LINP_TC_HZ (LINP_CTIMER_HZ / (LINP_TC_PR + 1UL))                      /* the counter's rate in Hz */
#define LINP_TC_PER_TICK ((LINP_TC_HZ / 1000000UL) * (unsigned long)LINP_TICK_US)   /* counter counts per tick */
#define LINP_TC_PER_BIT (LINP_TC_HZ / 19200UL)                                /* counter counts per bit time at 19.2 kbit/s (625 at 12 MHz) */
#if defined(LINP_TARGET_HOST)
#define LINP_CT_BASE LINP_PART_CT_BASE(LINP_TICK_CTIMER)
#define LINP_CT_IRQ LINP_PART_CT_IRQ(LINP_TICK_CTIMER)
#define LINP_FC_BASES LINP_PART_FC_BASES
#define LINP_FC_IRQ(n) LINP_PART_FC_IRQ(n)
#else
/* the part's modules by the SDK's names: a Flexcomm module a LIN slot uses, or the tick's CTIMER, that the part lacks stops the build */
#define LINP_FC_CAT3(a, b, c) a##b##c
#define LINP_FC_NAME3(a, b, c) LINP_FC_CAT3(a, b, c)
#define LINP_CT_BASE ((unsigned long)LINP_FC_NAME3(CTIMER, LINP_TICK_CTIMER, _BASE))     /* LINP_TICK_CTIMER is a plain number (0 to 4) */
#define LINP_CT_IRQ ((unsigned)LINP_FC_NAME3(CTIMER, LINP_TICK_CTIMER, _IRQn))
#if ((LINP_TICK_CTIMER == 0) && !defined(CTIMER0_BASE)) || ((LINP_TICK_CTIMER == 1) && !defined(CTIMER1_BASE)) || ((LINP_TICK_CTIMER == 2) && !defined(CTIMER2_BASE)) || \
    ((LINP_TICK_CTIMER == 3) && !defined(CTIMER3_BASE)) || ((LINP_TICK_CTIMER == 4) && !defined(CTIMER4_BASE))
#error "LINP_TICK_CTIMER: the tick's CTIMER is not on the part that the SDK's device header selects (it names no CTIMER<n>_BASE)"
#endif
#define LINP_FC_USES(n) ((LINP_SCI0_ENABLED && ((LINP_SLOT0_FLEXCOMM) == (n))) || (LINP_SCI1_ENABLED && ((LINP_SLOT1_FLEXCOMM) == (n))) || \
                         (LINP_SCI2_ENABLED && ((LINP_SLOT2_FLEXCOMM) == (n))))
#if defined(FLEXCOMM0_BASE)
#define LINP_FC_SDK_BASE0 ((unsigned long)FLEXCOMM0_BASE)
#define LINP_FC_SDK_IRQ0 ((unsigned)FLEXCOMM0_IRQn)
#elif LINP_FC_USES(0)
#error "a LIN slot's Flexcomm module 0 is not on the part that the SDK's device header selects (it names no FLEXCOMM0_BASE)"
#else
#define LINP_FC_SDK_BASE0 0UL
#define LINP_FC_SDK_IRQ0 0U
#endif
#if defined(FLEXCOMM1_BASE)
#define LINP_FC_SDK_BASE1 ((unsigned long)FLEXCOMM1_BASE)
#define LINP_FC_SDK_IRQ1 ((unsigned)FLEXCOMM1_IRQn)
#elif LINP_FC_USES(1)
#error "a LIN slot's Flexcomm module 1 is not on the part that the SDK's device header selects (it names no FLEXCOMM1_BASE)"
#else
#define LINP_FC_SDK_BASE1 0UL
#define LINP_FC_SDK_IRQ1 0U
#endif
#if defined(FLEXCOMM2_BASE)
#define LINP_FC_SDK_BASE2 ((unsigned long)FLEXCOMM2_BASE)
#define LINP_FC_SDK_IRQ2 ((unsigned)FLEXCOMM2_IRQn)
#elif LINP_FC_USES(2)
#error "a LIN slot's Flexcomm module 2 is not on the part that the SDK's device header selects (it names no FLEXCOMM2_BASE)"
#else
#define LINP_FC_SDK_BASE2 0UL
#define LINP_FC_SDK_IRQ2 0U
#endif
#if defined(FLEXCOMM3_BASE)
#define LINP_FC_SDK_BASE3 ((unsigned long)FLEXCOMM3_BASE)
#define LINP_FC_SDK_IRQ3 ((unsigned)FLEXCOMM3_IRQn)
#elif LINP_FC_USES(3)
#error "a LIN slot's Flexcomm module 3 is not on the part that the SDK's device header selects (it names no FLEXCOMM3_BASE)"
#else
#define LINP_FC_SDK_BASE3 0UL
#define LINP_FC_SDK_IRQ3 0U
#endif
#if defined(FLEXCOMM4_BASE)
#define LINP_FC_SDK_BASE4 ((unsigned long)FLEXCOMM4_BASE)
#define LINP_FC_SDK_IRQ4 ((unsigned)FLEXCOMM4_IRQn)
#elif LINP_FC_USES(4)
#error "a LIN slot's Flexcomm module 4 is not on the part that the SDK's device header selects (it names no FLEXCOMM4_BASE)"
#else
#define LINP_FC_SDK_BASE4 0UL
#define LINP_FC_SDK_IRQ4 0U
#endif
#if defined(FLEXCOMM5_BASE)
#define LINP_FC_SDK_BASE5 ((unsigned long)FLEXCOMM5_BASE)
#define LINP_FC_SDK_IRQ5 ((unsigned)FLEXCOMM5_IRQn)
#elif LINP_FC_USES(5)
#error "a LIN slot's Flexcomm module 5 is not on the part that the SDK's device header selects (it names no FLEXCOMM5_BASE)"
#else
#define LINP_FC_SDK_BASE5 0UL
#define LINP_FC_SDK_IRQ5 0U
#endif
#if defined(FLEXCOMM6_BASE)
#define LINP_FC_SDK_BASE6 ((unsigned long)FLEXCOMM6_BASE)
#define LINP_FC_SDK_IRQ6 ((unsigned)FLEXCOMM6_IRQn)
#elif LINP_FC_USES(6)
#error "a LIN slot's Flexcomm module 6 is not on the part that the SDK's device header selects (it names no FLEXCOMM6_BASE)"
#else
#define LINP_FC_SDK_BASE6 0UL
#define LINP_FC_SDK_IRQ6 0U
#endif
#if defined(FLEXCOMM7_BASE)
#define LINP_FC_SDK_BASE7 ((unsigned long)FLEXCOMM7_BASE)
#define LINP_FC_SDK_IRQ7 ((unsigned)FLEXCOMM7_IRQn)
#elif LINP_FC_USES(7)
#error "a LIN slot's Flexcomm module 7 is not on the part that the SDK's device header selects (it names no FLEXCOMM7_BASE)"
#else
#define LINP_FC_SDK_BASE7 0UL
#define LINP_FC_SDK_IRQ7 0U
#endif
#define LINP_FC_BASES                                                                                                                              \
    {                                                                                                                                              \
        LINP_FC_SDK_BASE0, LINP_FC_SDK_BASE1, LINP_FC_SDK_BASE2, LINP_FC_SDK_BASE3, LINP_FC_SDK_BASE4, LINP_FC_SDK_BASE5, LINP_FC_SDK_BASE6, LINP_FC_SDK_BASE7 \
    }
/* a module the header has (base not 0) agrees with the part table in its base and interrupt number (the compile-time checks of src/linp_hal_flexcomm.c) */
#define LINP_FC_AGREE(n, b, i) (((b) == 0UL) || (((b) == LINP_PART_FC_BASE(n)) && ((unsigned)(i) == (unsigned)LINP_PART_FC_IRQ(n))))
#define LINP_FC_IRQ(n) (((n) == 0U) ? LINP_FC_SDK_IRQ0 : (((n) == 1U) ? LINP_FC_SDK_IRQ1 : (((n) == 2U) ? LINP_FC_SDK_IRQ2 : (((n) == 3U) ? LINP_FC_SDK_IRQ3 : \
                        (((n) == 4U) ? LINP_FC_SDK_IRQ4 : (((n) == 5U) ? LINP_FC_SDK_IRQ5 : (((n) == 6U) ? LINP_FC_SDK_IRQ6 : LINP_FC_SDK_IRQ7)))))))
#endif

/* ---- the slots. A "channel" of the shared sources is a slot here (the S12 port's is a vector number); the shared blocks are named SCI0 to SCI2. ---- */
#define LINP_CH_SCI0 0U
#define LINP_CH_SCI1 1U
#define LINP_CH_SCI2 2U
/* The register block of a slot is the Flexcomm module number: a token that fits the shared block's 16-bit `base` field, decoded by the HAL (no address is stored there). */
#define LINP_SCI_BASE_OF(s) ((linp_u16)LINP_SLOT_FLEXCOMM_OF(s))
#define LINP_SCI_BASE_OF_INSTANCE(s) LINP_SCI_BASE_OF(s)

/* ---- what the HAL tells the shared sources about this port: the engine runs on the CPU, with no XGATE, no doorbell and no alignment rule ---- */
#define LINP_INIT_REFUSED_ENGINE(c) (((c)->sh == (linp_inst_t *)0))      /* a slot that is not in the build is refused; nothing else can be wrong with the hardware here */
#define LINP_INIT_REFUSED_BLOCKS() (shared_even == 0U)                    /* (shared_even is 1: there is no alignment rule) */
#define LINP_XGIE_SET() 1                                                 /* the diagnostics' `xgie` reads 1: the CPU interrupts are the engine's */
#define LINP_NEED_EVEN_BLOCKS 0
#define LINP_ADDR_SKEW 0UL
#define LINP_CPU_TRIGGER_XGATE() ((void)0)                                /* the commands run now: LINP_CMD_KICK, inside the critical section */
#define LINP_XG_SWT_CLEAR() ((void)0)
#define LINP_CMD_WAIT() ((void)0)                                         /* the ring is empty again when cmd_post returns: it can never be found full */
#define LINP_XG_NOTIFY_CPU(ch) ((void)0)                                  /* the interrupt that ran the engine serves the events itself, right after it (linp_isr_flexcomm.c) */

/* ---- the engine's registers and sequences, made of FLEXCOMM operations (src/linp_hal_flexcomm.c) ---- */
linp_u8 linp_fc_rd8(const linp_inst_t *p, linp_u8 off);
void linp_fc_wr8(const linp_inst_t *p, linp_u8 off, linp_u8 v);
void linp_fc_init(const linp_inst_t *p, linp_u8 sbr_hi, linp_u8 sbr_lo);   /* LINP_SCI_SEQ_INIT: the divisor `sbr` = (hi << 8) | lo, BRGVAL = sbr - 1 */
void linp_fc_break(const linp_inst_t *p);                                   /* LINP_SCI_SEQ_BREAK */
void linp_fc_deinit(const linp_inst_t *p, linp_u8 was_on);                  /* LINP_SCI_SEQ_DEINIT */
#define LINP_RD(p, off) linp_fc_rd8((p), (off))
#define LINP_WR(p, off, v) linp_fc_wr8((p), (off), (linp_u8)(v))
#define LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo) linp_fc_init((p), (sbr_hi), (sbr_lo))
#define LINP_SCI_SEQ_BREAK(p) linp_fc_break(p)
#define LINP_SCI_SEQ_DEINIT(p, was_on) linp_fc_deinit((p), (linp_u8)(was_on))

/* ---- the tick timer, the NVIC and the critical section ---- */
void linp_hal_tick_start(linp_u16 load);               /* start the 500 us tick (the CTIMER's MR0); `load` is the shared sources' bus-cycle figure and is not used */
void linp_hal_tick_ack(void);                          /* acknowledge the tick and arm the next one from its own last value */
void linp_hal_irq_route_setup(void);                   /* the NVIC priority of the tick, once */
void linp_hal_irq_route_sci(linp_u8 slot);             /* per LIN_DRV_Init: pads, clock, reset, function select, NVIC priority and enable of the slot's module */
linp_u8 linp_hal_irq_level(linp_u8 slot);              /* the NVIC priority of the slot's interrupt as the hardware has it */
uint8_t linp_hal_irq_save(void);                       /* PRIMASK: read it and set it */
void linp_hal_irq_restore(uint8_t saved);
#define LINP_PIT0_SETUP(load) linp_hal_tick_start((linp_u16)(load))
#define LINP_XG_PIT_ACK() linp_hal_tick_ack()
#define LINP_IRQ_ROUTE_SETUP() linp_hal_irq_route_setup()
#define LINP_IRQ_ROUTE_SCI(ch) linp_hal_irq_route_sci((linp_u8)(ch))
#define LINP_IRQ_LEVEL_OF(sci) linp_hal_irq_level((linp_u8)(sci))

/* The two entry points of the shared CPU side that the interrupt routines call. Declared here so that linp_cpu.c, which includes this header before it defines them, has a prototype in a
   target build too (the host header declares them as well; the declarations agree). */
void linp_cpu_handoff(void);                           /* serve the events the engine posted, as the core's callbacks */
void linp_cpu_tick(void);                              /* the core's timeout service once per tick the engine counted */

/* ---- what the interrupt routines need (src/linp_isr_flexcomm.c) ---- */
uint32_t linp_hal_tick_flags(void);                    /* the tick CTIMER's interrupt flags (IR) */
#define LINP_TICKF_TICK 0x1UL                          /* the tick's match (MR0) */
void linp_hal_oneshot_service(uint32_t ir);            /* the break one-shots (MR1 to MR3) among the flags `ir`: clear them and do what they were armed for */
linp_u8 linp_hal_echo_tick(linp_u8 slot);              /* once per tick: 1 = the slot's echo watchdog has run out (the HAL has cleaned up; run the engine for the slot) */
linp_u8 linp_hal_fc_pending(const linp_inst_t *p);     /* 1 = the slot's module holds an entry, a break change or a virtual bit error the engine has not served */
void linp_hal_note_drain(linp_u8 slot, linp_u8 n);     /* an interrupt needed n calls of the engine: keeps the largest, for the diagnostics */

/* The routines the application's vector table names (src/linp_isr_flexcomm.c, INTEGRATION.md section 3): one per enabled slot, and the tick. They are plain functions: the vector table of the
   application (or its startup file) puts their addresses at the vectors of the Flexcomm modules and of the tick CTIMER, FLEXCOMM<n>_IRQ and CTIMER<m>_IRQ. */
#if LINP_SCI0_ENABLED
void LINP_isr_fc0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_fc1(void);
#endif
#if LINP_SCI2_ENABLED
void LINP_isr_fc2(void);
#endif
void LINP_isr_tick(void);

/* The HAL's own diagnostics (DESIGN.md 5.3, 5.4): what it dropped or noted. Separate from the engine's counters, which the HAL cannot touch. */
typedef struct
{
    linp_u16 brk_late;     /* a break first seen with the FIFO not empty and the break already over: the order of the break and the bytes is lost */
    linp_u16 brk_char;     /* entries discarded as a break's own character (LINP_FC_BREAK_CHAR) */
    linp_u16 tx_drop;      /* bytes dropped because the transmit FIFO was full (the engine never sends that many) */
    linp_u16 wd_fire;      /* echo watchdog expiries: a virtual bit error was raised */
    linp_u16 brk_clr;      /* TXBRKEN cleared by the backstop timer, not by the end of the break */
    linp_u16 brk_wait_max; /* LINP_FC_BREAK_CHAR: the longest wait for a break's flag after its character, in counter counts */
    linp_u16 brk_wait_miss;/* LINP_FC_BREAK_CHAR: waits that ended without the flag (the zero character was a framing error) */
    linp_u8 drain_max;     /* most calls of the engine one interrupt needed */
    linp_u8 clk_fail;      /* clock dividers that did not read back as written (a write lost, a configuration frozen, DESIGN.md O-5): this slot's Flexcomm divider, and the tick CTIMER's on every slot; the tick timer is then not started */
} linp_fc_diag_t;
const linp_fc_diag_t *linp_fc_diag(linp_u8 slot);

#if LINP_FC_TRACE_DEPTH > 0
/* The bring-up trace (linp_flexcomm_config.h): kinds 1 = STAT read by the virtual ASR1 (val = STAT), 2 = the head of the receive FIFO seen by the virtual SR1 (val = FIFORDNOPOP), 3 = an entry removed
   (val = FIFORD), 4 = a byte written to the transmit FIFO, 5 = a break started, 6 = an entry discarded as a break's character (val = FIFORDNOPOP); `tc` is the CTIMER's counter, `slot` the slot. */
typedef struct
{
    uint32_t tc;
    uint32_t val;
    linp_u8 kind;
    linp_u8 slot;
} linp_fc_trace_t;
void linp_fc_trace_arm(void);                          /* forget the trace and record the next LINP_FC_TRACE_DEPTH events */
const linp_fc_trace_t *linp_fc_trace(linp_u16 *count); /* what was recorded */
#endif

#if defined(LINP_TARGET_HOST)
/* ---- host models: the registers, the CPU's interrupt mask, the engine's entry (tests/ports/lpc55-flexcomm/sim/) ---- */
#include "linp_host.h"
#define LINP_R32(a) linp_host_bus_rd32((uint32_t)(a))
#define LINP_W32(a, v) linp_host_bus_wr32((uint32_t)(a), (uint32_t)(v))
#define LINP_IRQ_SAVE(sv) ((sv) = linp_hal_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_hal_irq_restore(sv)
#define LINP_TESTPOINT(n) linp_host_testpoint(n)
#define LINP_SPIN(ns) ((void)linp_host_spin_ns(ns))        /* a bounded poll lets time pass on the host's models */
#define LINP_CMD_KICK() linp_host_engine_cmd()        /* the model marks the engine as running, checks ownership at its boundaries, and calls linp_engine_cmd() */
#define LINP_FHL() linp_host_fhl()                    /* first header after a wake-up break lost: a run-time switch on the host, so both settings are tested */
#define LINP_TEST_INSTANCE_OK(sci) linp_host_instance_ok(sci)
#define LINP_TEST_BIND(sci, st) linp_host_bind((sci), (st))
#define LINP_TEST_BIND_CB(sci, cb) linp_host_bind_cb((sci), (cb))
#define LINP_TEST_NOTE_EVENT(sci, ev) linp_host_note_event((sci), (ev))
#define LINP_TEST_NOTE_ACTIVITY(sci) linp_host_note_activity(sci)      /* the bench counts the tick's activity report as a byte's event, not as a timeout */
#define LINP_ENGINE_ENTER() linp_host_engine_enter()
#define LINP_ENGINE_LEAVE() linp_host_engine_leave()
#define LINP_TEST_VREG(p) linp_host_vreg_access((unsigned)(p)->sci)       /* the engine's registers and sequences are used from the engine only: the model counts any other use */
void linp_fc_host_reset(void);                /* the host build's vb_reset(): the HAL's state and diagnostics back to zero */
#else
/* ---- the part ---- */
#define LINP_R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define LINP_W32(a, v) (*(volatile uint32_t *)(uintptr_t)(a) = (uint32_t)(v))
#define LINP_IRQ_SAVE(sv) ((sv) = linp_hal_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_hal_irq_restore(sv)
#define LINP_TESTPOINT(n) ((void)0)
#define LINP_SPIN(ns) ((void)0)
#define LINP_CMD_KICK() linp_engine_cmd()
#define LINP_TEST_BIND(sci, st) ((void)0)
#define LINP_TEST_BIND_CB(sci, cb) ((void)0)
#define LINP_TEST_NOTE_EVENT(sci, ev) ((void)0)
#define LINP_TEST_NOTE_ACTIVITY(sci) ((void)0)
#define LINP_ENGINE_ENTER() ((void)0)
#define LINP_ENGINE_LEAVE() ((void)0)
#define LINP_TEST_VREG(p) ((void)0)
#endif

/* The time stamp: the counter of the tick's CTIMER scaled to 24 MHz-equivalent counts, low 16 bits. A read of the counter, not a call into the model, on the host too. */
#define LINP_TIME16() ((linp_u16)(LINP_R32(LINP_CT_BASE + LINP_CT_TC) * LINP_TC_SCALE))

#endif /* LINP_HAL_FLEXCOMM_H */
