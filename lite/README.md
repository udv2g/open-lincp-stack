<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lite/ - lin-cp-lite, the minimal LIN-CP core (track B)

Written from `spec/lite-core.md`, `spec/lincp-profile.md`, `spec/interface-names.md`, `spec/model.md`, `spec/config.md` and the engine vocabulary of
`ports/common/engine/include/linp_shared.h`. `DESIGN.md` is the design, the declared differences from the open core and the
measured budgets.

| File | |
|---|---|
| `include/lite_seam.h` | **the seam a port implements**: operations down (`lite_port_*`), events and ticks up (`lite_event`, `lite_timeout_tick`), the critical-section pair |
| `include/lite_api.h` | the application interface: `l_sys_init`, `l_ifc_init`, `l_sch_set`, `l_sch_tick`, `l_ifc_wake_up`, `l_ifc_read_status`, the node state, what the generated accessors call |
| `include/lite_core.h`, `include/lite_types.h` | the types of the generated tables and of the state; the integer types |
| `src/lite_core.c` | the core |

The tables come from the generator (`core.kind = "lite"`, `docs/GENERATOR.md`). Host build (C90): `cc -std=c90 -pedantic -Wall -Wextra -Wconversion -Werror -Ilite/include -I<generated dir> -c lite/src/lite_core.c`.
The lite core was reviewed in November 2026 (the lite core's review): its harness and kill scenarios are in `tests/review/lite/` and its reproducers are `tests/review/repro_RV-LC-*.py`.
Tests: `tests/test_lite*.py`. A port adapter is a thin translation of the engines' `LINP_OP_*` / `LINP_EV_*` to the seam: `DESIGN.md` section 10 says what it must do.
