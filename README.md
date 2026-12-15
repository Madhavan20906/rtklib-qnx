# rtklib-qnx: centimeter-level GNSS positioning (RTKLIB) on QNX 8.0

**Category:** Open-Source Contribution & Ports · **Upstream:** https://github.com/rtklibexplorer/RTKLIB (pinned to `c89aadd`, 2026-12-10) · **Target:** QNX SDP 8.0 x86_64, built and tested in a VMware VM (an aarch64le toolchain is included but has not been run on hardware) · **Toolchain:** `qcc` / `q++` via CMake

[RTKLIB](https://github.com/rtklibexplorer/RTKLIB) is the most widely used open-source engine for **RTK and PPP GNSS positioning**. It turns raw satellite measurements from a rover receiver and a base station into a position accurate to a few centimeters. Autonomous vehicles, agricultural robots, drones and survey equipment use it, and it is exactly the kind of workload that runs next to control software on a safety-relevant computer. Before this port it did not build for QNX: it had no QNX handling, and it is absent from [qnx-ports](https://github.com/qnx-ports/build-files) and [oss.qnx.com](https://oss.qnx.com).

This repository is the porting work only. Upstream is referenced by URL and commit, not forked.

| | |
|---|---|
| `patches/` | 5 upstream-ready patches (`git format-patch`, with rationale in each commit message) |
| `qnx/` | CMake toolchains for QNX 8.0 x86_64 (tested) and aarch64le (untested) |
| `scripts/build-qnx.sh` / `.bat` | fetch upstream at the pinned commit → apply patches → cross-build → stage for the target |
| `scripts/run_tests_qnx.sh` | on-target test runner: RTKLIB unit tests + bit-for-bit regression against Linux reference outputs |
| `expected/` | reference outputs produced on Linux x86_64 from the same patched sources |
| `bench/rtkbench.c` | **QNX real-time benchmark**: per-epoch RTK solve latency, release jitter and deadline misses under load |
| `scripts/bench_qnx.sh` | runs the three benchmark conditions on the target |
| `scripts/make_report.py` | turns a target run into a **results page**: centimeter precision plot, check matrix, response-time distributions |

## Demo

`<YouTube link>`

## What had to change (and why)

Found with [qnx-port-doctor](https://github.com/Madhavan20906/qnx-port-doctor) (`qnx-port-doctor scan RTKLIB --sdp $QNX_TARGET --generate`), then confirmed by building:

| Patch | Problem on QNX | Fix |
|---|---|---|
| `0001` cmake | `target_link_libraries(rtklib m pthread)` hard-codes a Linux library name. The stream layer uses BSD sockets, which QNX keeps in **libsocket**. | Link `Threads::Threads` (correct on every platform) and add `socket` when `CMAKE_SYSTEM_NAME` is `QNX`. |
| `0002` stream | Serial setup takes the "regular Linux" branch, which uses `B460800`/`B921600`. Those macros are not part of QNX's termios, so the build fails. | New `__QNX__` branch. QNX encodes `speed_t` as the numeric bit rate, so the full 300–921600 table is kept (the u-blox/Septentrio receivers RTK users run at 460800+ still work). Also defines `_QNX_SOURCE` beside the existing `_DARWIN_C_SOURCE`. |
| `0003` tests | `find_package(BLAS/LAPACK REQUIRED)` makes the **whole project fail to configure** when they are absent. The QNX SDP does not ship them, and RTKLIB only uses them with `-DLAPACK`. | Look them up `QUIET`ly and link them only if found. This also fixes configuring on minimal Linux hosts (verified: unpatched upstream fails to configure without BLAS). |
| `0004` rtkrcv | `vt.c` asks for `_POSIX_C_SOURCE 2` (POSIX.2, 1992) but includes `<pthread.h>` via `rtklib.h`. QNX's strict headers refuse pthreads below POSIX.1b-1993, so `rtkrcv` **does not compile**. Found when cross-compiling on QNX SDP 8.0. | Raise it to `200112L`, the value every other RTKLIB source already uses. It only exposes more interfaces, so other platforms are unaffected. |
| `0005` tests | Five unit tests (`t_rinex`, `t_preceph`, `t_gloeph`, `t_ionex`, `t_tle`) put `nav_t`/`obs_t`/`tle_t` on the stack, about 1 MB in total. Linux gives the main thread 8 MB, so nobody noticed; on QNX's smaller default main-thread stack all five **crash with a memory fault** before printing anything. Found on the QNX target; reproduced on Linux with `ulimit -s 512`. | Make those locals `static` (each test function runs once, so behaviour is unchanged). The tests now pass even with a 256 KB stack. |

All five patches keep Linux green: patched upstream passes **70/70** of its own CTest suite natively (and in CI, `.github/workflows/native.yml`).

## Build (host: Windows or Linux)

Requirements: QNX SDP 8.0 (free via QNX Everywhere), git, CMake ≥ 3.16, Ninja (`pip install cmake ninja`).

```bat
:: Windows, in a shell where qnxsdp-env.bat has been run
scripts\build-qnx.bat x86_64          :: aarch64le is available but untested
```
```sh
# Linux
. ~/qnx800/qnxsdp-env.sh && sh scripts/build-qnx.sh x86_64
```

The result is `stage/rtklib-x86_64/`, containing `bin/` (rnx2rtkp, convbin, pos2kml, rtkrcv, str2str, rtkbench, cpu_load), `lib/librtklib.so`, unit-test binaries, test data, reference outputs and `run_tests_qnx.sh`.

## Run and verify on the QNX target

```sh
scp -r stage/rtklib-x86_64 qnxuser@<target-ip>:/data/home/qnxuser/
ssh qnxuser@<target-ip>            # then: su   (the benchmark needs root for SCHED_FIFO 40)
cd /data/home/qnxuser/rtklib-x86_64
sh run_tests_qnx.sh                # 34 checks, about a minute
LOOPS=10 sh bench_qnx.sh           # 3 runs of 1,200 epochs, about 6 minutes
# back on the host:
scp -r qnxuser@<target-ip>:/data/home/qnxuser/rtklib-x86_64/out .
python scripts/make_report.py out  # -> out/report.html
```

Notes from the real run:
- The staged folder needs about 25 MB. The default VMware image's `/data` partition is only 63 MB, so check `df -h /data` first.
- From Windows, OpenSSH may need `-c aes128-ctr -o MACs=hmac-sha2-256` to talk to the QNX VM ("Corrupted MAC on input" otherwise).
- If scripts were checked out with CRLF line endings by an older clone, run them as `tr -d '\r' < run_tests_qnx.sh > t.sh && sh t.sh`. `.gitattributes` now keeps them LF, and the runner ignores CR in reference files.
- `scp` from Windows drops the executable bit: `chmod +x bin/* test/utest/t_*` on the target.

![Results page generated from the QNX 8.0 run: 32/34 checks, kinematic RTK solutions computed on the target plotted at centimetre scale](docs/report-preview.png)

The full page from that run is in the repo: [`docs/qnx-run-report.html`](docs/qnx-run-report.html) (download it and open it in a browser; it is a single self-contained file).

`run_tests_qnx.sh` runs:
1. **RTKLIB's unit tests**: matrix, time, coordinates, RINEX, LAMBDA, atmosphere, ephemerides, geoid, PPP, IONEX, TLE, FTP/HTTP download lifecycle (14 scenarios), NTRIP caster timeout.
2. **Positioning regression**: `rnx2rtkp` in single, DGPS, kinematic RTK, combined forward/backward RTK and static modes. Every epoch is compared with the Linux reference: same epochs, same fix/float quality flags, positions within 1e-7° (≈ 1 cm).
3. **Receiver decoding regression**: `convbin` u-blox raw → RINEX, line-for-line identical.

The runner has been validated on the host: 34/34 pass, it is POSIX `sh` (checked under `dash`), and a deliberately corrupted reference makes it report the mismatch.

| Platform | Unit tests | Positioning regression | convbin | Total |
|---|---|---|---|---|
| Linux x86_64 (host, reference) | 28/28 | 5/5 identical | identical | **34/34** |
| **QNX 8.0 x86_64 (VMware)** | **28/28** (after patch 0005) | **3/5 identical**, 2 diverge (below) | **identical** (2,484 lines) | **32/34** |

**First run on QNX: 26/34.** Five unit tests crashed with a memory fault (stack overflow, fixed upstream-style in patch 0005) and convbin "differed" on every line because Git for Windows had given the reference file CRLF line endings (the runner now ignores line endings). Both causes were reproduced on Linux before fixing.

**The two remaining differences are real, and explained.** Single, DGPS and static positioning are **bit-identical** to Linux. The two RTK kinematic modes are not:

| Mode | Epochs (QNX / Linux) | Fixed (Q=1) epochs (QNX / Linux) | Epochs fixed on both platforms |
|---|---|---|---|
| kinematic | 120 / 115 | 114 / 33 | 15, positions agree to 0.0 cm |
| combined forward/backward | 120 / 120 | 43 / 82 | 13, positions agree to 0.0 cm |

RTK kinematic mode resolves integer carrier-phase ambiguities with a ratio test, a hard threshold. A last-bit difference in a floating-point result can flip one fix/float decision, and the Kalman filter state then diverges from that epoch on. Where both platforms fix, they produce the same position to the centimetre. The Linux reference is stable across `-O0`, `-O2` and `-O3` builds (33 and 82 fixed epochs every time), so this is not compiler optimisation. Valgrind reports no uninitialised reads in this mode.

**A controlled experiment on Linux reproduces the QNX pattern.** [`tools/ulp_experiment.sh`](tools/ulp_experiment.sh) preloads a shim that moves every result of `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `exp`, `log` and `pow` by one unit in the last place. That is the size of the difference between two correct math libraries, such as glibc and QNX's libm. Then it re-runs all five cases, still on Linux:

| Mode | On QNX 8.0 | Linux with a 1-ULP math shift |
|---|---|---|
| single, DGPS, static | identical to Linux | positions and fix quality identical |
| kinematic | 33 → 114 fixed epochs | 33 → 65 fixed epochs |
| combined | 82 → 43 fixed epochs | 82 → 74 fixed epochs |

The same three modes are immune and the same two diverge. So the kinematic difference is a property of ambiguity resolution, not of QNX. A tie-reversing `qsort` changed nothing, which rules out sort order. Bit-identical kinematic output across two operating systems is therefore not achievable, even between two math libraries on the same OS. Neither platform is systematically better: QNX fixes more epochs in one mode and fewer in the other. These two checks are reported as **FAIL** because the criterion was bit-identical output, and we are not loosening it after the fact.

## Real-time benchmark (the QNX part)

`rtkbench` replays the rover/base observations through `rtkpos()`, the function `rtkrcv` calls for every live epoch. In paced mode the epochs are released by an absolute `CLOCK_MONOTONIC` timer, like a receiver streaming at 10 Hz. It measures solve latency with `ClockCycles()` and reports release jitter and deadline misses, which decide whether RTK output can feed a control loop. On the same data its fix/float statistics and final position match `rnx2rtkp` exactly.

```sh
export LD_LIBRARY_PATH=$PWD/lib
D=test/data/rinex; IN="-r $D/07590920.05o -b $D/30400920.05o -n $D/30400920.05n"
./bin/rtkbench $IN -l 50 -P 100 -p 40 -L          # 10 Hz, SCHED_FIFO 40, memory locked
./bin/cpu_load -p 10 &                            # saturate every core at priority 10
./bin/rtkbench $IN -l 50 -P 100 -p 40 -L          # RT priority: should be unaffected
./bin/rtkbench $IN -l 50 -P 100 -p 10             # same priority as the load: watch misses
slay cpu_load
```

| Condition (10 Hz) | Solve p50 / p99 / max | Release jitter p99 / max | Deadline misses |
|---|---|---|---|
| Linux host, idle, prio 40 (reference) | 660 µs / 1.1 ms / 1.3 ms | 418 / 893 µs | 0 / 360 |
| Linux host, all cores loaded, prio 40 (reference) | 551 µs / 807 µs / 2.5 ms | **50 / 50 ms** | 0 / 360 |
| Linux host, all cores loaded, prio 10 (reference) | 677 µs / 987 µs / 1.8 ms | 126 / 138 ms | **15 / 360** |
| **QNX 8.0 (VMware), idle, `-p 40 -L`** | 3.5 / 8.3 / 14.8 ms | 2.6 / 4.0 ms | **0 / 1,200** |
| **QNX, `cpu_load -p 10` on all cores, `-p 40 -L`** | 0.86 / 2.5 / 3.2 ms | 1.4 / 3.9 ms | **0 / 1,200** |
| **QNX, same load, `-p 10`** | 9.0 / 15.0 / 21.2 ms | 5.6 / 6.0 ms | **0 / 1,200** |

![Response-time distribution of the three QNX benchmark runs against the 100 ms epoch deadline (from the results page)](docs/report-benchmark.png)

QNX runs: `LOOPS=10 sh bench_qnx.sh`, 1,200 epochs per condition, fix rate 95.0 % in all three (identical solutions).

**What the QNX numbers show.**
- **With every core saturated, real-time priority protects the solver.** With the load running, the median solve is 0.86 ms at priority 40 and 9.0 ms when the solver shares priority 10 with the load: 10× slower, with p99 latency 6× worse (2.5 ms vs 15.0 ms). The solutions are identical in all three runs; only the timing changes.
- **The idle run is slower than the loaded run.** This is a VM effect, not a QNX one: when the guest is idle, VMware deschedules its vCPUs and the host CPU clocks down, so each epoch starts "cold". The same pattern shows up in the author's other QNX entry (SOCGuard).
- **Zero deadline misses everywhere**, because 100 ms per epoch is generous: even the worst same-priority solve (21 ms) fits. A faster receiver rate (20–50 Hz) or a heavier configuration would turn the same-priority tail into misses.

The Linux rows come from a different machine (a 2-vCPU cloud container on a stock, non-RT kernel), so compare their shape, not absolute numbers. There, the loaded real-time run already shows 50 ms jitter, and the same-priority run misses 15 of 360 deadlines.

## Upstreaming

The patches are written for upstream (one concern per commit, rationale in the message, Linux behaviour unchanged). Pull request: [rtklibexplorer/RTKLIB#975](https://github.com/rtklibexplorer/RTKLIB/pull/975) (5 commits, open, awaiting maintainer review).

## Notes and limitations

- `rtkrcv` and `str2str` build and start. Live operation with a physical receiver over a serial port was not tested (no GNSS hardware); the serial bit-rate patch follows QNX termios semantics.
- Qt GUI apps are not built (Qt is not part of the default SDP).
- `expected/` can be regenerated with `NATIVE=1 sh scripts/build-qnx.sh` and the commands in `run_tests_qnx.sh`.

## Project history

Created during the QNX Global Hackathon submission period (Nov 2 – Dec 15, 2026).

## License

BSD 2-Clause (matching upstream RTKLIB). See `LICENSE`.
