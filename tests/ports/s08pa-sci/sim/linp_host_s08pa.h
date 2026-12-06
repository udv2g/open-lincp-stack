/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_host_s08pa.h (tests/ports/s08pa-sci/sim) - what the S08PA port's hardware layer (ports/s08pa-sci/include/linp_hal.h) calls under LINP_TARGET_HOST: the
 * register bus of the part's model (s08pa_model.c), by address, and the CPU's I bit (s08_host.c). Never part of a firmware build.
 */
#ifndef LINP_HOST_S08PA_H
#define LINP_HOST_S08PA_H

unsigned char linp_host_s08_rd8(unsigned addr);
void linp_host_s08_wr8(unsigned addr, unsigned v);
unsigned char linp_host_s08_irq_save(void);         /* the CCR's I bit (0x08) before, then SEI */
void linp_host_s08_irq_restore(unsigned char ccr);  /* CLI if it was clear */
unsigned linp_host_s08_fhl(void);                   /* 1: a node woken by a break loses the header that follows (the bench's first-header switch) */

#endif /* LINP_HOST_S08PA_H */
