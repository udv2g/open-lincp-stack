/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08_host.h (tests/ports/s08pa-sci/sim) - the CPU around the S08PA port on the host (s08_host.c): one interrupt level (the I bit), the vectors the port uses with the
 * HCS08's fixed priority (the higher vector address first: Vmtim0 0xFFD8, Vsci0rxd 0xFFCE, Vsci1rxd 0xFFC8), and the port's routines run as the part runs them:
 * I set on entry, never nested. Every register access of the port goes through it to the model, so a test or a bench can see what the port touched.
 * No instruction time is modelled: a routine runs in zero time at the moment it is taken.
 */
#ifndef S08_HOST_H
#define S08_HOST_H

#define S08H_SRC_MTIM0 0U
#define S08H_SRC_SCI0_RX 1U
#define S08H_SRC_SCI1_RX 2U
#define S08H_NSRC 3U

typedef struct
{
    void (*sync)(void);                                   /* bring the model to the present before an access (a bench); 0: the test advances it */
    void (*kick)(void);                                   /* an interrupt may have become takeable (a register written, the I bit cleared) */
    void (*on_data_write)(unsigned sci, unsigned v);      /* SCIx_D written and taken by the transmitter (TDRE was read) */
    unsigned (*fhl)(void);                                /* the first-header switch, LINP_FHL() */
} s08h_hooks_t;

void s08h_reset(unsigned long bus_hz);                    /* the part's power-on reset (the model's, the CPU's: I set as out of reset is not modelled, I clear), the engine block off */
void s08h_set_hooks(const s08h_hooks_t *h);
unsigned s08h_pending(void);                              /* bit i: the request line of source i is asserted */
unsigned long s08h_other_requests(void);                  /* times a line the port leaves disabled was seen asserted (the SCIs' error and transmit vectors, RXEDGIE) */
int s08h_can_take(void);                                  /* I clear and no routine running */
void s08h_take(unsigned src);                             /* run that source's routine now (the test or bench decided it may) */
unsigned s08h_dispatch(void);                             /* take every pending interrupt, highest first, while the CPU would; how many ran */
void s08h_run(unsigned long cycles);                      /* advance the model cycle by cycle, taking an interrupt once its line has been up for the entry time: for the port's own tests */
void s08h_set_entry_cycles(unsigned long cycles);         /* that entry time (the CPU's stacking and the routine's way to its first register access); kept across s08h_reset */
unsigned long s08h_runs(unsigned src);
int s08h_in_isr(void);
int s08h_ibit(void);
unsigned long s08h_accesses_outside_isr(void);            /* SCI register accesses of the port made outside its routines */

#endif /* S08_HOST_H */
