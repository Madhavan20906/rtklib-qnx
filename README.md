<div align="center">

# rtklib-qnx

### Centimetre-level GNSS positioning (RTKLIB) ported to QNX 8.0: built with `qcc`, verified against Linux on the target, benchmarked under real-time load, and sent upstream

[![Category: Open-Source Contribution & Ports](https://img.shields.io/badge/QNX_Global_Hackathon-Open--Source_Contribution_%26_Ports-0C5F63)](https://qnx.devpost.com/)
[![Upstream PR #975](https://img.shields.io/badge/Upstream_PR-rtklibexplorer%2FRTKLIB%23975-0B6CB0)](https://github.com/rtklibexplorer/RTKLIB/pull/975)
[![QNX SDP 8.0](https://img.shields.io/badge/QNX_SDP-8.0-171C1E)](https://qnx.software/en/developers/get-started/qnx-everywhere)
[![native](https://github.com/Madhavan20906/rtklib-qnx/actions/workflows/native.yml/badge.svg)](https://github.com/Madhavan20906/rtklib-qnx/actions/workflows/native.yml)
[![License: BSD-2-Clause](https://img.shields.io/badge/License-BSD--2--Clause-4D585C)](LICENSE)

**[Demo video (2:39)](https://youtu.be/2PndIxQ5CZo)** · **[Upstream PR](https://github.com/rtklibexplorer/RTKLIB/pull/975)** · **[Results on QNX](#results-on-the-qnx-80-target)** · **[Build](#build-host-windows-or-linux)**

![Results page generated from the QNX 8.0 run: 32/34 checks, kinematic RTK solutions computed on the target plotted at centimetre scale](docs/report-preview.png)

</div>

| | |
|---|---|
| **Category** | Open-Source Contribution & Ports |
| **Upstream project** | https://github.com/rtklibexplorer/RTKLIB, pinned to `c89aadd` (2026-12-10), referenced by URL and commit (this repository is **not a fork**) |
| **Upstream pull request** | [rtklibexplorer/RTKLIB#975](https://github.com/rtklibexplorer/RTKLIB/pull/975): all 5 patches, open, awaiting maintainer review |
| **QNX version** | QNX SDP 8.0 (QNX Everywhere licence) |
| **Target** | QNX 8.0 x86_64 in a VMware VM (`mkqnximage --type=vmware`); an aarch64le toolchain is included but has not been run on hardware |
| **Toolchain** | `qcc` / `q++` 12.2 (`gcc_ntox86_64`) through the CMake toolchain [`qnx/qnx-x86_64.cmake`](qnx/qnx-x86_64.cmake), from a Windows 11 host |
| **Proof it runs on QNX** | [Live test run over SSH in the video](https://youtu.be/2PndIxQ5CZo), [results page from the target](docs/qnx-run-report.html), [benchmark](#real-time-benchmark-the-qnx-part) |

---

## In one minute

[RTKLIB](https://github.com/rtklibexplorer/RTKLIB) is the most widely used open-source engine for **RTK and PPP GNSS positioning**. It turns raw satellite measurements from a rover receiver and a base station into a position accurate to a few centimetres. Autonomous vehicles, agricultural robots, drones and survey equipment use it, and it is exactly the kind of workload that runs next to control software on a safety-relevant QNX computer.

**Before this port it did not build for QNX.** It had no QNX handling, and it is absent from [qnx-ports](https://github.com/qnx-ports/build-files) and [oss.qnx.com](https://oss.qnx.com).

**What this repository delivers:**

| | |
|---|---|
| **5 upstream-ready patches** | Two found only by building and running on QNX: a POSIX-level compile failure and a stack overflow that crashed five unit tests. All open as [PR #975](https://github.com/rtklibexplorer/RTKLIB/pull/975), with Linux kept green (70/70). |
| **One-command cross-build** | Fetch upstream at the pinned commit, apply the patches, build with `qcc` and stage everything for the target, from Windows or Linux |
| **On-target verification** | 34 checks against Linux reference outputs. **32/34 pass**; the two differences are proven to be numerical sensitivity of RTK ambiguity resolution, not port bugs, by a controlled 1-ULP experiment. |
| **A real-time benchmark** | `rtkbench` runs RTKLIB's per-epoch solver under `SCHED_FIFO` with an absolute 10 Hz timer and `ClockCycles()` timing. It shows the median solve is **10× faster** under full CPU load at real-time priority than at the load's priority. |
| **A results page** | Centimetre precision plot, check matrix and response-time distributions, generated from the target's output |

## How the port works

```mermaid
flowchart LR
    UP["rtklibexplorer/RTKLIB<br/>pinned c89aadd"] --> B
    P["patches/0001–0005"] --> B
    TC["qnx/qnx-x86_64.cmake<br/>qcc / q++ 12.2"] --> B
    B["scripts/build-qnx.bat / .sh<br/>clone · apply · cross-build · stage"] --> ST["stage/rtklib-x86_64<br/>librtklib.so, rnx2rtkp, convbin,<br/>rtkrcv, str2str, rtkbench, cpu_load,<br/>unit tests, data, expected/"]
    ST -- scp --> Q
    subgraph Q["QNX 8.0 target"]
        T["run_tests_qnx.sh<br/>28 unit tests<br/>5 positioning modes<br/>receiver decoding"]
        BE["bench_qnx.sh<br/>rtkbench x 3 conditions"]
    end
    Q -- "out/" --> R["scripts/make_report.py<br/>results page"]
    P --> PR["Upstream PR #975"]
```

## How it uses QNX (evidence for reviewers)

| QNX feature | Use in this port | Where |
|---|---|---|
| **QNX SDP 8.0 toolchain** (`qcc` / `q++`, `CMAKE_SYSTEM_NAME QNX`, sysroot) | Cross-builds the library, command-line apps, unit tests and benchmark | [`qnx/qnx-x86_64.cmake`](qnx/qnx-x86_64.cmake), [`scripts/build-qnx.bat`](scripts/build-qnx.bat), [`scripts/build-qnx.sh`](scripts/build-qnx.sh) |
| **libsocket** | BSD sockets live in `libsocket` on QNX; linked when `CMAKE_SYSTEM_NAME` is `QNX` | [`patches/0001`](patches/0001-cmake-link-Threads-Threads-and-libsocket-on-QNX.patch) |
| **QNX termios** (`__QNX__`, `_QNX_SOURCE`, numeric `speed_t`) | Serial bit rates up to 921600 for GNSS receivers | [`patches/0002`](patches/0002-stream-support-QNX-serial-bit-rates.patch) |
| **QNX header POSIX-level checks** | `rtkrcv` fails to compile at `_POSIX_C_SOURCE 2`; raised to `200112L` | [`patches/0004`](patches/0004-rtkrcv-raise-POSIX_C_SOURCE-in-vt.c.patch) |
| **QNX main-thread stack size** | Five unit tests overflowed the stack on QNX only; large structs moved off the stack | [`patches/0005`](patches/0005-test-keep-large-structs-off-the-stack.patch) |
| **`ClockCycles()` + `SYSPAGE_ENTRY(qtime)->cycles_per_sec`** | Cycle-accurate solve latency | [`bench/rtkbench.c`](bench/rtkbench.c) L42–43 |
| **`SCHED_FIFO` + `mlockall()`** | Real-time solver thread with locked memory | [`bench/rtkbench.c`](bench/rtkbench.c) L139–142 |
| **`clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME)`** | Drift-free 10 Hz epoch release, like a live receiver | [`bench/rtkbench.c`](bench/rtkbench.c) L176 |
| **`rtkpos()`**, the solver `rtkrcv` calls per live epoch | The workload being timed | [`bench/rtkbench.c`](bench/rtkbench.c) L189 |
| **Priority-controlled CPU load** | Saturates every core at a chosen priority | [`bench/cpu_load.c`](bench/cpu_load.c) |

## Repository layout

| | |
|---|---|
| [`patches/`](patches/) | 5 upstream-ready patches (`git format-patch`, with the rationale in each commit message) |
| [`qnx/`](qnx/) | CMake toolchains for QNX 8.0 x86_64 (tested) and aarch64le (untested) |
| [`scripts/build-qnx.sh`](scripts/build-qnx.sh) / [`.bat`](scripts/build-qnx.bat) | fetch upstream at the pinned commit, apply patches, cross-build, stage for the target |
| [`scripts/run_tests_qnx.sh`](scripts/run_tests_qnx.sh) | on-target test runner: RTKLIB unit tests plus regression against Linux reference outputs |
| [`expected/`](expected/) | reference outputs produced on Linux x86_64 from the same patched sources |
| [`bench/rtkbench.c`](bench/rtkbench.c), [`bench/cpu_load.c`](bench/cpu_load.c) | **QNX real-time benchmark**: per-epoch RTK solve latency, release jitter and deadline misses under load |
| [`scripts/bench_qnx.sh`](scripts/bench_qnx.sh) | runs the three benchmark conditions on the target |
| [`scripts/make_report.py`](scripts/make_report.py) | turns a target run into a **results page** |
| [`tools/ulp_shift.c`](tools/ulp_shift.c), [`tools/ulp_experiment.sh`](tools/ulp_experiment.sh) | the 1-ULP math-library experiment that explains the kinematic differences |
| [`docs/`](docs/) | results page and screenshots from the real QNX run, upstream PR text |

---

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

The full page from that run is in the repo: [`docs/qnx-run-report.html`](docs/qnx-run-report.html) (download it and open it in a browser; it is a single self-contained file).

## Results on the QNX 8.0 target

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

The patches are written for upstream:
- one concern per commit, with the rationale in the commit message;
- Linux behaviour unchanged (CTest 70/70; compiler warnings identical to the unpatched baseline).

**Pull request:** [rtklibexplorer/RTKLIB#975](https://github.com/rtklibexplorer/RTKLIB/pull/975), 5 commits, open and awaiting maintainer review. The PR description is also kept in [`docs/upstream-pr.md`](docs/upstream-pr.md). Upstream is actively maintained and merges outside contributions regularly.

Both patches that only the QNX target revealed also fix latent problems on other platforms:
- **0003** makes configuring possible on minimal Linux hosts without BLAS.
- **0005** makes the unit tests pass with a 256 KB stack anywhere.

## How rtklib-qnx answers the judging criteria

| Criterion | The short answer | Evidence |
|---|---|---|
| **Technological Implementation** | A 182k-line C library cross-built with the QNX SDP 8.0 toolchain. Two QNX-only defects were found on the target, fixed at the root and reproduced on Linux. There is an on-target regression suite against Linux references, and a real-time benchmark using `ClockCycles`, `SCHED_FIFO`, `mlockall` and absolute timers. | [What had to change](#what-had-to-change-and-why), [evidence table](#how-it-uses-qnx-evidence-for-reviewers), [`bench/rtkbench.c`](bench/rtkbench.c) |
| **Design** | A complete, reproducible port: one-command build from Windows or Linux, pinned upstream, a test runner, a benchmark script, a generated results page and honest run notes for the next person | [Build](#build-host-windows-or-linux), [results page](docs/qnx-run-report.html), [video](https://youtu.be/2PndIxQ5CZo) |
| **Potential Impact** | Centimetre GNSS is core to autonomous vehicles, agricultural robots, drones and surveying, all QNX markets. Now it builds on QNX and the fixes are on their way upstream, so every RTKLIB user benefits, not only this repository. | [Upstream PR #975](https://github.com/rtklibexplorer/RTKLIB/pull/975) |
| **Innovation & AI Creativity** | Verification goes beyond "it compiles": every epoch is compared to Linux, and a controlled 1-ULP math-library experiment explains the one class of difference instead of hiding it. The port was scoped with the author's own tool, [qnx-port-doctor](https://github.com/Madhavan20906/qnx-port-doctor), which learned a new rule from this port. | [1-ULP experiment](tools/ulp_experiment.sh), [qnx-port-doctor](https://github.com/Madhavan20906/qnx-port-doctor) |

## Notes and limitations

- `rtkrcv` and `str2str` build and start. Live operation with a physical receiver over a serial port was not tested (no GNSS hardware); the serial bit-rate patch follows QNX termios semantics.
- Qt GUI apps are not built (Qt is not part of the default SDP).
- `expected/` can be regenerated with `NATIVE=1 sh scripts/build-qnx.sh` and the commands in `run_tests_qnx.sh`.

## Project history and credits

Created during the QNX Global Hackathon submission period (Nov 2 – Dec 15, 2026), solo, by Madhavan P. RTKLIB is by T. Takasu and contributors; this port builds on the actively maintained [rtklibexplorer/RTKLIB](https://github.com/rtklibexplorer/RTKLIB) (upstream licence note in [`NOTICE`](NOTICE)). The port's own code was written for this submission: patches, toolchains, scripts, `rtkbench`, `cpu_load`, the report generator and the ULP experiment.

## License

BSD 2-Clause (matching upstream RTKLIB). See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
