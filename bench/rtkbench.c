/*
 * rtkbench.c - per-epoch RTK solution latency benchmark (QNX 8.0 port of RTKLIB)
 *
 * Feeds recorded rover + base RINEX observations through rtkpos(), the same
 * function rtkrcv calls for every live epoch, and measures how long each epoch
 * takes to solve. In paced mode (-P) epochs are released by an absolute
 * periodic clock, like a receiver delivering 10 Hz data. The tool then reports
 * release jitter, solve latency and deadline misses, which is what decides
 * whether RTK output can feed a vehicle or robot control loop.
 *
 *   rtkbench -r rover.obs -b base.obs -n nav [-x X -y Y -z Z]
 *            [-m kin|static|dgps] [-l loops] [-P period_ms] [-p prio] [-L] [-o epochs.csv]
 *
 *   -p prio   run SCHED_FIFO at this priority (QNX: 1..63 for normal users as root)
 *   -L        mlockall(): pre-fault and lock memory (standard RT practice)
 *   -o file   write one CSV row per epoch (loop, epoch, solve_us, jitter_us, quality, lat, lon, h)
 *             for scripts/make_report.py
 */
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include "rtklib.h"
#ifdef __QNX__
#include <sys/neutrino.h>
#include <sys/syspage.h>
#endif

#define HIST_US 200000   /* 0..200 ms in 1 us bins */

static uint32_t *g_hist_solve, *g_hist_jit;

static uint64_t now_ns(void)
{
#ifdef __QNX__
    static uint64_t cps;
    if (!cps) cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    uint64_t c = ClockCycles();
    return (c / cps) * 1000000000ull + (c % cps) * 1000000000ull / cps;
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
#endif
}

static void hist_add(uint32_t *h, uint64_t ns)
{
    uint64_t us = ns / 1000;
    h[us > HIST_US ? HIST_US : us]++;
}

static double hist_pct(const uint32_t *h, double p)
{
    uint64_t n = 0, acc = 0;
    for (int k = 0; k <= HIST_US; k++) n += h[k];
    if (!n) return 0;
    for (int k = 0; k <= HIST_US; k++) { acc += h[k]; if (acc > p * (double)n) return k; }
    return HIST_US;
}

static double hist_max(const uint32_t *h)
{
    for (int k = HIST_US; k >= 0; k--) if (h[k]) return k;
    return 0;
}

static void usage(void)
{
    fprintf(stderr, "usage: rtkbench -r rover.obs -b base.obs -n nav [-x X -y Y -z Z] "
                    "[-m kin|static|dgps] [-l loops] [-P period_ms] [-p prio] [-L] [-q] [-o epochs.csv]\n");
    exit(2);
}

int main(int argc, char **argv)
{
    const char *frov = NULL, *fbase = NULL, *fnav = NULL, *mode = "kin", *fcsv = NULL;
    double rb[3] = { -3978241.958, 3382840.234, 3649900.853 };  /* base of RTKLIB test data */
    int loops = 20, prio = 0, lock = 0, quiet = 0, opt;
    double period_ms = 0;

    while ((opt = getopt(argc, argv, "r:b:n:x:y:z:m:l:P:p:Lqo:")) != -1) {
        switch (opt) {
        case 'r': frov = optarg; break;
        case 'b': fbase = optarg; break;
        case 'n': fnav = optarg; break;
        case 'x': rb[0] = atof(optarg); break;
        case 'y': rb[1] = atof(optarg); break;
        case 'z': rb[2] = atof(optarg); break;
        case 'm': mode = optarg; break;
        case 'l': loops = atoi(optarg); break;
        case 'P': period_ms = atof(optarg); break;
        case 'p': prio = atoi(optarg); break;
        case 'L': lock = 1; break;
        case 'q': quiet = 1; break;
        case 'o': fcsv = optarg; break;
        default: usage();
        }
    }
    if (!frov || !fbase || !fnav) usage();

    static obs_t obs = {0};   /* static: nav_t + rtk_t are ~1 MB, more than QNX's default main-thread stack */
    static nav_t nav = {0};
    static sta_t sta[2];
    if (readrnx(frov, 1, "", &obs, &nav, sta) < 0 || readrnx(fbase, 2, "", &obs, &nav, sta + 1) < 0 ||
        readrnx(fnav, 0, "", NULL, &nav, NULL) < 0) {
        fprintf(stderr, "rtkbench: cannot read input files\n");
        return 1;
    }
    if (sortobs(&obs) <= 0) { fprintf(stderr, "rtkbench: no observation epochs\n"); return 1; }
    uniqnav(&nav);
    int nobs = obs.n;
    if (nav.n <= 0) { fprintf(stderr, "rtkbench: no GPS ephemerides\n"); return 1; }

    /* group sorted observations into epochs: rover (rcv 1) first, then base (rcv 2) */
    int *ep_start = malloc(sizeof(int) * (size_t)(nobs + 1)), nep = 0;
    for (int i = 0; i < nobs;) {
        int j = i;
        while (j < nobs && fabs(timediff(obs.data[j].time, obs.data[i].time)) < DTTOL) j++;
        ep_start[nep++] = i;
        i = j;
    }
    ep_start[nep] = nobs;

    prcopt_t popt = prcopt_default;
    popt.mode = !strcmp(mode, "static") ? PMODE_STATIC : !strcmp(mode, "dgps") ? PMODE_DGPS : PMODE_KINEMA;
    popt.nf = 2;
    popt.navsys = SYS_GPS;
    popt.elmin = 15.0 * D2R;
    popt.refpos = POSOPT_POS_XYZ;   /* base position given as ECEF xyz (rb) */
    popt.modear = ARMODE_CONT;
    memcpy(popt.rb, rb, sizeof rb);

    if (lock && mlockall(MCL_CURRENT | MCL_FUTURE) != 0) perror("mlockall");
    if (prio > 0) {
        struct sched_param sp = { .sched_priority = prio };
        int e = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
        if (e) fprintf(stderr, "rtkbench: SCHED_FIFO %d failed: %s\n", prio, strerror(e));
    }

    g_hist_solve = calloc(HIST_US + 1, sizeof(uint32_t));
    g_hist_jit = calloc(HIST_US + 1, sizeof(uint32_t));
    long epochs = 0, nfix = 0, nfloat = 0, nother = 0, misses = 0;
    double sum_ms = 0;
    uint64_t period_ns = (uint64_t)(period_ms * 1e6);
    struct timespec next;
    clock_gettime(CLOCK_MONOTONIC, &next);
    double last_pos[3] = {0};

    printf("rtkbench: %d epochs x %d loops, mode %s, %s, %s, mlock %s\n", nep, loops, mode,
           period_ns ? "paced" : "free-running", prio ? "SCHED_FIFO" : "default priority",
           lock ? "on" : "off");
    if (prio) printf("          SCHED_FIFO priority %d\n", prio);
    if (period_ns) printf("          epoch period %.1f ms (%.1f Hz)\n", period_ms, 1000.0 / period_ms);

    FILE *csv = NULL;
    if (fcsv) {
        if (!(csv = fopen(fcsv, "w"))) { perror(fcsv); return 1; }
        fprintf(csv, "loop,epoch,solve_us,jitter_us,quality,lat,lon,h\n");
    }

    static rtk_t rtk;
    for (int l = 0; l < loops; l++) {
        rtkinit(&rtk, &popt);
        for (int e = 0; e < nep; e++) {
            uint64_t release = 0;
            if (period_ns) {
                next.tv_nsec += (long)(period_ns % 1000000000ull);
                next.tv_sec += (time_t)(period_ns / 1000000000ull);
                if (next.tv_nsec >= 1000000000L) { next.tv_nsec -= 1000000000L; next.tv_sec++; }
                while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, NULL) == EINTR) {}
                release = (uint64_t)next.tv_sec * 1000000000ull + (uint64_t)next.tv_nsec;
            }
            uint64_t t0 = now_ns();
#ifdef __QNX__
            /* ClockCycles() and CLOCK_MONOTONIC share an epoch only approximately;
               measure jitter with the same clock that released us */
            struct timespec w; clock_gettime(CLOCK_MONOTONIC, &w);
            uint64_t woke = (uint64_t)w.tv_sec * 1000000000ull + (uint64_t)w.tv_nsec;
#else
            uint64_t woke = t0;
#endif
            int n = ep_start[e + 1] - ep_start[e];
            rtkpos(&rtk, obs.data + ep_start[e], n, &nav);
            uint64_t dt = now_ns() - t0;

            hist_add(g_hist_solve, dt);
            sum_ms += dt / 1e6;
            uint64_t jit = 0;
            if (period_ns) {
                jit = woke > release ? woke - release : 0;
                hist_add(g_hist_jit, jit);
                if (jit + dt > period_ns) misses++;
            }
            if (csv) {
                double p[3] = {0, 0, 0};
                if (rtk.sol.stat) ecef2pos(rtk.sol.rr, p);
                fprintf(csv, "%d,%d,%.2f,%.2f,%d,%.9f,%.9f,%.4f\n", l, e, dt / 1e3, jit / 1e3,
                        rtk.sol.stat, p[0] * R2D, p[1] * R2D, p[2]);
            }
            epochs++;
            if (rtk.sol.stat == SOLQ_FIX) nfix++;
            else if (rtk.sol.stat == SOLQ_FLOAT) nfloat++;
            else nother++;
            if (rtk.sol.stat) memcpy(last_pos, rtk.sol.rr, sizeof last_pos);
        }
        rtkfree(&rtk);
        if (!quiet && (l + 1) % 5 == 0)
            printf("  loop %3d/%d  solve p99 %.0f us  max %.0f us\n", l + 1, loops,
                   hist_pct(g_hist_solve, 0.99), hist_max(g_hist_solve));
    }

    double llh[3];
    ecef2pos(last_pos, llh);
    printf("\nsolutions: %ld epochs  fix %ld (%.1f%%)  float %ld  other %ld\n", epochs, nfix,
           100.0 * nfix / epochs, nfloat, nother);
    printf("last solution: lat %.8f  lon %.8f  h %.3f m\n", llh[0] * R2D, llh[1] * R2D, llh[2]);
    printf("solve latency: mean %.0f us  p50 %.0f us  p99 %.0f us  max %.0f us\n",
           sum_ms * 1000.0 / epochs, hist_pct(g_hist_solve, 0.5), hist_pct(g_hist_solve, 0.99),
           hist_max(g_hist_solve));
    if (period_ns)
        printf("release jitter: p50 %.0f us  p99 %.0f us  max %.0f us   deadline misses: %ld / %ld\n",
               hist_pct(g_hist_jit, 0.5), hist_pct(g_hist_jit, 0.99), hist_max(g_hist_jit), misses, epochs);
    if (csv) fclose(csv);
    freeobs(&obs);
    freenav(&nav, 0xFF);
    return 0;
}
