/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Review probe: links the three wrappers; stands in for the lite core's two entries. Prints the block size. */
#include <stdio.h>
#include "linp_s08x_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#include "linp_shared.h"
#include "lite_seam.h"
unsigned char probe_regs[8];
unsigned char probe_irq;
void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data) { (void)ifc; (void)ev; (void)id; (void)n; (void)data; }
void lite_timeout_tick(void) {}
int main(void) { printf("block %u bytes; init %u\n", (unsigned)sizeof(linp_inst_t), (unsigned)lite_port_init(0U, 0U, 19200U, LITE_ROLE_RESPONDER)); return 0; }
