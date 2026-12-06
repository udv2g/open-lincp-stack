<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Review part C2: robustness, output quality and code quality of `src/lingen`

> **Status.** Review report from October 2026, written against the repository as it stood then. Every defect in it is tracked in [`../DEFECTS.md`](../DEFECTS.md), where its status is measured by running its reproducer; all rows from this report are FIXED there. Line numbers, counts and 'present' or 'exits 1' statements below describe the reviewed tree, not today's sources.

This part covers robustness (LDF fuzzing and configuration fuzzing), output quality (a compile matrix and a 16-bit `int` audit), determinism and hygiene, and a code review with coverage measurement of the generator in `src/lingen`.
Harnesses: `tests/review/c2/` (README there). Reproducers: `tests/review/repro_RV-C2-01.py` .. `-10.py`.

## 0. Version the results refer to

* All fuzz counts, the compile matrix, the 16-bit audit, the hygiene runs and the coverage measurement below ran from the reviewed tree (the
  harness is run from inside it, so fixtures, stubs and core come from it too). At the time of review every reproducer exited 1; line numbers below are those of `src/lingen` in that tree.
* The command line `PYTHONPATH=src python3 -I -m lingen` cannot work: `-I` ignores `PYTHONPATH`
  ("No module named lingen"). `docs/GENERATOR.md` says `python3 -m lingen` with `src/` on the path; the harnesses use that.

## 1. Defects

Reproducers print what they saw and exit 1 while the defect is present (at the time of review all did).
Defects of C1 that these fuzzers hit independently are listed in 1.2 (no second reproducer written).

### 1.1 New (C2 numbering)

| ID | Sev. | Comp. | Title | Expected vs actual | Reproducer |
|---|---|---|---|---|---|
| RV-C2-05 | **MAJOR** | generator | A section name with one trailing newline is accepted and written into the generated C | `data_section = "X\n"` passes `_RE_SECTION_NAME` (`config.py:60`, used with `.match` at 220: `$` also matches before a final `\n`); in gnu style the output holds `__attribute__((section("X<LF>")))`, an unterminated string literal: clang `error: expected string literal as argument of 'section' attribute` (`lin_cfg.c:15`). Expected: rejection with `file:line`. Found by the configuration sweep (cases with the value on both interfaces, V-14) | `repro_RV-C2-05.py` |
| RV-C2-06 | MINOR | generator | A second `Node_attributes` entry for a node, and a repeated attribute (`response_error`, `configured_NAD`), silently replace the first | exit 0, last one wins (`ldf.py:359-382`, 377; `model.py:280`). Expected a syntax error; same family as RV-C1-08 (`Master:` / `Slaves:`), which does not cover these | `repro_RV-C2-06.py` |
| RV-C2-07 | MINOR | generator | Ignored sections are not syntax-checked; mandatory sections may be missing | `Signal_encoding_types { garbage garbage ; }`, `Diagnostic_signals { this is not a signal ; }`, no `Node_attributes`, and an LDF with only the header and `Nodes` are accepted (exit 0). `ldf-subset.md` 4: "checked for syntax only"; 2: "keeps the mandatory/optional status" (`ldf.py` `skip_block` 174-185 only balances braces; no check that Signals, Frames, Node_attributes, Schedule_tables were seen). Same family as RV-C1-09 | `repro_RV-C2-07.py` |
| RV-C2-08 | MINOR | generator | A Unicode line separator (U+2028, U+2029, U+0085) in a configuration comment shifts every later configuration error by a line | `config.py:100` `text.splitlines()` splits where TOML does not; the message says line 6 for the key on line 5. Silent and plausible, so worse than the line-1 fallback of RV-C1-05 | `repro_RV-C2-08.py` |
| RV-C2-01 | MINOR | generator | `ldf = "a\u0000b"` (no `--ldf` given) ends in a traceback (`ValueError: embedded null byte`) | `generate.py:74-78` catches `OSError` only (76). Same family as RV-C1-02/-03 | `repro_RV-C2-01.py` |
| RV-C2-02 | MINOR | generator | Output is written file by file with no staging: a failure half-way leaves a mixed generation (or three files of a failed run); a reader polling during a run sees empty or truncated files | `generate.py:89-93` (`open(...,"w")` in a loop). Old `lin_cfg.c` + new `lin_cfg.h` after a failed run (exit 1, traceback). A polling reader saw an empty or truncated file 6 times and invalid JSON once in 19,440 polls of 25 runs. Expected: write to a temporary name and rename, or remove on failure (the banner digest exists so files of one generation can be matched, but nothing checks it). MAJOR if a build ignores the generator's exit status | `repro_RV-C2-02.py` |
| RV-C2-03 | MINOR | generator | TOML that makes tomllib raise `RecursionError` (nested array) or `ValueError` (integer of more than 4300 digits) ends in a traceback | `config.py:125` catches only `TOMLDecodeError` around the `tomllib.loads` of 124. Found by the configuration fuzzer (90 and 91 cases); minimised `patches=[[[...` (501 bytes) and `patches=9999...9` (4,309 bytes) | `repro_RV-C2-03.py` |
| RV-C2-04 | MINOR | generator | Generation time is quadratic in the number of warnings (`Design.warn` tests list membership) | 50,000 signals no frame uses: 18.2 s (limit: 20 s); 100,000 signals (2.8 MB): 70.3 s. `model.py:425-430` | `repro_RV-C2-04.py` |
| RV-C2-09 | MINOR | generator | Generated `lin_cfg.c` draws `-Wconversion` warnings | clang `-Wsign-conversion` (part of `-Wconversion`) at `part = (l_u8)((value << shift) & 0xFFU)` in **all 28 configurations at -O0/-O2/-Os**; GCC 15 reports the same lines plus `int` to `l_u8` at `mbits = (rem >= 8U) ? ...` only with `-fsanitize`. The expressions are right at 16-bit int (promotion to `unsigned int`; checked with clang `--target=msp430`, section 2.4). `emit_core.py:348, 359, 361`. LP-12.2: "no warnings from our own files" | `repro_RV-C2-09.py` |
| RV-C2-10 | MINOR | generator | GCC `-O2`/`-Os` `-Warray-bounds` in designs with a 1- or 2-byte frame buffer | `lin_cfg_raw_rd` reads `[buf_offset + 1U]`/`+ 2U` of a 1-byte buffer: zero frames or signals (2 configurations), one 1-byte frame per interface (1); dead code there but emitted always (`emit_core.py:294, 299`). `-O0` is clean | `repro_RV-C2-10.py` |

### 1.2 Found independently (same fuzzers, C1's IDs)

| C1 defect | What these runs add |
|---|---|
| RV-C1-04 lexer crash on a non-ASCII digit (`lexer.py:88, 101-102`) | 837 of 22,012 cases (3.8 %) in campaign A, all the same signature `AttributeError@lexer.py:tokenize:102`; minimised to **one character** (`٣`, 2 bytes). It masks everything behind it: a second campaign without those digits is clean (section 2.1) |
| RV-C1-02 / -03 missing `--config`; `--out` unwritable | Hygiene run: `--config` missing or a directory; `--out` an existing file, below a file, empty (`""`), a dangling symlink, read-only, read-only parent: all 10 end in a traceback, exit status 1 (the same status as a documented input error: status cannot tell them apart) |
| RV-C1-05 wrong lines for dotted keys, inline tables | confirmed (`dot2.toml:1` for line 3, `inl.toml:1` for line 4) |
| RV-C1-08 / -09 duplicate `Master:` / `Slaves:`; sections out of order, `LIN_language_version` missing | confirmed on `bus.ldf` |
| RV-C1-12 two `--ldf` with one base name | confirmed (`--ldf a/bus.ldf --ldf b/bus.ldf`: exit 0, `a/` used for both interfaces, `b/` never read; the banner digest hashes `a/` twice) |

### 1.3 Observations that are not defects (no reproducer)

* **Identifier length.** The generated `lin_app_names.h` of the real-world configurations (not published) has many macro names of more than 31 characters and groups of distinct macro names identical in their first 31 characters.
  External names reach 32 characters there, static ones 33 (`s_lin_sch_LI1_GOTO_SLEEP_SCHEDULE`); with long LDF names there is no limit (135-character macro names, 73-character
  externals in the `long_names` configuration; 500,020-character identifiers went through the fuzzer and generated C). C90 guarantees 6 significant characters for
  externals and 31 for internal names and macros; gcc and clang have no limit, CodeWarrior's limit is not known. The names are the application's own
  (`spec/interface-names.md`), so this is not a defect. The generator neither checks nor warns.
* **Handle 255 for inert interfaces cannot collide with a frame handle**: the largest design has 60 frame ids + the go-to-sleep entry per interface = 122
  entries, 960 buffer bytes (60 frames of 8 bytes on each of two interfaces; the buffer check sums frame lengths only, so the go-to-sleep entries add none). Consequently V-15's frame-entry check (`model.py:732-733`) and buffer check (`740-741`) are unreachable. Schedules can reach 254 (error at 255), so the schedule id 255 of an inert interface never equals a real one.
* **No `//`, tab, CR, NUL, non-ASCII byte, `inline`, trailing comma before `}`, designated initialiser or zero-length array declaration in any generated file** (28 configurations
  scanned; every accepted fuzz case scanned too). `#pragma` forms: `#pragma DATA_SEG|CONST_SEG NAME`, `... DEFAULT`, `#pragma MESSAGE DISABLE C4200`. Largest line 302 characters (`sixty_frames`).
* Unsuffixed decimal literals exist, contrary to the sentence "every numeric macro and literal has a U/UL suffix" in `docs/GENERATOR.md`: array subscripts (largest seen 514), shift counts
  (at most 7), byte/shift/width arguments of `lin_cfg_sig_wr` (at most 16), `(l_bool)0|1`. All are safe for a 16-bit `int`. Wording only.

## 2. What was run, with numbers

### 2.1 LDF fuzzing

`tests/review/c2/fuzz_ldf.py`. Corpus: `tests/fixtures/bus.ldf` and, when the harness is pointed at them, a set of real-world LDF files (not published; otherwise public fixtures only). Mutators: every token dropped, duplicated, swapped with the next; **every number
token of `bus.ldf` x about 60 forms** (hex, `0X`, decimal, `5.0`, `5.`, `5e0`, `+5`, `-5`, `05`, long fractions, 1e400, 2^80, 0x of 38 and 40 digits, 41- and 5000-digit
decimals, `-0`, `1_000`, `0b101`, `NaN`, `inf`, ... ) **x units** (`ms`, `MS`, `Ms`, `msec`, `s`, `us`, `µs`, `kbps`, none, glued, doubled);
comments (`//` and `/* */` at odd places, inside a number, unterminated, nested, `/*/`), CRLF / lone CR / LF-CR / mixed line ends, UTF-8 BOM (front, middle), tabs, form feed, vertical tab, NUL, U+00A0,
U+2028, U+0085, U+200B, invalid UTF-8 (fourteen byte patterns, mid-file and at the end), non-ASCII identifiers, strings and digits, brace runs up to 100,000, dropped/duplicated/moved lines
and whole sections, truncation at any character (EOF inside a token, string or comment), keywords and reserved prefixes as names, plus scale cases (200 to 100,000 signals, frames,
schedules, slots, slaves; identifiers of 100,000 and 500,000 characters; comments and blank-line runs to 1 MB; 37 MB with a renamed master node).
Every case: `lingen.__main__.main(argv)` in a worker process (the body of the command line, same exception handling; SIGALRM for the 20 s limit), checked for a traceback,
exit status 0/1, a `file:line:` diagnostic naming the LDF or the configuration with a line that exists, nothing written on error, byte-identical output on a second run, the C text rules, and
`clang -fsyntax-only` on every 7th (A) or 5th (B) accepted case. **Every failing case (up to 25 per signature) and every 11th case was repeated through the real subprocess command line
(`python3 -m lingen`); the two agreed in all of them.**

| Campaign | Seed | Cases | Accepted / rejected | Through the CLI as well |
|---|---|---|---|---|
| A: 8,893 sweep cases + 13,107 random + 12 large | `20261017` | **22,012** | 7,804 / 14,208 | 2,022 repeats (all agree) + the 12 large run only as CLI |
| B: random only, non-ASCII digits removed from the generators (indices 8,893..23,999) | `B20261017` | **15,107** | 4,569 / 10,538 | 1,373 repeats (all agree) |

Total **37,119 LDF cases**, plus the configuration campaign below. Failures, classified by minimised input (delta debugging, lines, then tokens, then characters):

| Signature | Cases | Minimised input | Defect |
|---|---|---|---|
| `AttributeError@lexer.py:tokenize:102` | 837 (A); 0 (B) | `٣` (2 bytes) | RV-C1-04 |
| TIMEOUT, BAD_EXIT, NO_LOCATION, WRONG_FILE_NAME, LINE_BEYOND_EOF, WROTE_ON_ERROR, NONDETERMINISTIC, BAD_OUTPUT_TEXT, COMPILE_ERROR | **0** | | |

Timing of the large cases (CLI, alone): 50,000 unmapped signals (1.09 MB) **18.2 s** (RV-C2-04); the other eleven under 1 s (100,000-element byte-array initialiser, 20,000 schedules, 50,000 slaves,
50,000 `Diagnostic_signals` entries, 100,000-character frame name, 37 MB file ...); nothing hung. 100,000 unmapped signals: 70.3 s. Deeply nested braces (100,000 in an ignored
section) are handled without recursion. Same input gave the same result in every repeat.

### 2.2 Configuration fuzzing

`tests/review/c2/fuzz_cfg.py`, seed `20261017`, **9,311 cases** (610 accepted / 8,701 rejected; 894 repeated through the CLI, all agree): every key of `spec/config.md` section 1 in a "full" commander+responder base and an inert base x a
pool of 160 values (wrong types for every key, 0, 1, -1, 254..256, 4000/10000/10001, 65535/65536, 2^31, 2^32, 2^63, 2^64, 10^30, 4,301-digit integers, floats 1e-9, 1e9, 1e300, `nan`, `inf`, `-0.0`, 1.0833, booleans, dates, hex/octal/binary
integers, empty and 100,000-character strings, strings with quotes, newlines, `*/`, `/*`, backslashes, NUL, U+2028, non-ASCII, arrays nested 2,000 and 100,000 deep, inline tables); `data_section`, `const_section`, `const_tables` also on both
interfaces at once (otherwise V-14 hides every accepted value); every key deleted; 4,000 random structural and textual mutations of the fixture and, when available, the real-world configurations (not published; duplicate / unknown / renamed tables and
keys, `interface.LI2`, array of tables, dotted keys, inline tables, quoted keys, BOM, CRLF, lone CR, NUL, invalid UTF-8, 1 MB comments, contradictory combinations: `inert` with every role-specific key, `core.kind = "lite"`, repeated and unknown
`core.patches`, `idle_timeout_ms` on both roles, `hardware` 0 / negative / 2^31 / 2^32, `timeout_unit_us` 0 / 1 / 10^9, `time_base_ms` 1e-9 / 1e9 / "1"). **Every accepted case was compiled** (`clang -fsyntax-only`, Linux target so that any section name is
accepted by the attribute). Outcome:

| Signature | Cases | Minimised | Defect |
|---|---|---|---|
| `ValueError@config.py:parse_config_text:124` | 91 | `patches=9999...9` (4,309 bytes) | RV-C2-03 |
| `RecursionError@config.py:parse_config_text:124` | 90 | `patches=[[[[...` (501 bytes) | RV-C2-03 |
| clang `error: expected string literal as argument of 'section' attribute` / `missing terminating '"'` | 4 (2 cases) | `data_section = "X\n"` on both interfaces | RV-C2-05 |

All other wrong values end in a message naming the file and the key's line, exit 1, nothing written: type errors for every key, bool-for-int, NaN-like and huge numbers, `kind = "lite"`, unknown and repeated patches, `[interface.LI2]`, `inert` with each
role-specific key (V-21), `time_base_ms` on a responder, per-interface idle timeouts on both roles, `timeout_unit_us` 0/1/10^9, hardware 0/negative/2^31/2^32, invalid TOML (BOM, duplicate tables, bad escapes). Section names containing `"`, `*/`, a space, `;`, `(`, `\`, a tab,
a NUL, a non-ASCII character or a newline **inside** the name are all rejected (`test_c2_gaps.py`); only the trailing newline gets through. Nothing in the configuration reaches the generated C except section names (node and schema names are restricted to LDF identifiers).

### 2.3 Output audit

`tests/review/c2/compile_matrix.py`: **28 configurations x {GCC 15, clang} x {-O0, -O2, -Os} x {plain, `-fsanitize=address,undefined`} = 336 builds** (two compilers on a development host).
Configurations: the five fixtures `dual`, `single`, `bench_pair`, `bench_dualcmd`, `bench_dualresp`, six real-world configurations (not published), each with one real-world LDF file, responder only on LI1,
commander + inert LI1, inert LI0 + responder LI1, gnu sections, pragma sections, mutable tables, `signal_flags` all and subscribed, `state_in_cfg` false, zero schedules, one 1-byte frame, 60 frames (all ids 0..59, sizes 1..8), no signals and no frames, frames without signals, long names (up to 135-character macros),
all widths 1..16 at five shifts, two different LDFs on the two interfaces. Flags: `-std=c90 -pedantic -Wall -Wextra -Wconversion -Wshadow -Wdeclaration-after-statement -Dinline=` (`-Dinline=` is the CodeWarrior way of coping with the core's `static inline`, G-7); `-Werror` on
`lin_cfg.c` and on a translation unit that uses every macro of `lin_app_names.h`, with the core's headers as `-isystem` so that `-Werror` judges the generated files only; the core's `coreapi/ transport/ diagnostic/` sources and `tests/stubs` compiled with the same flags without `-Werror` and counted separately;
`lin_cfg.c` + the exerciser linked and run (every accessor written with five patterns and read back, no other signal may change; ASan + UBSan under clang). The generator printed only the expected one V-19 warning (two for `two-ldfs`).

| Configuration group | GCC 15 -O0 / -O2 / -Os | clang -O0 / -O2 / -Os | run (clang + ASan/UBSan, 3 levels) |
|---|---|---|---|
| 25 of 28 (all real-world and fixture configurations, role / inert / section / flag / table variants, zero schedules, 60 frames, long names, widths, two LDFs) | clean / clean / clean | `-Wsign-conversion` x1 / x1 / x1 | ok |
| `one_frame`, `no_signals_no_frames`, `frames_no_signals` | clean / **`-Warray-bounds`** / **`-Warray-bounds`** | `-Wsign-conversion` x1 | ok |

* Results: **zero diagnostics from generated files in 28 of 28 configurations with GCC at -O0 and in 25 of 28 at -O2/-Os**; with clang the single `-Wsign-conversion` of RV-C2-09 in every configuration; GCC with sanitizers adds `-Wconversion`/`-Wsign-conversion` at the same three lines (RV-C2-09). Never a C90 error:
  no `//`, no declaration after a statement (`-Wdeclaration-after-statement`), no enum, no trailing comma. `-Wshadow` and `-Wextra` are clean.
* **Run**: exerciser ok in 84 of 84 builds each for clang plain, clang with ASan+UBSan, GCC plain (28 configurations; `gnu-sections` uses `__DATA,...` for the const section on the development host's object format). GCC 15's sanitizer builds could not be linked on the development host (sanitizer library not found): compile-only for those 84, no run.
  The exerciser itself does not compile `-Werror` clean in the two designs with no readable signal (unused tables): harness only.
* **What the core's headers cause** under the same flags (counts per build of the whole core + stubs; maximum over cells): clang 144 `-Wc99-extensions` (`//` comments), 48 `-Wunused-function` (the `static inline` functions of `lin.h`/`lin_driver.h` after `-Dinline=`), 5 `-Wdeclaration-after-statement`
  (the `DEV_ASSERT` placement of G-7), 1 `-Wimplicit-int-conversion`, 1 `-Wsign-conversion`; GCC 72 `-Wpedantic`, 48 `-Wunused-function`, 11 `-Wconversion`, 5 `-Wdeclaration-after-statement`, 1 `-Wsign-conversion`. None comes from a generated file.
* Text rules on all 28 outputs and on every accepted fuzz case: none broken (section 1.3). CRLF: none. Generated files are ASCII.

### 2.4 The 16-bit `int` audit

No 16-bit compiler was available. Three things were done; what they establish and what they cannot is stated.

1. **Hand audit of every arithmetic expression, shift, comparison and constant** of the generated helpers (`emit_core.py:283-367`), the read and write macros (`emit_names.py:31-62`, 134-177) and the constants (`cwriter.num/hexnum`):

| Expression (generated text) | At 16-bit int | Verdict |
|---|---|---|
| `nbytes = (l_u8)((shift + width + 7U) / 8U)` | `l_u8` promotes to `int`, `7U` makes it unsigned; at most 30 | ok |
| `lo \| ((l_u16)buf[o + 1U] << 8U)` | `unsigned short` promotes to **unsigned int** (65535 does not fit `int`); shift 8 < 16 | ok |
| `value = (l_u16)(lo >> shift)`, `shift` 0..7 | unsigned int | ok |
| `(l_u16)buf[o + 2U] << (l_u8)(16U - shift)` | reached only for `nbytes > 2`, which needs `shift >= 1` for width <= 16, so the count is at most 15 (a count of 16 would be undefined; unreachable: arrays have no accessors) | ok |
| `(1U << width) - 1U` under `width < 16U` | at most `1U << 15` = 32768, fits unsigned int (the signed `1 << 15` would overflow: the interpreter flags that mutant) | ok |
| `tries < 3U`, `a != b` | unsigned compares | ok |
| `used \| (1U << (byte0 + k))`, index at most 7 | ok | ok |
| `(value << shift) & 0xFFU` | `value` is `unsigned int`, wraps modulo 2^16, the low byte is right. On a 32-bit-int host `value` promotes to signed `int` (no overflow: at most 0x7FFF80) but clang warns: this is RV-C2-09 | ok on target |
| `rem = (l_u8)(8U - shift)`, `((1U << rem) - 1U) << shift` | at most 0xFF | ok |
| `sh = (l_u8)((8U * k) - shift)` | `k` in 1..2, never negative in unsigned arithmetic (8 - 7 = 1 at least) | ok |
| `(value >> sh) & 0xFFU`, `rem = (l_u8)(width - sh)` | `sh` at most 15; `width > sh` for every byte k < nbytes, so positive | ok |
| `mbits = (rem >= 8U) ? (l_u8)0xFFU : (l_u8)((1U << rem) - 1U)` | conditional has type `int`, assigned to `l_u8` (value 0..255): implicit narrowing without cast, harmless | ok (GCC `-Wconversion` with sanitizers) |
| `(l_u8)~mbits`, `buf & (l_u8)~mbits` | `~` on the promoted `int` gives a negative value; the cast to `l_u8` is modulo 256 (defined) | ok |
| read macros: `(buf[N] & 0x%02XU) != 0U`, `(buf[N] >> s) & 0x%02XU`, `(l_u8)buf[N]` | `buf[N]` (`volatile l_u8`) promotes to `int`; `s` at most 7; masks have `U` | ok |
| write macros `lin_cfg_sig_wr(%sU, %sU, %d, %d, %d, (l_u16)(v))`, `(l_u16)((v) ? 1U : 0U)` | arguments `l_u8`/`l_u16`; the plain `%d` are at most 16; `v` evaluated once | ok |
| `#define` numbers | all `U`, `UL` above 65535 (`num`); time base at most 1,000,000 ms x 1000 = 10^9 fits `unsigned long` (32 bit); `19200UL`; hex `0x%02XU` | ok |
| unsuffixed decimals (scan of all outputs) | array subscripts (largest 514), shift counts, byte numbers: fit `int` | ok |

2. **`clang --target=msp430-none-elf -fsyntax-only`** (the front end knows the target although no back end is built: `sizeof(int) == 2`, `long` 32 bits, 16-bit pointers; the HC12 shims of `ports/shims/hc12` first on the include path), with `-Wall -Wextra -Wconversion -Wsign-conversion -Wshift-overflow -Wshift-count-overflow -Woverflow -Wconstant-conversion -Wsign-compare -Wshadow -Wundef`, over `lin_cfg.c` and the macro-using TU of all 28 configurations:
   **no diagnostic from any generated file** except `unknown pragma` for the pragma-style outputs (expected; CodeWarrior's). The same files on the 32-bit-int host target show the one `-Wsign-conversion` of RV-C2-09, which therefore comes from the width of `int`, not from the text.
3. **An interpreter of the emitted text** (`int16_audit.py`): the C90 rules for a 16-bit int / 32-bit long (literal typing by suffix and size, integer promotion, usual arithmetic conversions, shifts, signed overflow, array bounds, implicit narrowing, uninitialised use) executing the *emitted* `lin_cfg_raw_rd`, `lin_cfg_sig_rd`, `lin_cfg_sig_wr` and the read macros built by `emit_names._rd_expr`
   against an independent bit-level reference: **16,128 helper reads, 25,344 helper writes (every width 1..16 x shift 0..7 x byte positions x 12 to 22 values, buffers of 14 patterns) and 21,760 read-macro evaluations: no mismatch and no undefined, implementation-defined or narrowing event**; the helper text is identical in all 28 configurations. Self-test: of 8 mutants of the helper text the interpreter
   flags 7 (a read without the `l_u16` cast: left shift of 215 by 8 overflows `int`; `1 << width`; a wrong shift count; a wrong byte shift; `value << 12`; an index off by one; a dropped flag restore); the eighth (`((1 << rem) - 1) << shift` with signed constants) is an equivalent mutant (at most 0xFF, no overflow).

   **What this establishes**: the source text has no integer-promotion, shift or overflow defect at 16-bit `int` for any signal layout the generator allows, and does the arithmetic it claims. **What it cannot**: the code the HC12 compiler generates (optimiser, calling convention, banked access to `volatile` arrays), `char` signedness and `bool` size on HC12, struct layout, the core's own arithmetic, XGATE.
   The interpreter is a model written for this review; it agrees with clang on every constant it shares.

### 2.5 Determinism and hygiene

`tests/review/c2/hygiene.py`, from the reviewed tree (28 checks of which the traceback ones fail; the rest pass):

* **PASS** byte-identical output and identical diagnostics over **216 runs**: all 27 generating configurations x `PYTHONHASHSEED` 0, 1, random; `LC_ALL` C and `de_DE.UTF-8`; `TZ=Pacific/Auckland`; `PYTHONUTF8=0 LANG=C`; another working directory with relative paths; symlinked input directory. (Two `--ldf`/config path forms give the same digest because the banner hashes content only.)
* **PASS** no path (LDF directory, working directory, repository, home or temporary directory), user name, host name, date, time or Python version in any of the four output files, including `frames.json`.
* **PASS** nested missing output directories are created; an existing non-empty directory keeps unrelated files; overwriting replaces all four files consistently; below a symlinked directory works; permissions follow the umask (0644, 0600 under `umask 077`), no execute bit, mtime = run time; an input error leaves no output directory and leaves old outputs untouched.
* **PASS** three concurrent runs into one directory ended in files of a single run in 25 of 25 trials (each file is written within microseconds; no guarantee).
* **FAIL** (RV-C2-02) a reader polling a directory while a writer runs saw an empty or truncated file or invalid JSON (7 of 19,440 polls).
* **FAIL** (RV-C2-02, RV-C1-02/-03) tracebacks for an unwritable or impossible `--out`, a missing or directory `--config`; a failed run leaves a mixed generation.
* **PASS** usage: no arguments exit 2 with usage, an unknown flag exit 2, `--version`, `--verbose` info lines, warnings on stderr and `wrote` lines on stdout.
* **PASS** Python versions: `ast.parse(..., feature_version=(3, 11))` accepts every file of `src/lingen`; no PEP 695 syntax, no PEP 701 f-string quoting, no `itertools.batched`, `typing.override`, `Path.walk`, `copy.replace`, `sys.monitoring`, `process_cpu_count`
  or other 3.12+ library use; the stdlib modules imported are `argparse, dataclasses, decimal, fractions, hashlib, json, math, os, re, sys, tomllib, typing` (`tomllib` is 3.11). `Fraction(Decimal)` (`config.py` `_exact_float`) is old. Only 3.14 was run.
  One behaviour to remember on another version: the 4300-digit integer limit (RV-C2-03) exists in 3.11 and later.

### 2.6 Code review and coverage

**Coverage** (`coverage_run.py`: `sys.monitoring` LINE and BRANCH events, `python3 -I -m unittest discover -s tests` from the root of the reviewed tree, 218 tests, 9 skipped, 0 failures at the time of review, compile and bench tests included, `python -m lingen` children included; the repository is not modified):

| file | lines | covered | branch arcs | taken | with `test_c2_gaps.py`: lines / arcs |
|---|---|---|---|---|---|
| `__main__.py` | 30 | 30 | 8 | 7 | 30 / 7 |
| `config.py` | 229 | 220 (96.1 %) | 131 | 120 | 227 / 129 |
| `cwriter.py` | 37 | 36 | 7 | 5 | 37 / 7 |
| `diag.py` | 16 | 16 | 0 | 0 | 16 |
| `emit_core.py` | 237 | 236 | 90 | 89 | 237 / 90 |
| `emit_json.py` | 57 | 57 | 21 | 21 | 57 / 21 |
| `emit_names.py` | 150 | 149 | 65 | 64 | 149 / 64 |
| `generate.py` | 75 | 75 | 19 | 17 | 75 / 17 |
| `ldf.py` | 359 | 355 | 121 | 117 | 359 / 119 |
| `lexer.py` | 95 | 94 | 37 | 37 | 94 / 37 |
| `model.py` | 624 | 611 | 265 | 255 | 617 / 262 |
| **total** | **1,911** | **1,881 (98.4 %)** | **764** | **732 (95.8 %)** | **1,900 (99.4 %) / 753 (98.6 %)** |

(The arc measure counts both outcomes of every conditional jump instruction by line pair; it is close to, not identical with, coverage.py's.) The suite already covers the generator well; its gaps were the configuration type checks
(`config.py` 139, 151, 155, 179, 184, 195, 209, 226, 266), the speed-unit error, `parse_ldf`, an array initial byte above 255, a schedule without slots, the jitter range, V-15 for schedule tables and signal flags, the
empty buffer, the responder-only placeholder schedule, a scheduled frame without subscribed signals, `Design.warn` de-duplication and `_ms` overflow. `tests/review/c2/test_c2_gaps.py` (23 tests; they passed on the reviewed tree) covers them and also pins that hostile section names are rejected.
Not covered by the suite and **not coverable (unreachable or unused code)**: `config.py:289-291` ("at most one interface may be inert": two inert interfaces already fail with "no real interface" one check earlier); `model.py:156` (the speed
check in `build_bus` after the parser has already raised); `model.py:390-392` `Interface.n_user_frames`, `395-396` `Interface.hardware`, `398-402` the `None` return of `table_frame` (never used or never reached); `model.py:732-733, 740-741` (see 1.3);
`emit_names.py:71-75` the `soft` parameter of `_Names.add` (never passed; the module docstring lines 13-15 still promise "a frame flag wins over a signal flag ... a warning is issued", while the code raises V-09); `lexer.py:47` `Token.__repr__`; `cwriter.py:12-13` negative literal.

**Review notes** (nothing here is a defect beyond section 1):
* `lexer.py`: the only crash is the digit test (88, 101-102). `_check_size` (28-34) bounds numbers by 40 characters and exponent 30, so no hang, no gigantic integer. A lone `\r` is not a line end (a CR-only file reports every error at line 1; Mac-classic files do not exist here).
* `ldf.py`: `parse` (188-255) is a keyword dispatcher with no state about what has been seen (RV-C2-07, RV-C1-09); `parse_nodes` (257-291) and `parse_node_attributes` (350-382) overwrite instead of rejecting (RV-C1-08, RV-C2-06); `skip_block` (174-185) is iterative (no recursion limit); the attribute value scan (369-373) accepts any tokens up to `;`.
* `model.py`: validators were not reviewed here (C1). Code quality: `Design.warn/info` (425-430) quadratic (RV-C2-04); dead code listed above; the V-15 checks mix reachable (flags, schedules) and unreachable (frames, buffer) guards.
* `config.py`: `_scan_lines` (96-109) is a line scanner over text that is parsed by a different tokenizer (RV-C1-05, RV-C2-08); `_RE_SECTION_NAME` with `.match` and `$` (60, 220: RV-C2-05); `parse_config_text` handles only `TOMLDecodeError` (124-127: RV-C2-03). Types are checked for every key (bools are excluded from `int`, NaN and infinities from `float`).
* `generate.py`: reads the configuration outside `GenError` handling (65), catches `OSError` only for the LDF (74-78), matches `--ldf` by base name with `setdefault` (36-37), writes with no staging (89-93).
* `emit_core.py` / `emit_names.py` / `emit_json.py` / `cwriter.py`: deterministic (sorted where order is not semantic), no set iteration reaches the output, no timestamp or path. The helpers are emitted whatever the layout (RV-C2-10). No external name is length-checked (1.3).
* `__main__.py`: catches `GenError` only; the exit status of an uncaught exception is 1, the same as a documented input error, so a script cannot tell a diagnostic from a crash by status.

## 3. What could not be done

* No CodeWarrior or other 16-bit compiler was available: the 16-bit result is a clang front-end check plus an interpreter model, section 2.4. Python 3.11 was not run; the 3.11 claim rests on a syntax and name scan.
* GCC 15's sanitizer runtime was missing on the development host: GCC cells with sanitizers are compile-only.
* `-std=c90` is not accepted by the core itself without `-Dinline=` (`static inline`, `//`, declarations after statements: G-7), so the "strict" flags were applied to generated files only.

## 4. Re-run

See `tests/review/c2/README.md`.
Reproducers: `for i in 01 02 03 04 05 06 07 08 09 10; do python3 -I tests/review/repro_RV-C2-$i.py > /dev/null; echo $i $?; done` (at the time of review all exited 1; 09 needs clang, 10 needs a GNU GCC, else they exit 3).

Files: `tests/review/c2/{README.md,c2common.py,fuzzdriver.py,fuzz_ldf.py,fuzz_cfg.py,compile_matrix.py,int16_audit.py,hygiene.py,coverage_run.py,test_c2_gaps.py}`, `tests/review/repro_RV-C2-01.py` .. `-10.py`, this report.
