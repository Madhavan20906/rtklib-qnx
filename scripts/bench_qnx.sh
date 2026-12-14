#!/bin/sh
# Run on the QNX target as root, from the staged directory:  sh bench_qnx.sh
# Three 10 Hz runs of rtkbench: idle at RT priority, all cores loaded at RT
# priority, all cores loaded at the load's own priority. Writes out/bench_*.csv
# and out/bench_*.txt for scripts/make_report.py.
cd "$(dirname "$0")"
export LD_LIBRARY_PATH="$(pwd)/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
mkdir -p out
D=test/data/rinex
IN="-r $D/07590920.05o -b $D/30400920.05o -n $D/30400920.05n"
LOOPS=${LOOPS:-25}       # 25 x 120 epochs at 10 Hz = 5 min per run; LOOPS=5 for a quick check
run() { # name, extra args
    n=$1; shift
    echo "== $n"
    ./bin/rtkbench $IN -l $LOOPS -P 100 -q "$@" -o out/bench_$n.csv | tee out/bench_$n.txt
}
run idle_rt -p 40 -L
./bin/cpu_load -p 10 > /dev/null & LOAD=$!
sleep 1
run load_rt -p 40 -L
run load_same_prio -p 10
kill $LOAD 2>/dev/null; slay -f cpu_load 2>/dev/null
echo "done: copy out/ to the host and run  python scripts/make_report.py out"
