# tests/

Run everything from the repository root:

```sh
sh tools/ci/run_all.sh                      # python3 -I -W error::ResourceWarning -m unittest discover -s tests   (extra arguments are passed on, e.g. -v)
python3 -I -m unittest discover -s tests -p 'test_bench.py'    # one file
```

You need Python 3.11+, `git`, `patch` and `sh`, and a C compiler (`gcc` or `clang`, found on `PATH`) for the compile tests, the host bench and the port suites; `nm` and `size` for a few
object-file checks. Nothing else: no hardware, no vendor compiler, no network, nothing outside this repository. The whole suite takes about twenty minutes on a ten-core machine, longer where the sanitizers run (the two
port suites are its longest parts); every file also runs alone.

**Skips.** A test skips only for something this machine lacks, and says what:

| skip message | meaning |
|---|---|
| `no C compiler found`, `no clang`, `no GNU GCC` | the test needs a compiler (or that one) and `PATH` has none |
| `no sanitizers`, `no compiler with working sanitizers` | the compiler cannot build and run with `-fsanitize=address,undefined` (gcc on macOS cannot); the plain build of the same test still runs |
| `no nm`, `no size`, `no ld`, `no C compiler or nm` | a binutils-style tool is missing |
| `not in this bench`, `sweeps only`, `a scenario of the lite version ...` | a scenario or a test class that belongs to another bench program or to another variant of the same test: expected, not a gap |
| `no XGATE compiler listing`, `no S12X linker map` | optional checks of the files a vendor HC12 or XGATE toolchain writes; set `LINTOOLS_XGATE_LISTING` and `LINTOOLS_XGATE_MAP` to your own build's files to run them |

| Test | What it proves |
|---|---|
| `test_ldf_parser.py` | the fixture parses; every construct outside the LIN-CP profile is rejected as `file:line: unsupported (outside the LIN-CP profile): ...` |
| `test_pid.py` | frame ID -> PID with parity, all 64 IDs, against the values of LIN 2.2A table 2.4 |
| `test_validators.py` | LDF and configuration validators name file and line |
| `test_frames_json.py` | `frames.json` equals hand-checked IDs, PIDs, offsets, flags, schedules; interface ranges are independent |
| `test_names.py` | the application names (interfaces, schedules, signals, frame and signal flags, multi-frame signals) |
| `test_packing.py` | random layouts through the emitted C accessors against a bit-level reference model (`refmodel.py`) |
| `test_determinism.py` | byte-identical output across runs, directories, file names and non-semantic order; banner, SPDX, no timestamps |
| `test_cli.py` | command line, exit status, messages |
| `test_fuzz.py` | seeded mutations, garbage bytes and absurd numbers end in a `file:line` error or a clean result, never a crash or hang |
| `test_bench.py` | the host bench: the generated configuration plus the upstream core, including `upstream/mcux-lin_stack/lowlevel/lin.c` (`patches/` applied in a build copy; a stock-core control) over a virtual LIN bus (`bench/`): schedule timing, wire bytes, fault injection, sleep/wake (every scenario under both settings of the first-header-after-wake switch; the wake-pulse sweep), two interfaces busy at once; see `docs/BENCH.md`. `stage_c_benches.py` stages the C side for a machine without Python |
| `test_config_and_slot_rules.py` | config defaults per role, strict slot rule (boundary vector), go-to-sleep slot, V-13 note, V-17/V-18 J3068 checks, limits, byte-array order, multi-frame plain read rejected |
| `test_time_bases.py` | two time bases (`n = delay / T_decl`, slot length `n * T_act`), `T:legacy_tick_accepted`, `T:go_to_sleep_slot_actual_tick`, exact reading of `time_base_ms`, rounding of `LIN_LIx_TIME_BASE_US`, V-13 around 1 % and once per build, `n = 255` limits, V-17/V-18 on the actual tick |
| `test_generator_rules.py` | the generator's rules under spec revision 4 (RV-ids of `docs/reviews/DEFECTS.md`): LDF syntax rules, V-12a/c for every role, V-15, V-17 near misses, the V-19 realised window, exit status 70, staged output, line numbers of every TOML key form, `-Wconversion` and `-Warray-bounds` clean output, unused bits recessive |
| `test_app_names_header.py` | the application needs only `lin_app_names.h`: a unit that includes it alone compiles with implicit declarations an error, in a commander, a responder and a two-commander build, and the old header fails the same unit (the control); a responder-only build has no `l_sch_set` or `l_sch_tick` |
| `test_inert.py` | inert interfaces: config rules (V-20, V-21), counts, names, handles, compile-and-run |
| `test_const_lists.py` | `const_tables` (LP-11.12): the identifier lists and the driver configurations are emitted const, or mutable with `const_tables = false`; no message from the generated files |
| `test_patches.py` | `patches/` (0001..0008): each applies in order, digests in `SHA256SUMS`, the files are what `tools/patches/build_patches.py` generates, the claim markers refuse a mismatch in both directions, patch 0003's declarations-after-statements and live `DEV_ASSERT`, 0007 (no transport-layer descriptor array without the transport layer) and 0008 (the idle window through timeouts); `upstream/` still matches `upstream/SHA256SUMS` (never edited in place), `core.patches` and the once-per-build V-19 |
| `test_compile.py` | generated files + unmodified `coreapi/` `transport/` `diagnostic/` of the open core compile warning-free under gcc/clang `-std=c99 -Wall -Wextra`; `c/core_harness.c` runs the fixture on the core, also under AddressSanitizer + UBSan; `test_packing.py` uses the same sanitizers |
| `test_port_contract.py` | `T:port_contract_symbols`: core + generated configuration + `stubs/lin_port_stub.c` (exactly the 19 symbols documented in `docs/BENCH.md`) link with no undefined and no duplicate symbol for dual-commander, dual-responder and single-with-inert; the table is checked against `nm` of the core, and `lin_j2602_proto.c` cannot be left out |
| `test_port_template.py` | `ports/template/` (the skeleton of a port for an imaginary UART): strict C90 (`-std=c90 -pedantic -Wall -Wextra -Werror`), exactly the 19 documented symbols and no other global name, links with the core and each of the three generated configurations, the parity and checksum vectors of `docs/BENCH.md` computed by its own functions |
| `test_port_s12x_xgate.py` | the host suite of the S12X XGATE port (`ports/s12x-xgate/`): the bench scenarios on the port's engine over register-level models, the port's own scenarios, the static checks (single writer, XGATE C subset, strict C90 engine, linker-map lint); the classes live in `ports/s12x-xgate/`, see its `README.md` |
| `test_port_s12_sci.py` | the host suite of the S12 SCI CPU-engine port (`ports/s12-sci/`, MC9S12XET256 without the XGATE and MC9S12G96): the same bench scenarios over the SCI, interrupt-module and tick-timer models of each part, the layering lint, the configuration errors; the classes live in `ports/s12-sci/`, see its `README.md` |
| `test_port_lpc55_flexcomm.py` | the host suite of the LPC55 FLEXCOMM CPU-engine port (`ports/lpc55-flexcomm/`, LPC5536): the same bench scenarios over register-level models of the Flexcomm USART with its FIFOs, the CTIMER, the NVIC, SYSCON and IOCON, each reading of the manual's open points in the build made for it, the port's own scenarios, the layering lint, the configuration errors, the contract link; **host-simulated**; the classes live in `ports/lpc55-flexcomm/`, see its `README.md` |
| `test_lite.py` | the lin-cp-lite core (`lite/`, `spec/lite-core.md`): strict C90 builds (`-pedantic -Wconversion -Werror`) of the core and a hand-written table fixture, and `lite/core_unit.c` against a mock port (schedule runner, decisions, errors and response_error, sleep and wake, idle window, timeouts, the flag pair and the atomic take, signal packing, the activity bit) under ASan and UBSan |
| `test_lite_bench.py` | the host bench against the lite core: the same virtual bus, the seam driver model `tests/lite/lite_uart.c`, the open core's bench programs (`bench_pair.c` adapted by `tests/lite/adapt.py`), plain and sanitized, both first-header settings, the sweeps; the open core's expected failures are requirements here |
| `test_lite_diff.py` | the differential run: random application and bus (`tests/lite/diff_run.c`) on the open core with its patches and on the lite core, traces compared; declared differences listed in `lite/DESIGN.md` |
| `test_lite_gen.py` | the generator's `core.kind = "lite"` emitter: files, determinism, strict builds, errors and warnings, timeouts, random signal layouts through the accessors and the core, the names header, inert interfaces |
| `review/` | host reproducers of the defects in `docs/reviews/DEFECTS.md`, one program per id, with their own runner; see `review/README.md` (not run by `unittest discover`) |

`fixtures/` were written for this repository (no existing LDF is copied). `stubs/` are our own stand-ins for the SDK's `fsl_common.h` and the low-level driver, written from how the BSD code
uses them. `bench/` is the virtual LIN bus and the scenario programs, `lite/` the lite core's tests, `ports/<port>/` the port suites (a port's `sim/` holds its register-level models).
`results/` holds the records of port validations on hardware or in a simulator: only the format is tracked, see `results/README.md`; a support claim in a port's README needs a record there.
