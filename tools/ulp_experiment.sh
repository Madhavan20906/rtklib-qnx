#!/bin/bash
# Linux host: is a positioning mode sensitive to last-bit math differences?
# Shifts the results of sin/cos/tan/asin/acos/atan/exp/log/atan2/pow by one ULP
# (the size of the differences between two correct math libraries, e.g. glibc vs
# QNX libm) and re-runs every rnx2rtkp regression case against expected/.
# Usage, from a natively built stage dir (NATIVE=1 sh scripts/build-qnx.sh):
#   sh tools/ulp_experiment.sh path/to/stage
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd); ST=${1:?stage dir}
gcc -O2 -shared -fPIC -o /tmp/ulp_shift.so "$ROOT/tools/ulp_shift.c" -ldl -lm
cd "$ST"; export LD_LIBRARY_PATH="$PWD/lib"; D=test/data/rinex
BASE="-r -3978241.958 3382840.234 3649900.853"
cnt() { awk '!/^%/&&NF{c++; if($6==1)f++} END{printf "%d epochs, %d fixed", c, f}' "$1"; }
run() { n=$1; shift
  ./bin/rnx2rtkp "$@" -o /tmp/ulp_ref_$n.pos >/dev/null 2>&1
  LD_PRELOAD=/tmp/ulp_shift.so ./bin/rnx2rtkp "$@" -o /tmp/ulp_$n.pos >/dev/null 2>&1
  # compare time, position and fix quality (columns 1-6); later columns are statistics
  if diff -q <(grep -v '^%' /tmp/ulp_ref_$n.pos | awk '{print $1,$2,$3,$4,$5,$6}') \
             <(grep -v '^%' /tmp/ulp_$n.pos | awk '{print $1,$2,$3,$4,$5,$6}') >/dev/null 2>&1
  then echo "$n: positions and fix quality identical under a 1-ULP math shift"
  else echo "$n: CHANGES under a 1-ULP math shift ($(cnt /tmp/ulp_ref_$n.pos) -> $(cnt /tmp/ulp_$n.pos))"; fi; }
run single             -p 0 $D/07590920.05o $D/30400920.05n
run dgps               -p 1 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run kinematic          -p 2 -f 2 -sys G -m 15 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run kinematic_combined -p 2 -c -f 2 -sys G -m 15 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run static             -p 3 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
