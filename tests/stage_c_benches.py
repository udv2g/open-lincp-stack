#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Stage a self-contained, C-only copy of the host harness and the benches (generated files included) in a directory.

For machines that have a C compiler but no Python (a lab host with clang only, say) and for CI jobs that
want to run the C side on another platform:

    python3 -I tests/stage_c_benches.py /tmp/stage && tar -cf - -C /tmp/stage . | ssh host 'tar -xf - -C DIR'
    ssh host 'cd DIR && sh run.sh'        # CC=clang SAN=1 sh run.sh  for the sanitizer build

Only our own files and the BSD core sources (with patches/ applied) are staged.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import support  # noqa: E402,F401
import scenario  # noqa: E402
import bench_scenario  # noqa: E402
from test_port_contract import documented_symbols  # noqa: E402
from support import BUS_LDF, DUAL_TOML, FIXTURES, core_copy, generate_into, patch_macros, read, with_signal_flags, write  # noqa: E402

RUN_SH = r'''#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# Build and run the C harness and the host benches in this directory. CC=compiler (default cc), SAN=1 adds ASan+UBSan, LIVE_ASSERT=0 makes DEV_ASSERT empty.
CC=${CC:-cc}
FLAGS="-std=c99 -Wall -Wextra -O1"
# DEV_ASSERT is live in these builds (a failed assertion of the core aborts); LIVE_ASSERT=0 turns it off (RV-D1-12)
if [ "${LIVE_ASSERT:-1}" = "1" ]; then
    FLAGS="$FLAGS -DLIN_STUB_LIVE_ASSERT=1"
fi
if [ "${SAN:-0}" = "1" ]; then
    FLAGS="$FLAGS -fsanitize=address,undefined -fno-sanitize-recover=undefined -g -fno-omit-frame-pointer"
fi
CORE="core/coreapi/lin_common_api.c core/coreapi/lin_common_proto.c core/coreapi/lin_lin21_proto.c core/coreapi/lin_j2602_proto.c core/transport/lin_commontl_api.c core/transport/lin_commontl_proto.c core/diagnostic/lin_diagnostic_service.c"
INC="-Icore/include -Icore/coreapi -Icore/transport -Istubs -Ibench"
total=0
bad=0
echo "== $($CC --version 2>&1 | head -1) on $(uname -srm)"
mkdir -p out

# 1. host harness with the driver test double (core/lowlevel is not used here)
if $CC $FLAGS -DHARNESS_SIGNAL_FLAGS $INC -Igen_dual $CORE gen_dual/lin_cfg.c stubs/lin_lld_stub.c c/core_harness.c -o out/harness 2> out/harness.log; then
    if ./out/harness > out/harness.out 2>&1; then echo "ok   harness"; else echo "FAIL harness"; cat out/harness.out; bad=$((bad+1)); fi
else
    echo "FAIL harness (build)"; cat out/harness.log; bad=$((bad+1))
fi
total=$((total+1))

# 2. benches: the core with patches/ applied + its lowlevel/lin.c over the virtual bus. Every scenario runs under both settings of the
#    bench's first-header switch (first header after a wake-up break: processed | lost).
run_both() {
    label=$1
    shift
    for fh in lost processed; do
        if VB_FIRST_HEADER=$fh ASAN_OPTIONS=detect_leaks=0 "$@" > out/last.out 2>&1; then :; else
            echo "FAIL $label (first header $fh)"; cat out/last.out; return 1
        fi
    done
    return 0
}
# run_bench NAME SOURCE GENDIR "EXTRA DEFINES" [ONLY-THIS-SCENARIO]
run_bench() {
    b=$1; src=$2; gen=$3; defs=$4; only=${5:-}
    if $CC $FLAGS @PATCH_DEFS@ $defs $INC -I$gen $CORE core/lowlevel/lin.c bench/vbus.c bench/$src $gen/lin_cfg.c -o out/bench_$b 2> out/bench_$b.log; then
        ./out/bench_$b list > out/$b.list
        while read name flags; do
            if [ -n "$only" ] && [ "$name" != "$only" ]; then continue; fi
            case "$flags" in
            *args*)
                case "$name" in
                timeout_phase)
                    # the timer-phase sweep (0..499 us in 25 us steps, 0/4/8 idle bits before the response)
                    for phase in 0 25 50 75 100 125 150 175 200 225 250 275 300 325 350 375 400 425 450 475 499; do
                        for space in 0 4 8; do
                            total=$((total+1))
                            if ASAN_OPTIONS=detect_leaks=0 ./out/bench_$b $name $phase $space > out/$b.$name.out 2>&1; then :; else
                                echo "FAIL $b/$name phase=$phase space=$space"; cat out/$b.$name.out; bad=$((bad+1))
                            fi
                        done
                    done
                    echo "ok   $b/$name (63 parameter sets)"
                    ;;
                wake_pulse_thresholds)
                    # a dominant pulse of 100 .. 6000 us on a sleeping bus, under both first-header settings
                    for len in 100 149 150 151 200 249 250 260 5000 6000; do
                        total=$((total+1))
                        run_both "$b/$name length=$len" ./out/bench_$b $name $len || bad=$((bad+1))
                    done
                    echo "ok   $b/$name (10 pulse lengths, both first-header settings)"
                    ;;
                flag_implies_data)
                    # T:flag_implies_data: three tick periods, eight schedule start offsets
                    for period in 2000 2100 2250; do
                        for off in 0 250 500 750 1000 1250 1500 1750; do
                            total=$((total+1))
                            run_both "$b/$name period=$period offset=$off" ./out/bench_$b $name $period $off || bad=$((bad+1))
                        done
                    done
                    echo "ok   $b/$name (24 tick phases)"
                    ;;
                sch_start_latency)
                    for which in 0 1 2; do
                        total=$((total+1))
                        run_both "$b/$name case=$which" ./out/bench_$b $name $which || bad=$((bad+1))
                    done
                    echo "ok   $b/$name (after NULL, after go-to-sleep, after init)"
                    ;;
                driver_config_untouched)
                    # T:ids_and_user_config_const: parameter 0 only (the staged build is const; the writing variant is run by tests/test_const_lists.py on a mutable build)
                    total=$((total+1))
                    run_both "$b/$name" ./out/bench_$b $name 0 || bad=$((bad+1))
                    echo "ok   $b/$name"
                    ;;
                responder_idle_sleep_window)
                    for phase in 0 250 499; do
                        total=$((total+1))
                        run_both "$b/$name phase=$phase" ./out/bench_$b $name $phase || bad=$((bad+1))
                    done
                    echo "ok   $b/$name (3 timer phases)"
                    ;;
                *)
                    echo "FAIL $b/$name: parameterised scenario the runner does not know"; bad=$((bad+1)); total=$((total+1))
                    ;;
                esac
                ;;
            *xfail*)
                total=$((total+1))
                if VB_FIRST_HEADER=lost ASAN_OPTIONS=detect_leaks=0 ./out/bench_$b $name > out/$b.$name.out 2>&1 ||
                   VB_FIRST_HEADER=processed ASAN_OPTIONS=detect_leaks=0 ./out/bench_$b $name > out/$b.$name.out 2>&1; then
                    echo "FAIL $b/$name now passes: remove its xfail flag"; bad=$((bad+1))
                else
                    echo "xfail $b/$name (expected: a requirement the open core does not meet)"
                fi
                ;;
            *)
                total=$((total+1))
                if run_both "$b/$name" ./out/bench_$b $name; then
                    echo "ok   $b/$name (both first-header settings)"
                else
                    bad=$((bad+1))
                fi
                ;;
            esac
        done < out/$b.list
    else
        echo "FAIL bench_$b (build)"; cat out/bench_$b.log; bad=$((bad+1)); total=$((total+1))
    fi
}
run_bench pair bench_pair.c gen_pair ""
run_bench dualcmd bench_dualcmd.c gen_dualcmd ""
run_bench dualresp bench_dualresp.c gen_dualresp ""
run_bench last bench_last.c gen_last ""
# the idle window at the two ends of LP-8.3 (configurations with idle_timeout_ms 4000 and 9999)
run_bench pair_i4000 bench_pair.c gen_pair_i4000 "-DIDLE_MS=4000" responder_idle_sleep_window
run_bench pair_i9999 bench_pair.c gen_pair_i9999 "-DIDLE_MS=9999" responder_idle_sleep_window

# 3. T:port_contract_symbols: the core, a generated configuration and the stub port (exactly the documented contract) link with no
#    undefined and no duplicate symbol; the stub defines the documented symbols and nothing else; and lin_j2602_proto.c cannot be left out
printf 'int main(void)\n{\n    return 0;\n}\n' > out/main_stub.c
for g in dualcmd dualresp inert; do
    total=$((total+1))
    if $CC $FLAGS @PATCH_DEFS@ $INC -Igen_$g $CORE core/lowlevel/lin.c gen_$g/lin_cfg.c stubs/lin_port_stub.c out/main_stub.c -o out/contract_$g 2> out/contract_$g.log; then
        echo "ok   port contract links ($g)"
    else
        echo "FAIL port contract ($g)"; cat out/contract_$g.log; bad=$((bad+1))
    fi
done
total=$((total+1))
CORE_NO_J2602=$(echo "$CORE" | sed 's# core/coreapi/lin_j2602_proto.c##')
if $CC $FLAGS @PATCH_DEFS@ $INC -Igen_dualcmd $CORE_NO_J2602 core/lowlevel/lin.c gen_dualcmd/lin_cfg.c stubs/lin_port_stub.c out/main_stub.c -o out/contract_noj2602 > out/contract_noj2602.log 2>&1; then
    echo "FAIL lin_j2602_proto.c was left out and the link still worked: the documented requirement is stale"; bad=$((bad+1))
elif grep -q lin_update_word_status_j2602 out/contract_noj2602.log; then
    echo "ok   port contract: without lin_j2602_proto.c the link fails on lin_update_word_status_j2602"
else
    echo "FAIL port contract: the link without lin_j2602_proto.c failed for another reason"; cat out/contract_noj2602.log; bad=$((bad+1))
fi
if command -v nm > /dev/null 2>&1; then
    total=$((total+1))
    $CC -std=c99 -Wall -Wextra -O1 $INC -c stubs/lin_port_stub.c -o out/lin_port_stub.o 2> out/stub.log   # no sanitizer: it adds symbols of its own
    nm -g out/lin_port_stub.o | awk 'NF >= 2 && $(NF-1) != "U" { n = $NF; sub(/^_/, "", n); print n }' | sort > out/stub_symbols.txt
    sort contract_symbols.txt > out/contract_sorted.txt
    if cmp -s out/stub_symbols.txt out/contract_sorted.txt; then
        echo "ok   the stub port defines exactly the $(wc -l < out/contract_sorted.txt | tr -d ' ') documented contract symbols"
    else
        echo "FAIL the stub port and the documented contract differ:"; diff out/stub_symbols.txt out/contract_sorted.txt; bad=$((bad+1))
    fi
fi
echo "== $((total-bad)) of $total passed"
[ "$bad" -eq 0 ]
'''


def stage(dest):
    if os.path.exists(dest) and os.listdir(dest):
        raise SystemExit("%s exists and is not empty" % dest)
    os.makedirs(dest, exist_ok=True)
    # the BSD core (sources and headers only) with patches/ applied
    core_copy(os.path.join(dest, "core"), patches=True)
    shutil.copytree(os.path.join(HERE, "stubs"), os.path.join(dest, "stubs"))
    shutil.copytree(os.path.join(HERE, "bench"), os.path.join(dest, "bench"))
    os.makedirs(os.path.join(dest, "c"))
    shutil.copyfile(os.path.join(HERE, "c", "core_harness.c"), os.path.join(dest, "c", "core_harness.c"))
    # generated configurations
    cfg_tmp = os.path.join(dest, "gen_dual.toml")
    write(dest, "gen_dual.toml", with_signal_flags(read(DUAL_TOML), "subscribed"))
    generate_into(BUS_LDF, cfg_tmp, os.path.join(dest, "gen_dual"))
    os.remove(cfg_tmp)
    write(os.path.join(dest, "gen_dual"), "harness_expect.h", scenario.harness_expect())
    for name, toml, ldf in (("pair", "bench_pair.toml", BUS_LDF), ("dualcmd", "bench_dualcmd.toml", BUS_LDF),
                            ("dualresp", "bench_dualresp.toml", BUS_LDF),
                            ("last", "bench_last.toml", os.path.join(FIXTURES, "bus_last.ldf")),
                            ("pair_i4000", "bench_pair_idle4000.toml", BUS_LDF), ("pair_i9999", "bench_pair_idle9999.toml", BUS_LDF)):
        gen = os.path.join(dest, "gen_" + name)
        generate_into(ldf, os.path.join(FIXTURES, toml), gen)
        write(gen, "bench_expect.h", bench_scenario.bench_expect())
        write(gen, "bench_layout.h", bench_scenario.bench_layout(read(os.path.join(gen, "frames.json"))))
    # the single-channel-with-inert configuration for the port-contract link check, and the documented contract list
    generate_into(BUS_LDF, os.path.join(FIXTURES, "bench_inert.toml"), os.path.join(dest, "gen_inert"))
    write(dest, "contract_symbols.txt", "\n".join(sorted(documented_symbols())) + "\n")
    # the benches include bench_expect.h by name from their own gen dir; vbus.h/bench_common.h live in bench/
    write(dest, "run.sh", RUN_SH.replace("@PATCH_DEFS@", " ".join(patch_macros())))
    os.chmod(os.path.join(dest, "run.sh"), 0o755)
    return dest


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print("staged in", stage(sys.argv[1]))
