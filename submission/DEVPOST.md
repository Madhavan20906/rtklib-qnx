# Devpost submission: rtklib-qnx

> Paste each section into the matching Devpost field. Replace **[FILL]**. Reword anything that doesn't sound like you.

**Category:** Open-Source Contribution & Ports
**Repo:** https://github.com/Madhavan20906/rtklib-qnx
**Upstream project:** https://github.com/rtklibexplorer/RTKLIB
**Pull request:** https://github.com/rtklibexplorer/RTKLIB/pull/975 (open, awaiting maintainer review)
**Video:** https://youtu.be/2PndIxQ5CZo

---

## Tagline
Centimeter-level GNSS positioning (RTKLIB) running on QNX 8.0, verified line for line against Linux, with a real-time benchmark of per-epoch solve latency under load.

## Inspiration
Autonomous vehicles, agricultural robots and drones need positions accurate to centimeters, not meters. RTK GNSS provides that, and RTKLIB is the most widely used open-source engine for it. Those are exactly the systems that run on a real-time OS, yet RTKLIB had no QNX support and wasn't in qnx-ports.

## What it does
- **Five upstream-ready patches** that make RTKLIB build on QNX 8.0 (and keep Linux green).
- **One-command build** from Windows or Linux: fetch upstream at a pinned commit, apply the patches, cross-build with `qcc`, and stage everything the target needs.
- **On-target verification:** RTKLIB's own unit tests (28), plus positioning output in 5 modes (single, DGPS, kinematic RTK, combined RTK, static) compared epoch by epoch with Linux reference results, plus u-blox raw → RINEX decoding compared line for line.
- **A results page** (`make_report.py`): a centimeter precision plot of the RTK solutions computed on QNX, the check matrix, and response-time distributions for each benchmark condition against the 100 ms epoch deadline.
- **`rtkbench`**, a QNX real-time benchmark: it feeds recorded rover/base data through `rtkpos()` (the function the live server calls each epoch) at a paced 10 Hz and measures solve latency (`ClockCycles()`), release jitter and deadline misses, at real-time vs normal priority, with all cores saturated by a competing load.

## The patches (and why)
1. **CMake:** `target_link_libraries(rtklib m pthread)` hard-codes a Linux library name, and the socket code needs QNX's `libsocket`. → `Threads::Threads` + `socket` on QNX.
2. **Serial:** QNX took the "regular Linux" branch, which uses `B460800`/`B921600`; those aren't in QNX termios, so the build failed. QNX encodes `speed_t` as the numeric bit rate, so a `__QNX__` branch keeps the full 300–921600 range (RTK receivers run at 460800+).
3. **Tests:** `find_package(BLAS/LAPACK REQUIRED)` made the **whole project fail to configure** without BLAS, which the QNX SDP doesn't ship. RTKLIB only uses it with `-DLAPACK`. → Optional. (Verified: unpatched upstream fails to configure without BLAS; patched passes 70/70 tests on Linux.)
4. **rtkrcv:** `vt.c` asks for `_POSIX_C_SOURCE 2` (1992) but includes `<pthread.h>`; QNX's strict headers refuse threads below POSIX.1b-1993 and stop the build. → `200112L`, like every other RTKLIB file. Found by the first QNX cross-build.
5. **Unit tests:** five tests put `nav_t`/`obs_t`/`tle_t` on the stack (~1 MB) and crashed on QNX with a memory fault. → `static`; they now pass even on a 256 KB stack. Found on the QNX target, reproduced on Linux with `ulimit -s 512`.

## Results
| Platform | Unit tests | Positioning regression | convbin | Total |
|---|---|---|---|---|
| Linux x86_64 (reference) | 28/28 | 5/5 identical | identical | 34/34 |
| **QNX 8.0 x86_64 (VMware)** | 28/28 | 3/5 bit-identical | identical | 32/34 |

The first QNX run was 26/34. Five unit tests crashed: they put ~1 MB on the stack, fine on Linux's 8 MB main stack, not on QNX's smaller default (patch 5). The convbin "failure" was Windows line endings in the reference file. The two remaining differences are the RTK kinematic modes: integer ambiguity resolution is a hard threshold, so a last-bit floating-point difference flips a fix/float decision and the filter diverges. Where both platforms fix, positions agree to 0.0 cm; the Linux result is identical at -O0/-O2/-O3 and Valgrind-clean. To prove the cause, I shifted every libm result by one ULP on Linux (`tools/ulp_experiment.sh`): the same three modes stayed identical and the same two kinematic modes diverged, exactly the QNX pattern. So bit-identical kinematic RTK is not achievable even between two math libraries on one OS. I kept them as FAIL rather than loosen the criterion after the fact.

| rtkbench, 10 Hz | Solve p99 / max | Jitter p99 / max | Misses |
|---|---|---|---|
| Linux host reference, loaded, prio 40 | 807 µs | 50 ms | 0 |
| QNX idle, prio 40 + mlockall | 8.3 / 14.8 ms | 2.6 / 4.0 ms | 0 / 1,200 |
| QNX, all cores loaded, prio 40 | 2.5 / 3.2 ms | 1.4 / 3.9 ms | 0 / 1,200 |
| QNX, all cores loaded, prio 10 (same as load) | 15.0 / 21.2 ms | 5.6 / 6.0 ms | 0 / 1,200 |

Under full load, real-time priority keeps the median solve at 0.86 ms; at the load's own priority it is 9.0 ms (10× slower, p99 6× worse), with identical solutions. Idle is slower than loaded because VMware deschedules idle vCPUs (a VM artefact). All runs meet the 100 ms epoch deadline. The Linux row is from a different machine (cloud container, non-RT kernel), shown for shape only.

## How I built it
I scanned RTKLIB with my own tool, [qnx-port-doctor](https://github.com/Madhavan20906/qnx-port-doctor) (separate entry), and used its generated CMake toolchain. Then I built natively to find what actually breaks, wrote one patch per problem with its rationale in the commit message, generated the reference outputs on Linux from the same patched sources, and wrote a POSIX `sh` + `awk` test runner (QNX images don't ship Python or ctest).

## Challenges
- Making the regression meaningful: a byte-for-byte diff of `.pos` files fails because the headers contain paths and timestamps. The runner compares epochs, quality flags and positions within 1e-7°.
- Getting the benchmark right: my first version processed 8 epochs instead of 120, because `sortobs()` returns the number of *epochs*, not observations. Cross-checking against `rnx2rtkp` caught it. The benchmark now reproduces rnx2rtkp's fix/float counts and final position exactly.

## What I learned
QNX termios semantics, where QNX's libc and libsocket draw the line, and how to structure a port so it's upstreamable rather than a fork.

## What's next
Follow up on the upstream PR (RTKLIB#975), add a qnx-ports build-files entry, test `rtkrcv` live with a u-blox receiver on a Raspberry Pi 5, and run RTKLIB's real-time server under adaptive partitioning.

## Also found (not yet upstreamed)
A small fix to **eclipse-paho/paho.mqtt.c** found during this work: its trace header reads `/proc/version`, missing on QNX/macOS/BSD; I wrote a `uname()` fallback. It has not been submitted yet, because Eclipse requires a signed contributor agreement first.

## Evidence of QNX use (for reviewers)
| What | Where |
|---|---|
| QNX-specific code path (`__QNX__` serial rates, `_QNX_SOURCE`) | `patches/0002-stream-support-QNX-serial-bit-rates.patch` |
| QNX link setup (`libsocket` when `CMAKE_SYSTEM_NAME` is QNX) | `patches/0001-...patch` |
| QNX toolchains (`qcc`/`q++`, gcc_ntox86_64 tested; gcc_ntoaarch64le included, untested) | `qnx/qnx-x86_64.cmake`, `qnx/qnx-aarch64le.cmake` |
| QNX timing APIs (`ClockCycles()`, syspage qtime) | `bench/rtkbench.c`: `now_ns` |
| Target test runner + results | `scripts/run_tests_qnx.sh`, README tables, video |

## Built with
c, qnx, cmake, rtklib, gnss, posix-sh, awk

## Build and run
QNX SDP 8.0 · target: x86_64, built and tested in VMware (aarch64le toolchain included, untested) · toolchain: qcc/q++ via CMake. `scripts\build-qnx.bat x86_64`, then copy `stage/rtklib-x86_64` to the target and run `sh run_tests_qnx.sh`.
