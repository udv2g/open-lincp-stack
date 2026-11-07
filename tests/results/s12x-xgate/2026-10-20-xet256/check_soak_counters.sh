#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
#
# Read the sample lines of a soak log of the S12X/XGATE port (one PORT line and one LINK line every 30 s) and say how many samples there are and
# how many show a non-zero error counter or a link that is not formed and awake. Usage: sh check_soak_counters.sh soak-counters.log
# Exit status 0 if every sample is clean, 1 otherwise, 2 on a usage error.
[ $# -eq 1 ] && [ -r "$1" ] || { echo "usage: sh check_soak_counters.sh SOAK.log" >&2; exit 2; }
log=$1
ports=$(grep -c ' PORT ' "$log")
links=$(grep -c ' LINK ' "$log")
dirty_ports=$(grep ' PORT ' "$log" | grep -v -E 'fe=0 ovr=0 nf=0 csum=0 rdbk=0 berr=0 hdr=0 shrt=0 wake=[0-9]+ rx_ok=[0-9]+ tx_ok=[0-9]+ stale=0 evdrop=0 orphan=0 cmd_drop=0 evt_stale=0 tick_replayed=[0-9]+ tick_lost=0 ' | wc -l | tr -d ' ')
dirty_links=$(grep ' LINK ' "$log" | grep -v -E 'ev=complete/complete/permit sleep=awake state=[0-9]+ \| se=complete/complete/permit sleep=awake$' | wc -l | tr -d ' ')
echo "PORT samples: $ports; with a non-zero error counter: $dirty_ports"
echo "LINK samples: $links; not complete/complete/permit and awake on both nodes: $dirty_links"
echo "tick_replayed values seen: $(grep ' PORT ' "$log" | sed 's/.*tick_replayed=\([0-9]*\).*/\1/' | sort -n | uniq | tr '\n' ' ')"
echo "lag_max values seen: $(grep ' PORT ' "$log" | sed 's/.*lag_max=\([0-9]*\).*/\1/' | sort -n | uniq | tr '\n' ' ')"
echo "dec_max_us values seen: $(grep ' PORT ' "$log" | sed 's/.*dec_max_us=\([0-9]*\).*/\1/' | sort -n | uniq | tr '\n' ' ')"
echo "thr_max_us values seen: $(grep ' PORT ' "$log" | sed 's/.*thr_max_us=\([0-9]*\).*/\1/' | sort -n | uniq | tr '\n' ' ')"
[ "$dirty_ports" = 0 ] && [ "$dirty_links" = 0 ] && [ "$ports" = "$links" ]
