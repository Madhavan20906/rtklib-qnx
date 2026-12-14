#!/usr/bin/env python3
"""Build a self-contained HTML results page from a target run.

  # on the QNX target
  sh run_tests_qnx.sh && sh bench_qnx.sh
  # on the host
  scp -r root@<target-ip>:rtklib-x86_64/out .
  python scripts/make_report.py out            # -> out/report.html

Python standard library only. The page is static (inline SVG, no scripts, no network).
"""
import argparse
import csv
import html
import math
import os
import statistics
import sys

RUNS = [("idle_rt", "Idle, real-time priority 40", "#2D5F8A"),
        ("load_rt", "All cores loaded, priority 40", "#1D7F57"),
        ("load_same_prio", "All cores loaded, same priority as the load", "#B83227")]
PERIOD_US = 100_000


def esc(s):
    return html.escape(str(s))


def read_results(path):
    platform, sections, total = "", {}, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("|")
            if parts[0] == "PLATFORM":
                platform = "|".join(parts[1:])
            elif parts[0] in ("PASS", "FAIL") and len(parts) >= 3:
                sections.setdefault(parts[1], []).append((parts[0], "|".join(parts[2:])))
            elif parts[0] == "TOTAL":
                total = (int(parts[1]), int(parts[2]))
    return platform, sections, total


def read_pos(path):
    pts = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("%") or not line.strip():
                continue
            f = line.split()
            try:
                pts.append((float(f[2]), float(f[3]), float(f[4]), int(f[5])))
            except (ValueError, IndexError):
                pass
    return pts


def read_bench(path):
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append((float(r["solve_us"]), float(r["jitter_us"]), int(r["quality"])))
    return rows


def pct(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(p * len(s)))]


def fmt_us(us):
    if us >= 1000:
        return f"{us / 1000:.1f} ms" if us < 10000 else f"{us / 1000:.0f} ms"
    return f"{us:.0f} µs"


# ---------------------------------------------------------------- precision plot
def target_plot(pts):
    if not pts:
        return "<p class='muted'>No positioning output found (out/kinematic.pos).</p>", ""
    fixed = [p for p in pts if p[3] == 1] or pts
    lat0 = statistics.mean(p[0] for p in fixed)
    lon0 = statistics.mean(p[1] for p in fixed)
    R = 6378137.0
    def en(p):
        return ((p[1] - lon0) * math.pi / 180 * R * math.cos(math.radians(lat0)) * 100,
                (p[0] - lat0) * math.pi / 180 * R * 100)
    size, half, rmax = 420, 200, 10.0       # +-10 cm view
    k = half / rmax
    cx = cy = size / 2
    out = [f'<svg viewBox="0 0 {size} {size}" role="img" aria-label="Horizontal scatter of RTK solutions in centimeters">']
    for r in (1, 2, 5, 10):
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{r * k:.1f}" class="ring"/>' +
                   (f'<text x="{cx + r * k - 3:.1f}" y="{cy + 13}" class="rl" text-anchor="end">{r} cm</text>' if r > 1 else ""))
    out.append(f'<line x1="{cx - half}" y1="{cy}" x2="{cx + half}" y2="{cy}" class="axis"/>'
               f'<line x1="{cx}" y1="{cy - half}" x2="{cx}" y2="{cy + half}" class="axis"/>'
               f'<text x="{cx + half - 8}" y="{cy - 6}" class="rl" text-anchor="end">E</text>'
               f'<text x="{cx + 6}" y="{cy - half + 22}" class="rl">N</text>')
    outside = 0
    for q, cls in ((2, "float"), (1, "fix")):
        for p in pts:
            if p[3] != q:
                continue
            e, n = en(p)
            if math.hypot(e, n) > rmax:
                outside += 1
                continue
            out.append(f'<circle cx="{cx + e * k:.1f}" cy="{cy - n * k:.1f}" r="{3.2 if q == 1 else 2.6}" class="{cls}"/>')
    out.append("</svg>")
    fx = [en(p) for p in pts if p[3] == 1]
    nfix, nfl = len(fx), sum(1 for p in pts if p[3] == 2)
    if len(fx) > 1:
        sd_e = statistics.pstdev([e for e, _ in fx]); sd_n = statistics.pstdev([n for _, n in fx])
        r95 = pct([math.hypot(e, n) for e, n in fx], 0.95)
        stats = (f"<li><b>{nfix}</b> fixed solutions: spread {sd_e:.1f} cm east, {sd_n:.1f} cm north, "
                 f"95 % within <b>{r95:.1f} cm</b> of their mean</li>")
    else:
        stats = f"<li><b>{nfix}</b> fixed solutions</li>"
    stats += f"<li><b>{nfl}</b> float solutions" + (f", {outside} outside the 10 cm view" if outside else "") + "</li>"
    return "".join(out), stats


# ---------------------------------------------------------------- timing CDF
def cdf_plot(runs):
    W, H, L, B, T, Rr = 1000, 380, 70, 44, 16, 18
    lo, hi = 1, 6                     # 10 us .. 1 s
    X = lambda us: L + (math.log10(max(us, 10)) - lo) / (hi - lo) * (W - L - Rr)
    Y = lambda f: T + (1 - f) * (H - T - B)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Distribution of epoch response time per run">']
    for v, lab in ((10, "10 µs"), (100, "100 µs"), (1000, "1 ms"), (10000, "10 ms"), (100000, "100 ms"), (1000000, "1 s")):
        o.append(f'<line x1="{X(v):.1f}" y1="{T}" x2="{X(v):.1f}" y2="{H - B}" class="grid"/>'
                 f'<text x="{X(v):.1f}" y="{H - B + 18}" class="tick" text-anchor="middle">{lab}</text>')
    for f in (0, 0.25, 0.5, 0.75, 1.0):
        o.append(f'<line x1="{L}" y1="{Y(f):.1f}" x2="{W - Rr}" y2="{Y(f):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{Y(f) + 4:.1f}" class="tick" text-anchor="end">{int(f * 100)}%</text>')
    o.append(f'<line x1="{X(PERIOD_US):.1f}" y1="{T}" x2="{X(PERIOD_US):.1f}" y2="{H - B}" class="deadline"/>'
             f'<text x="{X(PERIOD_US) - 6:.1f}" y="{Y(0.08):.1f}" class="dl" text-anchor="end">100 ms epoch deadline</text>')
    for key, label, col, rows in runs:
        resp = sorted(s + j for s, j, _ in rows)
        if not resp:
            continue
        n = len(resp)
        step = max(1, n // 400)
        d = " ".join(f"{'M' if i == 0 else 'L'}{X(v):.1f},{Y((i + 1) / n):.1f}" for i, v in enumerate(resp) if i % step == 0 or i == n - 1)
        o.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="2.2"/>')
    o.append(f'<text x="{(W + L) / 2}" y="{H - 6}" class="tick" text-anchor="middle">epoch response time (release jitter + solve), log scale</text>'
             f'<text x="12" y="{(T + H - B) / 2:.1f}" class="tick" text-anchor="middle" transform="rotate(-90 12 {(T + H - B) / 2:.1f})">share of epochs</text>')
    o.append("</svg>")
    return "".join(o)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir", help="the out/ folder copied from the target")
    ap.add_argument("-o", "--output", help="HTML path (default <outdir>/report.html)")
    a = ap.parse_args()
    d = a.outdir
    res_path = os.path.join(d, "results.txt")
    if not os.path.exists(res_path):
        sys.exit(f"{res_path} not found: run run_tests_qnx.sh on the target first")
    platform, sections, total = read_results(res_path)
    passed, failed = total or (sum(1 for v in sections.values() for s, _ in v if s == "PASS"),
                               sum(1 for v in sections.values() for s, _ in v if s == "FAIL"))
    target_svg, target_stats = target_plot(read_pos(os.path.join(d, "kinematic.pos")) if os.path.exists(os.path.join(d, "kinematic.pos")) else [])

    runs = []
    for key, label, col in RUNS:
        p = os.path.join(d, f"bench_{key}.csv")
        if os.path.exists(p):
            runs.append((key, label, col, read_bench(p)))

    is_qnx = "QNX" in platform.upper()
    plat_short = platform.split()[0] + " " + (platform.split()[2] if len(platform.split()) > 2 else "") if platform else "unknown"

    # checks
    chk = []
    for sec, items in sections.items():
        np_, nf = sum(1 for s, _ in items if s == "PASS"), sum(1 for s, _ in items if s == "FAIL")
        lis = "".join(f'<li class="{"ok" if s == "PASS" else "no"}"><span>{"passed" if s == "PASS" else "failed"}</span>{esc(n)}</li>' for s, n in items)
        chk.append(f'<details {"open" if nf else ""}><summary><b>{esc(sec)}</b><span class="{"allok" if not nf else "somefail"}">{np_}/{len(items)} passed</span></summary><ul class="checks">{lis}</ul></details>')

    # timing table
    trs = []
    for key, label, col, rows in runs:
        solve = [s for s, _, _ in rows]; jit = [j for _, j, _ in rows]
        miss = sum(1 for s, j, _ in rows if s + j > PERIOD_US)
        trs.append(f'<tr><td><span class="sw" style="background:{col}"></span>{esc(label)}</td>'
                   f'<td>{fmt_us(pct(solve, .5))}</td><td>{fmt_us(pct(solve, .99))}</td><td>{fmt_us(max(solve))}</td>'
                   f'<td>{fmt_us(pct(jit, .99))}</td><td>{fmt_us(max(jit))}</td>'
                   f'<td class="{"bad" if miss else ""}">{miss} / {len(rows)}</td></tr>')
    timing = (f'<div class="plot">{cdf_plot(runs)}</div><table><thead><tr><th>Run (10 Hz epochs)</th><th>Solve p50</th><th>p99</th><th>max</th>'
              f'<th>Jitter p99</th><th>max</th><th>Deadline misses</th></tr></thead><tbody>{"".join(trs)}</tbody></table>') if runs else \
        "<p class='muted'>No benchmark results yet: run <code>sh bench_qnx.sh</code> on the target.</p>"

    verdict = (f"All {passed} checks passed" if not failed else f"{passed} of {passed + failed} checks passed") + \
              (" on QNX 8.0." if is_qnx else f" on {esc(plat_short)} (host reference run).")
    page = TEMPLATE.format(verdict=verdict, platform=esc(platform), target=target_svg, target_stats=target_stats,
                           checks="".join(chk), timing=timing,
                           note="" if is_qnx else '<p class="warn">This report was generated from a host run, not from a QNX target. Copy <code>out/</code> from the QNX VM to produce the real one.</p>')
    outp = a.output or os.path.join(d, "report.html")
    with open(outp, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("wrote", outp)


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RTKLIB on QNX 8.0: results</title>
<style>
:root{{--paper:#F7F8F5;--card:#FFFFFF;--ink:#1C2620;--muted:#66736B;--line:#D9DED6;--fix:#1D7F57;--float:#CC8A1E;--bad:#B83227;
  --sans:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
  --display:"Segoe UI Variable Display","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}}
.wrap{{max-width:1100px;margin:0 auto;padding:40px 28px 60px}}
h1{{font:650 40px/1.08 var(--display);letter-spacing:-.02em;margin:0}}
.lead{{font-size:18px;margin:12px 0 4px}}
.muted{{color:var(--muted)}}
code{{font:13px "Cascadia Code",Consolas,monospace}}
.warn{{background:#FFF4E0;border:1px solid #EBCB91;border-radius:8px;padding:10px 14px}}
h2{{font:620 22px/1.2 var(--display);margin:0 0 6px;letter-spacing:-.01em}}
section{{margin-top:44px}}
.hero{{display:grid;grid-template-columns:420px 1fr;gap:40px;align-items:center;margin-top:34px}}
.hero svg{{width:100%;height:auto;background:var(--card);border:1px solid var(--line);border-radius:50%}}
.ring{{fill:none;stroke:var(--line);stroke-width:1}} .axis{{stroke:var(--line);stroke-width:1}}
.rl{{font:11px var(--sans);fill:var(--muted)}}
.fix{{fill:var(--fix);fill-opacity:.85}} .float{{fill:var(--float);fill-opacity:.55}}
.key{{display:flex;gap:18px;margin:14px 0}} .key span::before{{content:"";display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px;background:var(--c)}}
.stats{{margin:10px 0 0;padding-left:18px}}
details{{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 10px}}
summary{{cursor:pointer;padding:13px 16px;display:flex;justify-content:space-between;gap:12px;list-style:none}}
summary::-webkit-details-marker{{display:none}}
.allok{{color:var(--fix);font-weight:600}} .somefail{{color:var(--bad);font-weight:600}}
.checks{{list-style:none;margin:0;padding:0 16px 12px;columns:2;column-gap:28px}}
.checks li{{padding:3px 0;break-inside:avoid;font-size:14px}}
.checks span{{display:inline-block;width:62px;font-size:12px;font-weight:600}}
.checks .ok span{{color:var(--fix)}} .checks .no span{{color:var(--bad)}}
.plot{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 10px 6px}}
.plot svg{{width:100%;height:auto}}
.grid{{stroke:#E8ECE6}} .tick{{font:12.5px var(--sans);fill:var(--muted)}}
.deadline{{stroke:var(--bad);stroke-dasharray:6 4}} .dl{{font:13px var(--sans);fill:var(--bad)}}
table{{width:100%;border-collapse:collapse;margin-top:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;font-variant-numeric:tabular-nums}}
th,td{{text-align:right;padding:9px 12px;border-bottom:1px solid var(--line);white-space:nowrap}}
th:first-child,td:first-child{{text-align:left;white-space:normal}}
th{{font-weight:600;font-size:13px;color:var(--muted);background:#FBFCFA}}
td.bad{{color:var(--bad);font-weight:600}}
.sw{{display:inline-block;width:12px;height:3px;border-radius:2px;margin-right:8px;vertical-align:3px}}
footer{{margin-top:44px;color:var(--muted);font-size:13px}}
@media (max-width:860px){{.hero{{grid-template-columns:1fr}}.checks{{columns:1}}h1{{font-size:32px}}}}
</style></head><body><div class="wrap">
<h1>RTKLIB on QNX 8.0</h1>
<p class="lead">{verdict}</p>
<p class="muted">{platform}</p>
{note}
<div class="hero">
  {target}
  <div>
    <h2>Centimeter positioning, computed on the target</h2>
    <p class="muted">Kinematic RTK solutions for a GSI reference station (rover 0759, base 3040), plotted as offsets from the mean of the fixed solutions. Rings at 1, 2, 5 and 10 cm.</p>
    <div class="key"><span style="--c:var(--fix)">fixed (integer ambiguities resolved)</span><span style="--c:var(--float)">float</span></div>
    <ul class="stats">{target_stats}</ul>
  </div>
</div>
<section><h2>Checks</h2><p class="muted">RTKLIB's own unit tests, then output compared with reference results from Linux x86_64.</p>{checks}</section>
<section><h2>Real-time behaviour</h2><p class="muted">rtkbench feeds the same data through <code>rtkpos()</code> at 10 Hz. A curve further left is faster; the closer it stays to vertical, the more predictable it is.</p>{timing}</section>
<footer>Generated by rtklib-qnx scripts/make_report.py</footer>
</div></body></html>
"""

if __name__ == "__main__":
    main()
