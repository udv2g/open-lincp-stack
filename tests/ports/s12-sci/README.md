<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Tests of the S12 SCI port (`ports/s12-sci/`)

Host tests: no hardware and no vendor compiler needed. The design is `ports/s12-sci/DESIGN.md`, the integration notes are `ports/s12-sci/INTEGRATION.md`.

## Run

```sh
python3 -I -m unittest discover -s tests -p 'test_port_s12_sci.py'               # all of it through the wrapper, about 10 minutes
python3 -I -m unittest discover -s tests/ports/s12-sci -p 'sci_port_*.py'        # the same, without the wrapper
python3 -I -m unittest discover -s tests/ports/s12-sci -p 'sci_port_checks.py'   # the static checks alone (a second)
python3 -I -m unittest discover -s tests/ports/s12-sci -p 'sci_port_own.py'      # the port's own scenarios, every part (about 1.5 minutes)
python3 -I tests/ports/s12-sci/check_layering.py                                 # the layering lint alone
```

(The files are not named `test_*.py` and a hyphenated directory is no package, so `tests/test_port_s12_sci.py` is a six-line entry that imports their classes: `python3 -I -m unittest discover -s tests` finds this suite through it, as it finds the XGATE port's through `tests/test_port_s12x_xgate.py`.)

## The lite build (`ports/s12-sci/lite/`)

```sh
python3 -I -m unittest discover -s tests -p 'test_port_s12_sci_lite.py'          # the lite build's suite (sci_lite_tests.py), about 10 minutes
python3 -I tools/check_port.py s12-sci --spec tests/ports/s12-sci/portspec-lite.toml   # the port check of the lite build (portspec.toml is the open-core build's)
```

`sci_lite_tests.py` builds the lite bench's programs with `c/lite_secc_hybrid.c` as the driver: every interface of the lite core whose hardware instance is an SCI
of the build runs on the port (the shared engine in direct-call form, the shared lite adapter once per SCI, the build's seam layer and interrupt routines) over the
register model of `sim/` for an MC9S12G96 at 24 MHz, every other interface on the bench's seam driver model. The pair program with its commander on the port (on
SCI2, SCI0, SCI1), the dual-commander program with both commanders on the port (SCI0 and SCI1, SCI1 and SCI0, SCI2 and SCI0), engine latencies 0, 25 and 100 us,
both first-header settings, the sweeps, the register model's TIM channel as the tick instead of the bench's timer, the sanitizers; `NOT_ON_A_PORT` says which
scenarios do not apply and why. The driver checks the shared tick in every run: each interface on the port gets its activity events, and the core's timeout
service runs once per tick, after them. `ports/s12-sci/LITE.md` section 7 is the plan.

## What the host tests are

The sources under test are the real ones, compiled for the host with `-DLINP_TARGET_HOST` and the part's define (`LINP_PART_XET256` or `LINP_PART_G96`): the **byte engine, the CPU side and the seam of `ports/common/engine/`** through the wrappers of `ports/s12-sci/src/`, the port's own `linp_hal_s12sci.c` and `linp_isr_s12sci.c`. They are linked with

* the **bench** of `tests/bench/` (its scenario programs, unmodified), whose virtual LIN bus `vbus.c` is built *without* its own driver model (`-DVB_EXTERNAL_DRIVER`) and with the external-node hook, its own 500 us timer silenced (the models raise the tick); and
* the **register-level models** of `tests/ports/s12-sci/sim/` (`sim.c`): the **S12SCIV5** (registers and flags the port touches, status-then-data clearing, break detect after 10 zero bits, bit-error detect, overrun, the break and wake-up byte shapes; the model of both parts, as their chapters 20 are the same), the **interrupt module of each part** (S12XINTV2: `INT_CFADDR`/`INT_CFDATA`, RQST and levels, the CPU takes a request above its processing level when I is clear, an RTI pass at level 1 holds off what is at or below it; S12SINTV1: no registers at all, served in vector order, a touch of `INT_CFDATA` stops the run), the **tick timer of each part** (the PIT's channels 0 and 1 with auto-reload and merging flags; the TIM's output compare with `TCn`, `TFLG1` clearing by writing 1, `OCPD`, wrap-around matches) and the CPU's I bit. `linp_hal_s12sci.c` runs **as it is** over a register bus (`linp_host_bus_*`) that refuses a register the part does not have.
  The models are driven by the bus model's clock; the latencies are settings (`LINP_SIM_XG_LAT_NS` = extra latency of an SCI's interrupt, `LINP_SIM_CPU_LAT_NS` = latency of every interrupt, `sim_cpu_busy_until` = an RTI pass).

Checks that run all the time (a violation prints a line and stops the run with status 3): **ownership** (the CPU side never writes a field the engine owns and vice versa, compared at every entry and exit of the engine), **register** (the CPU side never touches an SCI register outside the engine), **critical** (the engine is entered only with the I bit set, and never while it runs), **part** (a register the part does not have is not touched).

**What the models do not have**: instruction time (an interrupt takes none, so `dec_max` and `thr_max` read 0); preemption inside code (an interrupt starts between events of the bus model; the one place the code could be preempted, the critical section, is shown closed by `an_interrupt_never_enters_a_critical_section`); stack depth; the real SCI timing (sampling, noise), the real interrupt latency; TDRE and TC are not modelled and the break detector fires after 10 zero bits; the bit-error check is per byte.

| file | what |
|---|---|
| `sci_port_tests.py` | the bench scenarios on the port for **both parts** (pair on SCI2, SCI0/SCI1 pair, dual-commander, dual-responder, commander frame last in buffer, idle windows 4000 and 9999 ms, a build without the engine trace, the G96's small rings and no-trace configurations), the **raised-level build** (LIN interrupts at level 2 above the RTI's 1: doorbell), realistic interrupt latencies, the wake-pulse thresholds, `flag_implies_data`, `sch_start_latency`, `responder_idle_sleep_window` (the bench scenario: three kinds of last frame at three timer phases; the seven kinds of last event of `T:idle_window_from_transition` are not run on the port models), the timeout phase sweep (63 parameter sets, also under latency), sanitized (ASan, UBSan) and live-`DEV_ASSERT` variants |
| `c/port_bench_sci.c`, `sci_port_own.py` | the port's own scenarios: the XGATE port's own scenarios that do not name the XGATE (seam vectors, contract return values, the CPU never touching an SCI register, framing, overrun, noise and bit errors, a real overrun, break length, wake-up pulses 100 us to 6 ms, `l_ifc_init` from sleep, counters at their ceiling, idle restart by a lone byte or break, partial responses, `GetTransmitStatus`) **and** this port's: the part table and the SCI registers typed from the manuals, divisors from each part's clock, the diagnostics per part, a wrong clock, the interrupt levels programmed (S12XINTV2) or the interrupt module untouched (S12SINTV1), a stale XGATE route taken back, a vector the application's table does not name, where the core's callbacks run, the engine never entered unmasked, no interrupt inside a critical section, what an RTI pass costs a byte and what raising the level buys, a held-off tick counted and the rate back, the tick period from the registers, the application's timer bits left alone |
| `check_layering.py`, `sci_port_checks.py` | the layering lint with mutations (the shared sources name no part and no register, the interrupt routines touch neither, a flag cleared by writing 1 is never written with a bit operation, the part tables are complete), the XGATE port's single-writer lint and XGATE-subset check on the shared sources, the configuration errors (no part, two parts, a clock above the part's limit, the G96 raised, a level outside 1 to 7 or below the RTI's, an unknown SCI version) |

**Scenarios that cannot be shown on a port** (`NOT_ON_A_PORT`): `status_and_events_from_the_model` (an auto-baud event; the profile has none, LP-2.1), `rx_data_bytes_are_events` (RV-B-15: it counts the model's per-byte driver events; a port notes bus activity once per timer tick that saw a byte). Scenarios that assert exact times of the bus model run without latency only (`EXACT_TIME`). `wake_pulse_thresholds` of the bench asserts that a node woke *at the pulse's rising edge*, which a UART cannot do; `wake_pulse_uart` covers the same lengths with the UART's timing. The XGATE port's scenarios that name the XGATE (`xgate_off_init_fails_safe`, `channel_not_routed`, `holdoff_overflow`, `tick_replay`, the hand-off latency, `race_at_every_testpoint`, the odd block addresses ...) are compiled with the file and not run: each has a counterpart above.

## Builds with the vendor toolchain

The host suite needs no vendor compiler. The checks of the XGATE port that read a compiler listing or a linker map (`LINTOOLS_XGATE_LISTING`, `LINTOOLS_XGATE_MAP`) are described in `tests/ports/s12x-xgate/README.md`; this port has none of its own. How to build the port into an application project is `ports/s12-sci/INTEGRATION.md`.
