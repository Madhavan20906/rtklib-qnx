# Pull request text for rtklibexplorer/RTKLIB

**Branch:** `Madhavan20906:qnx-portability` → `rtklibexplorer:main`

**Title:**

Build and run on QNX 8.0, plus portability fixes that also help other platforms

**Description:**

This adds QNX 8.0 support to the CMake build and fixes five portability problems. All of them came up while building RTKLIB with QNX's `qcc` and running it on a QNX 8.0 x86_64 target. Each commit addresses one problem and explains it in its message. Linux behaviour is unchanged.

| Commit | Problem | Fix |
|---|---|---|
| `cmake: link Threads::Threads, and libsocket on QNX` | `target_link_libraries(rtklib m pthread)` hard-codes a Linux library name. On QNX the BSD socket API used by `stream.c` lives in `libsocket`. | Use `Threads::Threads`, and add `socket` when `CMAKE_SYSTEM_NAME` is QNX. |
| `stream: support QNX serial bit rates` | QNX takes the "regular Linux" branch, which uses `B460800`/`B921600`. QNX termios does not define these, so the build fails. | Add a `__QNX__` branch. On QNX `speed_t` is the numeric bit rate, so the full 300–921600 table is kept. Also define `_QNX_SOURCE` next to `_DARWIN_C_SOURCE`. |
| `test: make BLAS/LAPACK optional for unit tests` | `find_package(BLAS/LAPACK REQUIRED)` makes the whole project fail to configure when BLAS is not installed. This also happens on minimal Linux hosts. RTKLIB only uses BLAS with `-DLAPACK`. | Look them up `QUIET`ly and link them only when found. |
| `rtkrcv: raise _POSIX_C_SOURCE in vt.c to 200112L` | `vt.c` requests `_POSIX_C_SOURCE 2` but includes `<pthread.h>` through `rtklib.h`. Strict headers (QNX) reject threads below POSIX.1b-1993. | Use `200112L`, as every other RTKLIB source already does. This only exposes more interfaces. |
| `test: keep large RTKLIB structs off the stack in unit tests` | `t_rinex`, `t_preceph`, `t_gloeph`, `t_ionex` and `t_tle` put about 1 MB of `nav_t`/`obs_t`/`tle_t` on the stack. On QNX's smaller default main-thread stack they crash. On Linux the crash reproduces with `ulimit -s 512`. | Make those locals `static`. Each test function runs once, so behaviour is unchanged, and the tests now pass with a 256 KB stack. |

**Testing**

- **Linux x86_64 (GCC 13):** `ctest` 70/70 passed. The build gives the same compiler warnings with and without this branch, so no new warnings.
- **QNX 8.0 x86_64 (cross-built with `qcc` 12.2, run in a VMware target):**
  - Unit tests 28/28 passed.
  - `rnx2rtkp` single, DGPS and static solutions are bit-identical to the Linux output.
  - `convbin` u-blox → RINEX is line-for-line identical.
  - The two RTK kinematic modes are not bit-identical. Ambiguity resolution diverges after a last-bit floating-point difference, but where both platforms report a fixed solution the positions agree to 0.0 cm.

The full QNX build scripts, toolchain files, on-target test runner and results are at https://github.com/Madhavan20906/rtklib-qnx.

I'm happy to split this into separate PRs or adjust anything to match the project's conventions.
