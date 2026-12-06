<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Tests of the S08PA SCI port (`ports/s08pa-sci/`): the part's register models, and the port on them

Two things are tested here: the **host model of the part** the port runs on, and **the port on that model**. The models are register-level models of the MC9S08PA16's SCI0 and SCI1, MTIM0, their clock gates and the device id, written from the MC9S08PA16 Reference Manual (Rev. 3,
04/2020). Host only: no hardware and no vendor compiler.

## Run

```sh
python3 -I -m unittest discover -s tests -p 'test_port_s08pa_sci.py'                # all of it through the wrapper (a few minutes: the bench sweep)
python3 -I -m unittest discover -s tests/ports/s08pa-sci -p 's08_model_tests.py'   # the models only
python3 -I -m unittest discover -s tests/ports/s08pa-sci -p 's08_port_tests.py'    # the port only
python3 -I tools/check_port.py s08pa-sci                                           # the port check, with this suite
```

(The file is not named `test_*.py` and a hyphenated directory is no package, so `tests/test_port_s08pa_sci.py` is the short entry that imports its classes, as for the
other port suites.) The C program can also be run by hand: build `sim/s08pa_model.c` and `c/model_tests.c` with `-Isim`, then `model_tests all`, `model_tests list` or
`model_tests NAME`.

## What the models are

* **The SCI** (RM chapter 15), on an RT clock of BUSCLK / BR (16 per bit): the 13-bit divisor with `SBR12..8` latched by the write of `BDL`, the generator off until `RE` or
  `TE` is first set; the receiver's start-bit search (a 0 after three 1s, RT3/RT5/RT7 verify), majority sampling at RT8/RT9/RT10, `NF`, `FE`, `OR`, `RAF`, `RXEDGIF`,
  `RXINV`, 9-bit data and two stop bits for the frame and break lengths; the status-then-data clearing of `S1`, write-1-to-clear of `LBKDIF` and `RXEDGIF`; **the LIN break
  detector**: with `LBKDE` set, `RDRF` and `FE` never set and `LBKDIF` comes after 11 + M + SBNS dominant bit times; without it a break is a character `0x00` with `FE`; after
  a break the receiver waits for a high line; **the transmitter**: the preamble of `TE`, data with `TDRE`/`TC`, `SBK` breaks of table 15-3 (`BRK13`, `M`, `SBNS`), a
  second break while `SBK` stays 1, `TXINV`, a write of `SCIx_D` without the read of `SCIx_S1` first not sent.
* **The line**: bus = TxD pin AND what the other nodes drive; RxD = the bus (a non-inverting transceiver board that echoes the bus, or with `s08m_set_echo(0)` one that
  does not). A monitor records every dominant stretch in bus clocks. **There is no bit-error flag** in the model because there is none on the part: a test drives a bit
  dominant under the node's own byte and shows that only the comparison of the echo with the byte sent finds it.
* **A bench of byte slots** (`s08m_set_rx_external`, `s08m_rx_feed`): for the lite bench, whose bus carries breaks, bytes and pulses rather than levels, an SCI's
  receiver takes its input from what the bench delivers, played as RT samples through the same receiver, `RXEDGIF` and `RXINV`, at the moment the bus delivers it;
  the transmitter and MTIM0 run as before. The bit-level line stays the model of record for the port's own cases.
* **MTIM0** (RM chapter 13): the bus clock through the prescaler (divide by 1 to 256; other `PS` values by 256), modulo and free-running modes, `TOF` on the wrap to 0,
  its two-step clear (an overflow between the read and the write keeps it set), `TRST`, the `MOD` write clearing the count and `TOF`; `TSTP` set out of reset.
* **Clock gates** (`SCG_C1` MTIM0, `SCG_C3` SCI0 and SCI1; RM 8.7): a gated module stands still and an access to it is counted. **Device id**: `SYS_SDIDH`/`SYS_SDIDL`
  report the id the test gives (0x042 for the PA16, 0x040 for the PA32 and PA60).
* **The register bus** refuses every address these modules do not have on the PA16 (SCI2 and MTIM1 exist only on the larger parts) and counts reads and writes per
  address, for the port's tests to come ("the port touched only ...").

**Rule checks** (counted, for the port's tests to assert as zero): writes to `SCIx_D` that were dropped, characters lost while `FE` stayed set or to overrun, `TOIE` set while
`TOF` was 1, accesses to a gated module, and bits set that the model does not model.

**Not modelled**: resynchronisation on edges inside a character (a character is sampled on the RT grid of its start edge), loop and single-wire modes, receiver wake-up
(`RWU`, `WAKE`, `RWUID`), the `IDLE` flag and `ILT`, parity, the MTIM's other clock sources, stop and wait modes, instruction time and interrupt latency (no CPU is
modelled), analog behaviour of the line.

**Readings of the manual a part must settle** (`ports/s08pa-sci/DESIGN.md` section 10): the model takes the conservative one and `s08m_set_options()` selects the other:
`S08M_OPT_LBKDE_COUNTS_ONGOING_LOW` (A1: `LBKDE` set during a low that is already on the line counts it) and `S08M_OPT_LBKDIF_WITHOUT_LBKDE` (A3: `LBKDIF` at the 10-bit
length with `LBKDE` = 0).

| file | what |
|---|---|
| `sim/s08pa_model.h`, `sim/s08pa_model.c` | the models; the header carries the register facts, compared with the facts table of `ports/s08pa-sci/DESIGN.md` section 2 |
| `c/model_tests.c` | the cases: register facts and the memory map, the address map, status registers, the divisor latch, baud divisors at 8, 16 and 20 MHz, framing, overrun, noise, a false start, ±3 % and ±6 to 8 % bit rates, `RXINV`, `RXEDGIF`, `RAF`, the 11-bit threshold of `LBKDE` and its lengths with `M` and `SBNS`, `LBKDE` hiding bytes, a break without `LBKDE`, a header received after `LBKDIF` with a one-bit and a 9/16-bit delimiter, a cut frame under both readings of A1, the transmitter's byte shape and preamble, the `SCIx_S1` read before `SCIx_D`, the eight break lengths of table 15-3, a held `SBK`, `TXINV`, the echo read back, a bit error and a stop-bit collision in the echo, no echo, the wake-up pulse sent and the wake threshold received, and MTIM0's reset state, 500 µs at three clocks, the `TOF` clear, `MOD` and `TRST`, free-running and the prescaler's top, the `TOIE` rule, the clock gates, the interrupt lines, the device id |
| `sim/s08_host.c`, `sim/s08_host.h`, `sim/linp_host_s08pa.h` | the CPU around the port on the host: the I bit, the three vectors the port uses with the HCS08's priority, the port's routines run as the part runs them (I set, never nested), and the register bus the port's hardware layer reaches under `LINP_TARGET_HOST` |
| `c/port_tests.c` | the port's own cases on the model's bit-level line (another node driven bit by bit, a stand-in for the lite core that decides from inside the PID event): the registers after init, the refusals (gates, instance, rate, role), the break window (`LBKDIF` at 11 bit times, a 10.25-bit low ignored, `LBKDE` set again at an ignore), a frame received and one sent with every echo compared, a bit error under the node's byte, no echo, an ignored frame's bytes hidden, a cut frame under both readings of A1, an overrun that lets the frame run on, the wake-up thresholds and the pulse sent (also with a tick that falls due inside the wake-up op), a break-length low where the sync is due, init with a stale break flag, deinit leaving the SCI quiet, the tick, the activity poll, the registers touched, an inverting path kept. Built at 8, 16 and 20 MHz, at 8388608 and 16777216 Hz (a PA32/PA60 at 32.768 kHz: our divisor fast and slow against the other node) and at 16588800 Hz (a reference trimmed to 32.4 kHz: divisor 54, exact), on SCI0 and SCI1, with and without the common counter set; checks come one idle bit after the other node's last byte, and the tick's period is derived from `LINP_BUS_HZ` |
| `c/s08_hybrid.c` | the lite bench's driver with the responder on the port: the bench's breaks, bytes and pulses played into the model's receiver as RT samples, the port's bytes on the bench's slots, the two routines taken with a latency, MTIM0's routine as the core's tick; the model's rule checks printed at exit |
| `s08_port_tests.py` | the port suite: every lite bench scenario with the responder on the port (both first-header settings but one, at 0, 25 and 100 us, plain and sanitized, the rule checks at zero), the port's cases in every variant (strict and sanitized), and the RAM budget (one 22-byte object, 206 bytes with the measured core) |
| `portspec.toml` | the port check's view of the port (`tools/check_port.py`) |
| `s08_model_tests.py` | runs every case on its own with strict flags and again under ASan and UBSan; checks the case list, the design's facts table against the header, and that `ports/s08pa-sci/` holds what its manifest ships |
