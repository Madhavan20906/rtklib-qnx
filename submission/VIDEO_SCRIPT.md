# Video script: rtklib-qnx (target 2:30, hard limit 3:00)

**Setup:** VM running with `rtklib-x86_64/` copied over; a host terminal; the patches open in VS Code.

| Time | Screen | Say |
|---|---|---|
| 0:00–0:15 | README header | "Autonomous vehicles and robots need centimeter positioning. RTKLIB is the open-source engine for it, and until now it didn't build on QNX." |
| 0:15–0:45 | The 5 patches in VS Code | "Five problems: a hard-coded pthread library and a missing libsocket; serial baud constants QNX doesn't define, which I fixed with QNX's numeric speed_t; tests that refused to configure without BLAS; rtkrcv asking for a 1992 POSIX level that QNX's strict headers reject; and five unit tests that crashed on QNX because they put a megabyte on the stack. One patch each, written for upstream." |
| 0:45–1:00 | Host: `scripts\build-qnx.bat x86_64` (sped up) | "One command fetches upstream at a pinned commit, patches it and cross-builds with qcc." |
| 1:00–1:35 | VM: `sh run_tests_qnx.sh` | Let it scroll. "RTKLIB's own unit tests, then positioning in five modes compared epoch by epoch with Linux, then receiver decoding line for line." Freeze on the summary: 32 of 34 checks pass on QNX; the two kinematic RTK differences are explained in the README. |
| 1:35–2:15 | VM: `rtkbench` three runs (idle/RT, load/RT, load/naive) | "rtkbench feeds real GNSS data through RTKLIB's live solver at 10 Hz. With every core saturated, at real-time priority the median solve is under a millisecond. Put it at the load's priority and it's 9 milliseconds, ten times slower, with the same answers. Here every run still fits the 100 ms epoch; at higher rates that margin is what decides." |
| 2:15–2:30 | `out/report.html` in the browser: precision plot, then the response-time chart | "Every fixed solution computed on QNX sits within about a centimeter. And the timing chart shows why RTK belongs on an RTOS. Patches are going upstream; everything is on GitHub." |
