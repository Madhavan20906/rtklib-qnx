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
import datetime
import html
import math
import os
import re
import statistics
import sys

RUNS = [("idle_rt", "Idle, real-time priority 40", "var(--text)"),
        ("load_rt", "All cores loaded, priority 40", "var(--ok)"),
        ("load_same_prio", "All cores loaded, same priority as the load", "var(--warn)")]
PERIOD_US = 100_000
DASH = {"idle_rt": "dashed"}          # second cue next to colour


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
        return ('<p class="well empty">No positioning output found (out/kinematic.pos). Run <code>sh run_tests_qnx.sh</code> on the target '
                'and copy <code>out/</code> again.</p>')
    fixed = [p for p in pts if p[3] == 1] or pts
    lat0 = statistics.mean(p[0] for p in fixed)
    lon0 = statistics.mean(p[1] for p in fixed)
    R = 6378137.0
    def en(p):
        return ((p[1] - lon0) * math.pi / 180 * R * math.cos(math.radians(lat0)) * 100,
                (p[0] - lat0) * math.pi / 180 * R * 100)
    fx = [en(p) for p in pts if p[3] == 1]
    nfix, nfl = len(fx), sum(1 for p in pts if p[3] == 2)
    r95 = pct([math.hypot(e, n) for e, n in fx], 0.95) if len(fx) > 1 else 0
    outside = sum(1 for p in pts if p[3] in (1, 2) and math.hypot(*en(p)) > 10.0)

    def plot(size, rmax, rings, dot):
        c, half = size / 2, size / 2 - 16
        k = half / rmax
        o = [f'<svg class="well" viewBox="0 0 {size} {size}" role="img" aria-label="Horizontal scatter of RTK solutions in centimeters, {rmax:g} cm radius">',
             f'<line x1="{c - half}" y1="{c}" x2="{c + half}" y2="{c}" class="axis"/><line x1="{c}" y1="{c - half}" x2="{c}" y2="{c + half}" class="axis"/>']
        for i in range(-20, 21):                       # ruler ticks, 20 per axis half
            t, h = i * half / 20, 4 if i % 2 == 0 else 2
            o.append(f'<path d="M{c + t:.1f} {c - h}v{2 * h}M{c - h} {c + t:.1f}h{2 * h}" class="tk"/>')
        for r in rings:
            o.append(f'<circle cx="{c}" cy="{c}" r="{r * k:.1f}" class="ring"/>')
        for q, cls, name in ((2, "float", "float"), (1, "fix", "fixed")):
            for p in pts:
                e, n = en(p)
                if p[3] != q or math.hypot(e, n) > rmax:
                    continue
                x, y, tip = c + e * k, c - n * k, f"<title>{name}: {e:+.1f} cm east, {n:+.1f} cm north</title>"
                o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot}" class="fix">{tip}</circle>' if q == 1 else
                         f'<path d="M{x:.1f} {y - dot - 1:.1f}l{dot + 1} {dot + 1}l{-dot - 1} {dot + 1}l{-dot - 1} {-dot - 1}z" class="float">{tip}</path>')
        if r95:
            o.append(f'<circle cx="{c}" cy="{c}" r="{r95 * k:.1f}" class="r95"/>')
        d = math.sqrt(0.5)                             # ring labels sit on the south-east diagonal, clear of the axes
        for r in rings:
            o.append(f'<text x="{c + r * k * d:.1f}" y="{c + r * k * d + 5:.1f}" class="rl" text-anchor="middle">{r:g} cm</text>')
        o.append(f'<text x="{size - 10}" y="{c - 9}" class="rb" text-anchor="end">E</text><text x="{c + 9}" y="21" class="rb">N</text></svg>')
        return "".join(o)

    if len(fx) > 1:
        sd_e = statistics.pstdev([e for e, _ in fx]); sd_n = statistics.pstdev([n for _, n in fx])
        stats = (f"<li><b>{r95:.1f} cm</b><span>95 % of the fixed solutions lie within this distance of their mean</span></li>"
                 f"<li><b>{sd_e:.1f} / {sd_n:.1f} cm</b><span>spread east / north (standard deviation)</span></li>"
                 f"<li><b>{nfix}</b><span>fixed solutions</span></li>")
    else:
        stats = f"<li><b>{nfix}</b><span>fixed solutions</span></li>"
    stats += f"<li><b>{nfl}</b><span>float solutions" + (f", {outside} outside the 10 cm view" if outside else "") + "</span></li>"
    key = ('<div class="key"><span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="5" class="fix"/></svg>Fixed: integer ambiguities resolved</span>'
           '<span><svg viewBox="0 0 14 14"><path d="M7 1l6 6l-6 6l-6 -6z" class="float"/></svg>Float: ambiguities not yet resolved</span>'
           + ('<span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="6" class="r95"/></svg>95 % of fixed solutions</span>' if r95 else "") + '</div>')
    return (f'<div class="hero"><figure><figcaption>10 cm view <span>solutions within 10 cm of the mean</span></figcaption>{plot(470, 10.0, (2, 5, 10), 3.5)}</figure>'
            f'<div class="side"><figure><figcaption>2 cm view <span>center enlarged 5 times</span></figcaption>{plot(300, 2.0, (1, 2), 4)}</figure>{key}'
            f'<ul class="stats">{stats}</ul></div></div>')


# ---------------------------------------------------------------- timing CDF
def cdf_plot(runs, small=False):
    W, H, L, B, T, Rr = (480, 400, 66, 56, 14, 16) if small else (1100, 400, 66, 52, 14, 20)
    lo, hi = 2 if small else 1, 6     # 10 us (small: 100 us) .. 1 s
    X = lambda us: L + (math.log10(max(us, 10 ** lo)) - lo) / (hi - lo) * (W - L - Rr)
    Y = lambda f: T + (1 - f) * (H - T - B)
    o = [f'<svg class="{"small" if small else "full"}" viewBox="0 0 {W} {H}" role="img" aria-label="Distribution of epoch response time per run">']
    for v, lab in ((10, "10 µs"), (100, "100 µs"), (1000, "1 ms"), (10000, "10 ms"), (100000, "100 ms"), (1000000, "1 s")):
        if v < 10 ** lo:
            continue
        o.append(f'<line x1="{X(v):.1f}" y1="{T}" x2="{X(v):.1f}" y2="{H - B}" class="grid"/>'
                 f'<text x="{X(v):.1f}" y="{H - B + 18}" class="tick" text-anchor="middle">{lab}</text>')
    for f in (0, 0.25, 0.5, 0.75, 1.0):
        o.append(f'<line x1="{L}" y1="{Y(f):.1f}" x2="{W - Rr}" y2="{Y(f):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{Y(f) + 4:.1f}" class="tick" text-anchor="end">{int(f * 100)}%</text>')
    o.append(f'<rect x="{X(PERIOD_US):.1f}" y="{T}" width="{W - Rr - X(PERIOD_US):.1f}" height="{H - B - T}" class="late"/>')
    o.append(f'<line x1="{X(PERIOD_US):.1f}" y1="{T}" x2="{X(PERIOD_US):.1f}" y2="{H - B}" class="deadline"/>'
             f'<text x="{X(PERIOD_US) + 8:.1f}" y="{Y(0.04):.1f}" class="dl">{"deadline" if small else "100 ms epoch deadline"}</text>')
    labels = []
    for key, label, col, rows in runs:
        resp = sorted(s + j for s, j, _ in rows)
        if not resp:
            continue
        n = len(resp)
        step = max(1, n // 400)
        d = " ".join(f"{'M' if i == 0 else 'L'}{X(v):.1f},{Y((i + 1) / n):.1f}" for i, v in enumerate(resp) if i % step == 0 or i == n - 1)
        dash = ' stroke-dasharray="7 3"' if key in DASH else ""
        o.append(f'<path d="{d}" fill="none" style="stroke:{col}" stroke-width="2.5"{dash}><title>{esc(label)}</title></path>')
        labels.append((pct(resp, 0.5), resp, label))
    # direct labels: each takes the first spot beside its curve that covers no curve and no other label
    curves = [[(X(v), Y((i + 1) / len(resp))) for i, v in enumerate(resp)] for _, resp, _ in labels]
    used = []
    for _, resp, label in sorted(labels, key=lambda v: v[0]):
        a, _, b = label.partition(", ")
        unique = sum(1 for v in labels if v[2].partition(", ")[0] == a) == 1
        spots = [(b, f, side) for f in (0.5, 0.35, 0.65, 0.8, 0.2, 0.9, 0.1) for side in (False, True)]
        for b, f, right in spots + ([("", f, side) for _, f, side in spots] if unique else []):     # tight: first half only
            w = (8.6 if small else 7.6) * max(len(a), len(b))
            x, y = X(pct(resp, f)) + (14 if right else -22), Y(f)
            x0, x1, y0, y1 = (x if right else x - w), (x + w if right else x), y - 14, y + 24
            if x0 < L or x1 > W - Rr or any(x0 < u1 and x1 > u0 and y0 < v1 and y1 > v0 for u0, u1, v0, v1 in used) \
                    or any(x0 - 6 < px < x1 + 6 and y0 < py < y1 for c in curves for px, py in c):
                continue
            used.append((x0, x1, y0, y1))
            o.append(f'<text x="{x:.1f}" y="{y:.1f}" class="cl" text-anchor="{"start" if right else "end"}">{esc(a)}'
                     f'<tspan x="{x:.1f}" dy="18">{esc(b)}</tspan></text>')
            break
    log_note = '' if small else ', log scale'
    o.append(f'<text x="{(W + L) / 2}" y="{H - 6}" class="tick" text-anchor="middle">epoch response time (release jitter + solve){log_note}</text>'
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
    target = target_plot(read_pos(os.path.join(d, "kinematic.pos")) if os.path.exists(os.path.join(d, "kinematic.pos")) else [])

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
        wide = any(len(n) > 40 for _, n in items)
        lis = ""
        for s, n in items:
            m = re.match(r"(\S+?(?: \w+)?)(?:: | )(.+)", n)          # "rnx2rtkp static: detail", "t_lambda (see log)"
            name, detail = m.groups() if m else (n, "")
            lis += f'<li class="{"ok" if s == "PASS" else "no"}"><span>{s}</span><code>{esc(name)}</code>{f"<i>{esc(detail)}</i>" if detail else ""}</li>'
        chk.append(f'<div class="group"><div class="gh"><h3>{esc(sec)}</h3><span class="{"allok" if not nf else "somefail"}">{np_}/{len(items)} passed</span></div>'
                   f'<ul class="checks well{" wide" if wide else ""}">{lis}</ul></div>')

    # timing table
    trs, heads = [], []
    for key, label, col, rows in runs:
        solve = [s for s, _, _ in rows]; jit = [j for _, j, _ in rows]
        miss = sum(1 for s, j, _ in rows if s + j > PERIOD_US)
        look = f"--c:{col};--ls:{DASH.get(key, 'solid')}"
        heads.append(f'<div class="run{" bad" if miss else ""}" style="{look}"><h3>{esc(label)}</h3>'
                     f'<p><b>{fmt_us(pct([s + j for s, j, _ in rows], .99))}</b><span>99 % of epochs answered within this time<br>'
                     f'<em>{miss} of {len(rows)}</em> epochs missed the 100 ms deadline</span></p></div>')
        trs.append(f'<tr><td><span class="sw" style="{look}"></span>{esc(label)}</td>'
                   f'<td data-l="Solve p50">{fmt_us(pct(solve, .5))}</td><td data-l="Solve p99">{fmt_us(pct(solve, .99))}</td><td data-l="Solve max">{fmt_us(max(solve))}</td>'
                   f'<td data-l="Jitter p99">{fmt_us(pct(jit, .99))}</td><td data-l="Jitter max">{fmt_us(max(jit))}</td>'
                   f'<td data-l="Misses" class="{"bad" if miss else ""}">{miss} / {len(rows)}</td></tr>')
    missing = [label for key, label, _ in RUNS if key not in [x[0] for x in runs]]
    gaps = "" if not runs or not missing else \
        f'<p class="well empty">Not measured in this run: {esc("; ".join(missing))}. Run <code>sh bench_qnx.sh</code> on the target and copy <code>out/</code> again.</p>'
    timing = (f'<div class="runs">{"".join(heads)}</div>{gaps}<div class="plot well">{cdf_plot(runs)}{cdf_plot(runs, small=True)}</div>'
              f'<div class="tbl well"><table><thead>'
              f'<tr><td></td><th colspan="3" scope="colgroup">Solve time</th><th colspan="2" scope="colgroup">Release jitter</th><td></td></tr>'
              f'<tr><th>Run (10 Hz epochs)</th><th>p50</th><th>p99</th><th>max</th><th>p99</th><th>max</th><th>Deadline misses</th></tr></thead><tbody>{"".join(trs)}</tbody></table></div>') if runs else \
        '<p class="well empty">No benchmark results yet: run <code>sh bench_qnx.sh</code> on the target.</p>'

    n = passed + failed
    result = f'<div class="result"><span class="pf{" no" if failed else "" if n else " none"}">{"FAIL" if failed else "PASS" if n else "No checks"}</span><b>{passed}<small> / {n}</small></b></div>'
    verdict = ("No checks recorded" if not n else f"All {passed} checks passed" if not failed else f"{passed} of {passed + failed} checks passed") + \
              (" on QNX 8.0." if is_qnx else f" on {esc(plat_short)} (host reference run).")
    page = TEMPLATE.format(title="RTKLIB on QNX 8.0" if is_qnx else "RTKLIB port, host reference run", verdict=verdict, result=result, platform=esc(platform or "not recorded"), target=target, where="target" if is_qnx else "host",
                           date=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), outdir=esc(os.path.basename(os.path.abspath(d)) + "/"),
                           checks="".join(chk) or '<p class="well empty">No checks recorded in results.txt. Run <code>sh run_tests_qnx.sh</code> on the target.</p>', timing=timing,
                           note="" if is_qnx else '<p class="warn"><span>This report was generated from a host run, not from a QNX target. Copy <code>out/</code> from the QNX VM to produce the real one.</span></p>')
    outp = a.output or os.path.join(d, "report.html")
    with open(outp, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("wrote", outp)


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RTKLIB on QNX 8.0: results</title>
<style>
/* Two surface levels: the enclosure (labels) and the well (measured data). */
:root{{
  color-scheme:light;
  --enclosure:light-dark(#E3E7E7,#272D30); --raised:light-dark(#F1F4F4,#333A3E); --well:light-dark(#FCFDFD,#14181A);
  --edge:light-dark(#B4BDBF,#454E52); --grid:light-dark(#E2E7E7,#2A3235); --ring:light-dark(#9FAAAD,#59646A);
  --text:light-dark(#171C1E,#EEF2F2); --muted:light-dark(#4D585C,#ABB5B8); --accent:light-dark(#0C5F63,#63C2C4);
  --ok:light-dark(#0B6CB0,#3FA3E6); --okink:light-dark(#095C97,#62B8F2);
  --warn:light-dark(#946A00,#DDA520);
  --fault:light-dark(#B5123F,#F0506E); --faultink:light-dark(#A50F38,#FF8196); --onfault:light-dark(#FFFFFF,#17060A);
  --din:Bahnschrift,"DIN Alternate","Roboto Condensed","Segoe UI",system-ui,sans-serif;
  --sans:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
  --mono:"Cascadia Mono","SF Mono",Consolas,Menlo,monospace;
}}
:root:has(#th-dark:checked){{color-scheme:dark}}
:root:has(#th-auto:checked){{color-scheme:light dark}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--enclosure);color:var(--text);font:15px/1.5 var(--sans);font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}}
h1,h2,h3,p,ul,dl,dd,figure{{margin:0;padding:0}}
ul{{list-style:none}}
h1,h2{{font-family:var(--din);font-weight:600}}
h1{{font-size:49px;line-height:1.05;letter-spacing:-.01em}}
h2{{font-size:25px;line-height:1.2}}
h3{{font:600 15px/1.5 var(--sans)}}
code{{font:13px/1.5 var(--mono);overflow-wrap:anywhere}}
:focus-visible{{outline:2px solid var(--accent);outline-offset:2px}}
.sr{{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 32px 40px}}
.muted{{color:var(--muted)}}
.well{{background:var(--well);border:1px solid var(--edge);border-radius:4px}}

.bar{{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap;padding:14px 0;color:var(--muted)}}
.bar strong{{font:600 17px/1.2 var(--din);color:var(--text)}}
.seg{{display:flex;margin-left:auto;border:1px solid var(--edge);border-radius:4px}}
.seg label{{padding:5px 12px;cursor:pointer}}
.seg label+label{{border-left:1px solid var(--edge)}}
.seg label:has(:checked){{background:var(--raised);color:var(--text);font-weight:600}}
.seg label:has(:focus-visible){{outline:2px solid var(--accent);outline-offset:2px}}

/* certificate head: what was tested, on what, with which result */
.top{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px 48px;align-items:end;padding:20px 0 24px}}
.lead{{font-size:17px;margin-top:10px}}
.result{{display:flex;align-items:center;gap:20px}}
.result b{{font:600 88px/.8 var(--din);letter-spacing:-.02em;white-space:nowrap}}
.result small{{font:600 31px/1 var(--din);color:var(--muted);letter-spacing:0}}
.pf{{font:600 25px/1 var(--din);padding:9px 14px 7px;border-radius:4px;border:2px solid var(--ok);color:var(--okink)}}
.pf.no{{background:var(--fault);border-color:var(--fault);color:var(--onfault)}}
.pf.none{{border-color:var(--edge);color:var(--muted)}}
.ident{{display:grid;grid-template-columns:repeat(2,auto) minmax(0,1fr);border-top:1px solid var(--edge);border-bottom:1px solid var(--edge)}}
.ident div{{padding:12px 24px 12px 0}}
.ident div+div{{padding-left:24px;border-left:1px solid var(--edge)}}
.ident dt{{color:var(--muted);font-size:13.5px}}
.ident dd{{font-weight:600;overflow-wrap:anywhere}}
.warn{{margin-top:16px;padding:12px 16px;border-radius:4px;color:#17130A;font-weight:600;background:repeating-linear-gradient(135deg,#E5B33C 0 10px,#DDA520 10px 20px)}}
.warn span{{display:block;padding:8px 12px;background:#F6E3AE;border-radius:2px;font-weight:400}}

section{{padding-top:40px}}
.sh{{display:flex;flex-wrap:wrap;gap:2px 24px;align-items:baseline;margin-bottom:6px}}
.src{{margin-left:auto;color:var(--muted);font-size:13.5px}}
.intro{{color:var(--muted);max-width:78ch;margin-bottom:16px}}
.empty{{padding:24px}}
.empty+*{{margin-top:12px}}

/* precision */
.hero{{display:grid;grid-template-columns:minmax(0,550px) minmax(0,1fr);gap:32px}}
.hero figure svg{{display:block;width:100%;height:auto}}
.hero figcaption{{margin-bottom:8px;font-weight:600}}
.hero figcaption span{{font-weight:400;color:var(--muted)}}
.side{{display:grid;grid-template-columns:minmax(0,272px) minmax(0,1fr);gap:20px 24px;align-content:space-between}}
.key{{display:grid;gap:8px;align-content:start;padding-top:30px}}
.key span{{display:flex;gap:10px;align-items:center}}
.key svg{{width:14px;height:14px;flex:none;overflow:visible}}
.stats{{grid-column:1/-1;display:grid;grid-template-columns:auto minmax(0,1fr);border-top:1px solid var(--edge)}}
.stats li{{display:grid;grid-template-columns:subgrid;grid-column:1/-1;gap:20px;align-items:center;padding:8px 0;border-bottom:1px solid var(--edge)}}
.stats b{{font:600 31px/1.1 var(--din);white-space:nowrap}}
.stats li:first-child b{{font-size:49px;color:var(--okink)}}
.ring{{fill:none;stroke:var(--ring);stroke-width:1}}.axis{{stroke:var(--grid);stroke-width:1}}.tk{{stroke:var(--ring);stroke-width:1}}
.r95{{fill:none;stroke:var(--text);stroke-width:1.5;stroke-dasharray:5 4}}
.rl{{font:13px var(--sans);fill:var(--muted)}}.rb{{font:600 13px var(--sans);fill:var(--text)}}
.rl,.rb,.tick,.dl,.cl{{paint-order:stroke;stroke:var(--well);stroke-width:6px;stroke-linejoin:round}}
.fix{{fill:var(--ok);stroke:var(--well);stroke-width:1}}
.float{{fill:none;stroke:var(--warn);stroke-width:2}}

/* check matrix: every test by name */
.group{{margin-top:16px}}
.gh{{display:flex;justify-content:space-between;gap:12px;padding-bottom:6px}}
.allok{{color:var(--okink);font-weight:600}}.somefail{{color:var(--faultink);font-weight:600}}
.checks{{display:grid;grid-template-columns:repeat(auto-fill,minmax(258px,1fr));gap:1px;overflow:hidden}}
.checks.wide{{grid-template-columns:minmax(0,1fr)}}
.checks li{{display:grid;grid-template-columns:36px minmax(0,1fr);gap:10px;padding:6px 12px;background:var(--well);align-items:baseline;box-shadow:0 0 0 1px var(--grid)}}
.checks.wide li{{grid-template-columns:40px 240px minmax(0,1fr)}}

.checks:not(.wide) i{{grid-column:2;font-size:13.5px}}.checks li>span{{font:600 14px/1.5 var(--din)}}
.checks .ok>span{{color:var(--okink)}}
.checks .no{{background:color-mix(in oklab,var(--fault) 13%,var(--well))}}
.checks .no+.no{{border-top:1px solid var(--edge)}}
.checks .no>span{{background:var(--fault);color:var(--onfault);margin:0 -6px;padding:0 6px;border-radius:2px;width:max-content}}
.checks i{{font-style:normal;color:var(--muted)}}.checks .no i{{color:inherit}}

/* timing */
.runs{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:24px;margin-bottom:16px}}
.run{{border-top:4px var(--ls,solid) var(--c);padding-top:10px}}
.run p{{display:flex;gap:14px;align-items:center;margin-top:4px;color:var(--muted);line-height:1.35}}
.run p b{{font:600 39px/1 var(--din);color:var(--text);white-space:nowrap}}
.run em{{font-style:normal;font-weight:600;color:var(--text)}}
.run.bad em{{color:var(--faultink)}}
.run p{{font-size:14px}}
.plot{{padding:12px 8px 8px}}
.plot svg{{display:block;width:100%;height:auto}}.plot .small{{display:none}}
.grid{{stroke:var(--grid)}}.tick{{font:13px var(--sans);fill:var(--muted)}}
.late{{fill:var(--fault);opacity:.07}}
.deadline{{stroke:var(--fault);stroke-width:1.5;stroke-dasharray:7 4}}.dl{{font:600 13px var(--sans);fill:var(--faultink)}}
.cl{{font:600 14px var(--sans);fill:var(--text)}}
.tbl{{margin-top:12px}}
table{{width:100%;border-collapse:collapse}}
th,td{{text-align:right;padding:9px 14px;white-space:nowrap}}
tbody tr{{border-top:1px solid var(--grid)}}
th:first-child,td:first-child{{text-align:left}}
thead th{{font-weight:400;color:var(--muted);font-size:13.5px;padding-bottom:6px}}
thead tr:first-child th{{padding-bottom:0;color:var(--text);font-weight:600}}
td.bad{{color:var(--faultink);font-weight:600}}
.sw{{display:inline-block;width:22px;border-top:3px var(--ls,solid) var(--c);margin-right:10px;vertical-align:4px}}
footer{{margin-top:40px;color:var(--muted);font-size:13.5px}}

@media (min-width:1680px){{body{{zoom:1.2}}}}
@media (max-width:1020px){{
  th,td{{padding:8px 7px}}
  .hero{{grid-template-columns:minmax(0,1fr)}}.hero>figure{{max-width:560px}}
}}
@media screen and (max-width:800px){{
  .plot svg{{display:none}}.plot .small{{display:block;max-width:560px;margin:auto}}.plot .small :is(.tick,.dl,.cl){{font-size:15px}}
  table,tbody,tr,td{{display:block}}thead{{display:none}}tbody tr{{padding:12px 14px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}}
  td{{padding:0;text-align:left}}td:first-child{{grid-column:1/-1;font-weight:600}}td[data-l]::before{{content:attr(data-l);display:block;color:var(--muted);font-size:13.5px;font-weight:400}}
}}
@media (max-width:640px){{
  .wrap{{padding:0 14px 28px}}
  .top{{grid-template-columns:minmax(0,1fr);padding-top:8px}}h1{{font-size:39px}}.result{{margin-top:12px}}.result b{{font-size:72px}}
  .ident{{grid-template-columns:repeat(2,minmax(0,1fr))}}.ident div:nth-child(3){{grid-column:1/-1;padding-left:0;border-left:0;border-top:1px solid var(--edge)}}
  .side{{grid-template-columns:minmax(0,1fr)}}.key{{padding-top:0;grid-row:1}}
  .src{{margin-left:0}}.stats li{{gap:14px}}
  .checks.wide li{{grid-template-columns:40px minmax(0,1fr)}}.checks.wide i{{grid-column:2}}
}}
@page{{margin:14mm}}
@media print{{
  :root,:root:has(#th-dark:checked),:root:has(#th-auto:checked){{color-scheme:light;--enclosure:#fff}}
  body{{font-size:12px}}.wrap{{max-width:none;padding:0}}.seg{{display:none}}
  *{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
  .hero{{grid-template-columns:44% minmax(0,1fr);gap:20px}}.side{{grid-template-columns:minmax(0,1fr) auto;gap:12px 16px}}.key{{padding-top:24px}}
  .checks{{grid-template-columns:repeat(3,minmax(0,1fr))}}section{{padding-top:24px}}
  h1{{font-size:39px}}.hero figcaption span{{display:none}}.runs{{grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}}.run p{{display:block}}.run p b{{font-size:31px;display:block}}#timing{{break-before:page}}.checks code{{font-size:10.5px}}
 th,td{{padding:6px 8px}}
  .hero,.group,.run,.plot,.tbl,table{{break-inside:avoid}}.sh,.intro,.gh{{break-after:avoid}}
}}
</style></head><body><main class="wrap">
<div class="bar"><strong>rtklib-qnx</strong><span>Port test report</span>
  <div class="seg" role="radiogroup" aria-label="Theme">
    <label><input class="sr" type="radio" name="th" id="th-light" checked>Light</label>
    <label><input class="sr" type="radio" name="th" id="th-dark">Dark</label>
    <label><input class="sr" type="radio" name="th" id="th-auto">Auto</label>
  </div>
</div>
{note}
<div class="top">
  <div><h1>{title}</h1><p class="lead">{verdict}</p></div>
  {result}
</div>
<dl class="ident"><div><dt>Report generated</dt><dd>{date}</dd></div><div><dt>Result files</dt><dd>{outdir}</dd></div><div><dt>Platform</dt><dd>{platform}</dd></div></dl>
<section id="precision">
  <div class="sh"><h2>Centimeter positioning, computed on the {where}</h2><span class="src">Source: kinematic.pos</span></div>
  <p class="intro">Kinematic RTK solutions for a GSI reference station (rover 0759, base 3040), plotted as offsets from the mean of the fixed solutions.</p>
  {target}
</section>
<section id="checks">
  <div class="sh"><h2>Checks</h2><span class="src">Source: results.txt</span></div>
  <p class="intro">RTKLIB's own unit tests, then output compared with reference results from Linux x86_64.</p>
  {checks}
</section>
<section id="timing">
  <div class="sh"><h2>Real-time behaviour</h2><span class="src">Source: bench_*.csv</span></div>
  <p class="intro">rtkbench feeds the same data through <code>rtkpos()</code> at 10 Hz. A curve further left is faster; the closer it stays to vertical, the more predictable it is.</p>
  {timing}
</section>
<footer>Generated by rtklib-qnx scripts/make_report.py</footer>
</main></body></html>
"""

if __name__ == "__main__":
    main()
