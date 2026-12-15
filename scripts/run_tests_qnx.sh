#!/bin/sh
# Run on the QNX target from the staged directory:  sh run_tests_qnx.sh
# 1. RTKLIB's own unit tests (test/utest)
# 2. rnx2rtkp positioning regression vs reference outputs produced on Linux x86_64
# 3. convbin raw-receiver -> RINEX regression
cd "$(dirname "$0")"
HERE=$(pwd)
export LD_LIBRARY_PATH="$HERE/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
PASS=0; FAIL=0; OUT="$HERE/out"; rm -rf "$OUT"; mkdir -p "$OUT"
RES="$OUT/results.txt"
ok()   { PASS=$((PASS+1)); printf "  PASS  %s\n" "$1"; printf "PASS|%s|%s\n" "$SECTION" "$1" >> "$RES"; }
bad()  { FAIL=$((FAIL+1)); printf "  FAIL  %s  %s\n" "$1" "$2"; printf "FAIL|%s|%s %s\n" "$SECTION" "$1" "$2" >> "$RES"; }

echo "== platform: $(uname -a)"
echo "PLATFORM|$(uname -a)" > "$RES"
echo "== 1. unit tests"; SECTION="RTKLIB unit tests"
cd "$HERE/test/utest"
for t in t_matrix t_time t_coord t_rinex t_lambda t_atmos t_misc t_preceph t_gloeph t_geoid t_ppp t_ionex t_tle; do
    [ -x "./$t" ] || { bad "$t" "(binary missing)"; continue; }
    if ./$t > "$OUT/$t.log" 2>&1; then ok "$t"; else bad "$t" "(see out/$t.log)"; fi
done
if [ -x ./t_ftp_lifecycle ]; then
  for proto in ftp http; do
    for sc in inactive cached missing-directory create-error close-active success error; do
      if ./t_ftp_lifecycle $sc $proto > "$OUT/ftp_${proto}_$sc.log" 2>&1; then ok "ftp_${proto}_$sc"; else bad "ftp_${proto}_$sc"; fi
    done
  done
fi
[ -x ./t_ntripc ] && { if ./t_ntripc > "$OUT/ntripc.log" 2>&1; then ok ntripc_request_timeout; else bad ntripc_request_timeout; fi; }
cd "$HERE"

# compare two .pos files: same epochs and quality flags, positions within 1e-7 deg / 1 cm
cmp_pos() {
    # Exact comparison against the Linux reference. On a mismatch it also reports
    # how the two solutions differ: epochs, fixed (Q=1) epochs, and the largest
    # horizontal difference over epochs both platforms fixed. CR-insensitive, so
    # reference files checked out with Windows line endings still compare.
    awk -v name="$3" '
      { sub(/\r$/, "") }
      FNR==NR { if ($0 !~ /^%/ && NF) { e[++ne]=$0; split($0,a); ek[a[1]" "a[2]]=$0; if (a[6]==1) ef++ } next }
      $0 !~ /^%/ && NF { g[++ng]=$0; split($0,b); gk[b[1]" "b[2]]=$0; if (b[6]==1) gf++ }
      function summary(   k,a,b,dn,de,dh,mh,nc) {
        mh=0; nc=0
        for (k in gk) if (k in ek) {
          split(ek[k],a); split(gk[k],b)
          if (a[6]==1 && b[6]==1) {
            nc++; dn=(a[3]-b[3])*111320; de=(a[4]-b[4])*111320*cos(a[3]*3.14159265/180)
            dh=sqrt(dn*dn+de*de); if (dh>mh) mh=dh
          }
        }
        return sprintf("; fixed epochs %d vs %d; %d fixed on both agree within %.1f cm", gf+0, ef+0, nc, mh*100)
      }
      END {
        if (ne != ng) { printf "epochs %d vs %d%s\n", ng, ne, summary(); exit 1 }
        md=0; bad=0
        for (i=1;i<=ne;i++) {
          split(e[i],a); split(g[i],b)
          if (a[1]!=b[1] || a[2]!=b[2] || a[6]!=b[6]) bad++
          for (k=3;k<=4;k++) { d=a[k]-b[k]; if (d<0) d=-d; if (d>md) md=d; if (d>1e-7) bad++ }
          d=a[5]-b[5]; if (d<0) d=-d; if (d>0.01) bad++
        }
        if (bad) { printf "%d mismatching values%s\n", bad, summary(); exit 1 }
        printf "%d epochs identical (max |dlat,dlon| %.1e deg)\n", ne, md
      }' "$1" "$2"
}

echo "== 2. rnx2rtkp regression (reference: Linux x86_64)"; SECTION="Positioning vs Linux reference"
D=test/data/rinex
BASE="-r -3978241.958 3382840.234 3649900.853"
run() {  # name, rnx2rtkp args...
    n=$1; shift
    ./bin/rnx2rtkp "$@" -o "$OUT/$n.pos" > /dev/null 2>&1
    if r=$(cmp_pos expected/$n.pos "$OUT/$n.pos" "$n"); then ok "rnx2rtkp $n: $r"; else bad "rnx2rtkp $n" "$r"; fi
}
run single              -p 0 $D/07590920.05o $D/30400920.05n
run dgps                -p 1 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run kinematic           -p 2 -f 2 -sys G -m 15 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run kinematic_combined  -p 2 -c -f 2 -sys G -m 15 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n
run static              -p 3 $BASE $D/07590920.05o $D/30400920.05o $D/30400920.05n

echo "== 3. convbin regression (u-blox raw -> RINEX)"; SECTION="Receiver decoding"
./bin/convbin test/data/rcvraw/ubx_20080526.ubx -o "$OUT/convbin_ubx.obs" -n "$OUT/convbin_ubx.nav" \
    -f 1 -ts 2008/5/26 6:00 -te 2008/5/26 6:10 > /dev/null 2>&1
if r=$(awk '{ sub(/\r$/, "") } FNR==1{f++} /END OF HEADER/{h[f]=1; next} h[f]{ if (f==1) e[++ne]=$0; else g[++ng]=$0 }
      END { if (ne!=ng) {printf "%d vs %d lines\n", ng, ne; exit 1}
            for(i=1;i<=ne;i++) if (e[i]!=g[i]) d++
            if (d) {printf "%d differing lines\n", d; exit 1}
            printf "%d observation lines identical\n", ne }' expected/convbin_ubx.obs "$OUT/convbin_ubx.obs")
then ok "convbin ubx: $r"; else bad "convbin ubx" "$r"; fi

echo
echo "== result: $PASS passed, $FAIL failed"
echo "TOTAL|$PASS|$FAIL" >> "$RES"
echo "   results for the HTML report: out/   (copy it to the host, then: python scripts/make_report.py out)"
[ "$FAIL" -eq 0 ]
