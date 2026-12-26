#!/usr/bin/env python3
"""Render a figure series with ONE locked style (assets/style.json).

Input: series spec JSON (see examples/series_spec.json). Every figure gets
SVG (own generator, exact text, style tokens embedded for audit) + PNG
(matplotlib 300dpi if available, else zero-dependency raster fallback).
Also writes mapping.csv / mapping.md (material -> figure -> files),
style_config.json (copy of locked style) and render_report.json.

Usage:
  render_series.py --spec series_spec.json --out /app/output
  render_series.py --self-test
"""
import argparse, csv, json, math, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (load_style, palette_color, marker, esc, fmt_num,
                     nice_ticks, slugify, panel_label, Canvas, hex_rgb)

CHARTS = ("line", "bar", "grouped_bar", "scatter")

def _finite_num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))

def validate_spec(spec):
    errs = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    figs = spec.get("figures")
    if not isinstance(figs, list) or not figs:
        return ["spec.figures must be a non-empty list"]
    seen_names = {}
    for fi, fig in enumerate(figs):
        if not fig.get("title"): errs.append(f"figures[{fi}] missing title")
        panels = fig.get("panels")
        if not isinstance(panels, list) or not panels:
            errs.append(f"figures[{fi}] missing panels"); continue
        for pi, p in enumerate(panels):
            where = f"figures[{fi}].panels[{pi}]"
            if p.get("chart") not in CHARTS:
                errs.append(f"{where} chart must be one of {CHARTS}")
            if not p.get("xlabel"): errs.append(f"{where} missing xlabel")
            if not p.get("ylabel"): errs.append(f"{where} missing ylabel")
            series = p.get("series")
            if not isinstance(series, list) or not series:
                errs.append(f"{where} missing series"); continue
            for si, s in enumerate(series):
                if not s.get("name"): errs.append(f"{where}.series[{si}] missing name")
                y = s.get("y")
                if not isinstance(y, list) or not y or not all(
                        _finite_num(v) for v in y):
                    errs.append(f"{where}.series[{si}] y must be non-empty "
                                "finite numbers (no NaN/inf)")
                if s.get("x") is not None:
                    if not isinstance(s["x"], list) or len(s["x"]) != len(y or []):
                        errs.append(f"{where}.series[{si}] x/y length mismatch")
                    elif not all(_finite_num(v) for v in s["x"]):
                        errs.append(f"{where}.series[{si}] x must be finite numbers")
                if s.get("yerr") is not None:
                    if not isinstance(s["yerr"], list) or len(s["yerr"]) != len(y or []):
                        errs.append(f"{where}.series[{si}] yerr/y length mismatch")
                    elif not all(_finite_num(v) and v >= 0 for v in s["yerr"]):
                        errs.append(f"{where}.series[{si}] yerr must be finite, >= 0")
            if p.get("chart") in ("bar", "grouped_bar"):
                cats = p.get("categories")
                if not cats: errs.append(f"{where} bar chart needs categories")
                elif any(len(s.get("y") or []) != len(cats) for s in series):
                    errs.append(f"{where} categories/series length mismatch")
    return errs

def series_color_index(spec):
    """Same series name => same color+marker across the whole series."""
    order = {}
    for fig in spec["figures"]:
        for p in fig["panels"]:
            for s in p["series"]:
                if s["name"] not in order:
                    order[s["name"]] = len(order)
    return order

def panel_range(p):
    ys, xs = [], []
    for s in p["series"]:
        for i, v in enumerate(s["y"]):
            e = (s.get("yerr") or [0] * len(s["y"]))[i]
            ys += [v - e, v + e]
        xs += list(s.get("x") or range(len(s["y"])))
    if p["chart"] in ("bar", "grouped_bar"):
        lo, hi = min(0, min(ys)), max(0, max(ys))
        pad = (hi - lo) * 0.08 or 1
        return (0, len(p["categories"])), (lo - (pad if lo < 0 else 0), hi + pad)
    xlo, xhi, ylo, yhi = min(xs), max(xs), min(ys), max(ys)
    xp, yp = (xhi - xlo) * 0.05 or 1, (yhi - ylo) * 0.08 or 1
    return (xlo - xp, xhi + xp), (ylo - yp, yhi + yp)

def rotate_cats(cats):
    """Rotate category labels when they would crowd/overlap horizontally.
    CJK glyphs count double width."""
    if not cats: return False
    width = max(sum(2 if ord(c) > 127 else 1 for c in str(cat)) for cat in cats)
    return len(cats) > 8 or width > 16 or (len(cats) > 5 and width > 12)

# ---------------- SVG ----------------
def render_svg(fig, spec, style, color_idx, panel_start):
    typo, pal, geo = style["typography"], style["palette"], style["geometry"]
    W = 1000
    panels = fig["panels"]
    cols = fig.get("cols") or (1 if len(panels) == 1 else 2)
    rows = math.ceil(len(panels) / cols)
    # extra bottom room so rotated category labels + xlabel never collide
    ph = 475 if any(rotate_cats(p.get("categories")) for p in panels) else 380
    pw = W / cols
    H = int(70 + rows * ph + 30)
    S = lambda pt: pt * 2.0  # pt -> svg units
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{geo["figure_width_mm"]}mm" '
           f'height="{geo["figure_height_mm"]}mm" viewBox="0 0 {W} {H}" '
           f'data-style="{esc(style["style_name"])}" font-family="{esc(typo["font_family"])}">',
           f'<rect width="{W}" height="{H}" fill="{pal["background"]}"/>',
           f'<text x="{W/2}" y="42" text-anchor="middle" font-size="{S(typo["title_pt"])}" '
           f'fill="{pal["ink"]}">{esc(fig["title"])}</text>']
    labels = []
    for pi, p in enumerate(panels):
        cx, cy = (pi % cols) * pw, 70 + (pi // cols) * ph
        x0, y0, x1, y1 = cx + 95, cy + 35, cx + pw - 35, cy + ph - 75
        (xa, xb), (ya, yb) = panel_range(p)
        X = lambda v: x0 + (v - xa) / (xb - xa) * (x1 - x0)
        Y = lambda v: y1 - (v - ya) / (yb - ya) * (y1 - y0)
        label = panel_label(panel_start + pi)
        labels.append(label)
        out.append(f'<text x="{x0+6}" y="{y0+24}" font-size="{S(typo["panel_label_pt"])}" '
                   f'font-weight="bold" fill="{pal["ink"]}">{label}</text>')
        if p.get("title"):
            out.append(f'<text x="{(x0+x1)/2}" y="{y0-8}" text-anchor="middle" '
                       f'font-size="{S(typo["axis_label_pt"])}" fill="{pal["ink"]}">{esc(p["title"])}</text>')
        for t in nice_ticks(ya, yb):
            if ya <= t <= yb:
                out.append(f'<line x1="{x0}" y1="{Y(t):.1f}" x2="{x1}" y2="{Y(t):.1f}" '
                           f'stroke="{pal["grid"]}" stroke-width="{geo["grid_linewidth_pt"]}" stroke-dasharray="4,3"/>')
                out.append(f'<text x="{x0-8}" y="{Y(t)+5:.1f}" text-anchor="end" '
                           f'font-size="{S(typo["tick_label_pt"])}" fill="{pal["ink"]}">{fmt_num(t)}</text>')
        if p["chart"] in ("bar", "grouped_bar"):
            cats, ns = p["categories"], len(p["series"])
            slot = (x1 - x0) / len(cats); bw = slot * 0.72 / ns
            rot = rotate_cats(cats)
            for ci, cat in enumerate(cats):
                tx = x0 + slot * (ci + 0.5)
                if rot:
                    out.append(f'<text x="{tx:.1f}" y="{y1+20}" text-anchor="end" '
                               f'transform="rotate(-30 {tx:.1f} {y1+20})" '
                               f'font-size="{S(typo["tick_label_pt"])}" fill="{pal["ink"]}">{esc(cat)}</text>')
                else:
                    out.append(f'<text x="{tx:.1f}" y="{y1+24}" text-anchor="middle" '
                               f'font-size="{S(typo["tick_label_pt"])}" fill="{pal["ink"]}">{esc(cat)}</text>')
            for si, s in enumerate(p["series"]):
                col = palette_color(style, color_idx[s["name"]])
                for ci, v in enumerate(s["y"]):
                    bx = x0 + slot * ci + slot * 0.14 + si * bw
                    out.append(f'<rect x="{bx:.1f}" y="{Y(max(v,0)):.1f}" width="{bw:.1f}" '
                               f'height="{abs(Y(v)-Y(0)):.1f}" fill="{col}" stroke="{pal["panel_border"]}" '
                               f'stroke-width="{geo["bar_edge_linewidth_pt"]}"/>')
                    if s.get("yerr"):
                        e = s["yerr"][ci]
                        out.append(f'<line x1="{bx+bw/2:.1f}" y1="{Y(v-e):.1f}" x2="{bx+bw/2:.1f}" y2="{Y(v+e):.1f}" stroke="{pal["ink"]}" stroke-width="1.2"/>')
        else:
            for t in nice_ticks(xa, xb):
                if xa <= t <= xb:
                    out.append(f'<text x="{X(t):.1f}" y="{y1+24}" text-anchor="middle" '
                               f'font-size="{S(typo["tick_label_pt"])}" fill="{pal["ink"]}">{fmt_num(t)}</text>')
            for s in p["series"]:
                col = palette_color(style, color_idx[s["name"]])
                xs = s.get("x") or list(range(len(s["y"])))
                pts = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(xs, s["y"]))
                if p["chart"] == "line":
                    out.append(f'<polyline points="{pts}" fill="none" stroke="{col}" '
                               f'stroke-width="{geo["data_linewidth_pt"]*1.6}"/>')
                for i, (x, y) in enumerate(zip(xs, s["y"])):
                    out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="{geo["marker_size_pt"]}" fill="{col}"/>')
                    if s.get("yerr"):
                        e = s["yerr"][i]
                        out.append(f'<line x1="{X(x):.1f}" y1="{Y(y-e):.1f}" x2="{X(x):.1f}" y2="{Y(y+e):.1f}" stroke="{col}" stroke-width="1.2"/>')
        out.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="none" '
                   f'stroke="{pal["panel_border"]}" stroke-width="{geo["axis_linewidth_pt"]*1.6}"/>')
        xlabel_dy = 118 if rotate_cats(p.get("categories")) else 52
        out.append(f'<text x="{(x0+x1)/2}" y="{y1+xlabel_dy}" text-anchor="middle" '
                   f'font-size="{S(typo["axis_label_pt"])}" fill="{pal["ink"]}">{esc(p["xlabel"])}</text>')
        out.append(f'<text x="{cx+28}" y="{(y0+y1)/2}" text-anchor="middle" '
                   f'transform="rotate(-90 {cx+28} {(y0+y1)/2})" '
                   f'font-size="{S(typo["axis_label_pt"])}" fill="{pal["ink"]}">{esc(p["ylabel"])}</text>')
        # legend (frameless, locked font)
        lx, ly = x1 - 8, y0 + 14
        names = [s["name"] for s in p["series"]]
        lw = max(len(n) for n in names) * S(typo["legend_pt"]) * 0.58 + 46
        for li, s in enumerate(p["series"]):
            col = palette_color(style, color_idx[s["name"]])
            yy = ly + li * 26
            out.append(f'<rect x="{lx-lw:.1f}" y="{yy-11}" width="26" height="12" fill="{col}"/>')
            out.append(f'<text x="{lx-lw+34:.1f}" y="{yy}" font-size="{S(typo["legend_pt"])}" '
                       f'fill="{pal["ink"]}">{esc(s["name"])}</text>')
    out.append("</svg>")
    return "\n".join(out), labels

# ---------------- PNG: matplotlib preferred ----------------
_CJK_FONTS = ("Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK",
              "Microsoft YaHei", "PingFang SC", "Source Han Sans SC",
              "Noto Sans SC", "WenQuanYi Micro Hei", "WenQuanYi Zen Hei",
              "SimHei", "Arial Unicode MS")

def mpl_font_family(fig):
    """DejaVu Sans has no CJK glyphs: Chinese titles/labels rendered as
    tofu boxes. When the figure text needs CJK and a CJK font is
    installed, put it first (works on old matplotlib too, which ignores
    fallback lists); otherwise keep the locked DejaVu Sans first."""
    texts = [fig.get("title", "")]
    for p in fig.get("panels", []):
        texts += [p.get("title", ""), p.get("xlabel", ""), p.get("ylabel", "")]
        texts += [s.get("name", "") for s in p.get("series", [])]
        texts += list(p.get("categories") or [])
    needs_cjk = any(ord(c) > 0x2E7F for t in texts for c in str(t))
    try:
        from matplotlib import font_manager
        available = {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        available = set()
    cjk = next((f for f in _CJK_FONTS if f in available), None)
    if needs_cjk and cjk:
        return [cjk, "DejaVu Sans"]
    return ["DejaVu Sans"] + ([cjk] if cjk else [])

def render_png_mpl(fig, spec, style, color_idx, panel_start, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    typo, geo = style["typography"], style["geometry"]
    family = mpl_font_family(fig)
    plt.rcParams.update({
        "font.family": family, "font.sans-serif": family,
        "axes.unicode_minus": False,  # U+2212 missing from some CJK fonts
        "font.size": typo["tick_label_pt"],
        "axes.titlesize": typo["axis_label_pt"], "axes.labelsize": typo["axis_label_pt"],
        "xtick.labelsize": typo["tick_label_pt"], "ytick.labelsize": typo["tick_label_pt"],
        "legend.fontsize": typo["legend_pt"], "axes.linewidth": geo["axis_linewidth_pt"],
        "lines.linewidth": geo["data_linewidth_pt"], "lines.markersize": geo["marker_size_pt"],
        "legend.frameon": geo["legend_frame"]})
    panels = fig["panels"]
    cols = fig.get("cols") or (1 if len(panels) == 1 else 2)
    rows = math.ceil(len(panels) / cols)
    f, axes = plt.subplots(rows, cols, squeeze=False,
        figsize=(geo["figure_width_mm"]/25.4, geo["figure_height_mm"]/25.4 * rows / max(rows,1) * (1 if rows == 1 else 1.15)))
    f.suptitle(fig["title"], fontsize=typo["title_pt"])
    for pi, p in enumerate(panels):
        ax = axes[pi // cols][pi % cols]
        if p["chart"] in ("bar", "grouped_bar"):
            cats, ns = p["categories"], len(p["series"])
            w = 0.72 / ns
            for si, s in enumerate(p["series"]):
                pos = [i - 0.36 + w * (si + 0.5) for i in range(len(cats))]
                ax.bar(pos, s["y"], width=w, label=s["name"],
                       color=palette_color(style, color_idx[s["name"]]),
                       edgecolor=style["palette"]["panel_border"],
                       linewidth=geo["bar_edge_linewidth_pt"],
                       yerr=s.get("yerr"), capsize=3)
            ax.set_xticks(range(len(cats)))
            if rotate_cats(cats):
                ax.set_xticklabels(cats, rotation=30, ha="right")
            else:
                ax.set_xticklabels(cats)
            ax.axhline(0, color=style["palette"]["panel_border"], linewidth=geo["axis_linewidth_pt"])
        else:
            for s in p["series"]:
                xs = s.get("x") or list(range(len(s["y"])))
                col = palette_color(style, color_idx[s["name"]])
                mk = marker(style, color_idx[s["name"]])
                if p["chart"] == "line":
                    ax.plot(xs, s["y"], label=s["name"], color=col, marker=mk)
                else:
                    ax.scatter(xs, s["y"], label=s["name"], color=col, marker=mk)
                if s.get("yerr"):
                    ax.errorbar(xs, s["y"], yerr=s["yerr"], fmt="none", ecolor=col, capsize=3)
        ax.set_xlabel(p["xlabel"]); ax.set_ylabel(p["ylabel"])
        if p.get("title"): ax.set_title(p["title"])
        ax.grid(axis="y", color=style["palette"]["grid"],
                linewidth=geo["grid_linewidth_pt"], linestyle="--")
        ax.set_axisbelow(True)
        # above the axes, so a best-location legend can never cover it
        ax.text(0.0, 1.01, panel_label(panel_start + pi), transform=ax.transAxes,
                fontsize=typo["panel_label_pt"], fontweight="bold", va="bottom")
        ax.legend(loc="best")
    for pi in range(len(panels), rows * cols):
        axes[pi // cols][pi % cols].axis("off")
    f.tight_layout(rect=[0, 0, 1, 0.96])
    f.savefig(path, dpi=geo["dpi"], facecolor=style["palette"]["background"])
    plt.close(f)
    return "matplotlib"

# ---------------- PNG: raster fallback ----------------
def render_png_raster(fig, spec, style, color_idx, panel_start, path):
    pal = style["palette"]
    W, H = 1700, 1150
    cv = Canvas(W, H, hex_rgb(pal["background"]))
    ink = hex_rgb(pal["ink"])
    cv.text(W/2, 28, fig["title"], ink, scale=4, anchor="middle")
    panels = fig["panels"]
    cols = fig.get("cols") or (1 if len(panels) == 1 else 2)
    rows = math.ceil(len(panels) / cols)
    pw, ph = W / cols, (H - 110) / rows
    for pi, p in enumerate(panels):
        cx, cy = (pi % cols) * pw, 100 + (pi // cols) * ph
        x0, y0, x1, y1 = cx + 150, cy + 45, cx + pw - 45, cy + ph - 110
        (xa, xb), (ya, yb) = panel_range(p)
        X = lambda v: x0 + (v - xa) / (xb - xa) * (x1 - x0)
        Y = lambda v: y1 - (v - ya) / (yb - ya) * (y1 - y0)
        cv.text(x0 + 10, y0 + 10, panel_label(panel_start + pi), ink, scale=4)
        for t in nice_ticks(ya, yb):
            if ya <= t <= yb:
                for gx in range(int(x0), int(x1), 10):
                    cv.line(gx, Y(t), min(gx + 5, x1), Y(t), hex_rgb(pal["grid"]), 1)
                cv.text(x0 - 12, Y(t) - 10, fmt_num(t), ink, scale=3, anchor="end")
        if p["chart"] in ("bar", "grouped_bar"):
            cats, ns = p["categories"], len(p["series"])
            slot = (x1 - x0) / len(cats); bw = slot * 0.72 / ns
            for ci, cat in enumerate(cats):
                cv.text(x0 + slot * (ci + 0.5), y1 + 14, cat, ink, scale=3, anchor="middle")
            for si, s in enumerate(p["series"]):
                col = hex_rgb(palette_color(style, color_idx[s["name"]]))
                for ci, v in enumerate(s["y"]):
                    bx = x0 + slot * ci + slot * 0.14 + si * bw
                    cv.rect(bx, Y(max(v, 0)), bx + bw, Y(min(v, 0)), col)
                    cv.rect(bx, Y(max(v, 0)), bx + bw, Y(min(v, 0)), ink, fill=False, width=2)
        else:
            for t in nice_ticks(xa, xb):
                if xa <= t <= xb:
                    cv.text(X(t), y1 + 14, fmt_num(t), ink, scale=3, anchor="middle")
            for s in p["series"]:
                col = hex_rgb(palette_color(style, color_idx[s["name"]]))
                xs = s.get("x") or list(range(len(s["y"])))
                pts = [(X(x), Y(y)) for x, y in zip(xs, s["y"])]
                if p["chart"] == "line":
                    for a, b in zip(pts, pts[1:]): cv.line(a[0], a[1], b[0], b[1], col, 4)
                for (px, py) in pts: cv.circle(px, py, 7, col)
        cv.rect(x0, y0, x1, y1, hex_rgb(pal["panel_border"]), fill=False, width=2)
        cv.text((x0 + x1)/2, y1 + 48, p["xlabel"], ink, scale=3, anchor="middle")
        cv.text(cx + 18, (y0 + y1)/2, p["ylabel"], ink, scale=3)
        ly = y0 + 16
        for s in p["series"]:
            col = hex_rgb(palette_color(style, color_idx[s["name"]]))
            lw = cv.text_width(s["name"], 3) + 60
            cv.rect(x1 - lw, ly, x1 - lw + 34, ly + 16, col)
            cv.text(x1 - lw + 44, ly, s["name"], ink, scale=3)
            ly += 34
    cv.save(path)
    return f"raster_fallback(non_ascii_glyphs={cv.non_ascii})"

MAPPING_FIELDS = ["figure_no", "figure_id", "title", "panel_labels",
                  "chart_types", "source_materials", "series_names",
                  "svg_file", "png_file", "png_engine"]

def render_series(spec, outdir, style=None, force_raster=False):
    style = style or load_style()
    os.makedirs(outdir, exist_ok=True)
    if isinstance(spec, dict) and spec.get("figures") == []:
        # Degrade, don't crash: no usable material still gets a complete,
        # honest baseline (empty mapping + style + report) so the agent
        # can deliver status=failed with reasons instead of a traceback.
        with open(os.path.join(outdir, "mapping.csv"), "w", newline="",
                  encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=MAPPING_FIELDS).writeheader()
        with open(os.path.join(outdir, "mapping.md"), "w", encoding="utf-8") as f:
            f.write("# Material / figure mapping\n\nNo figures could be "
                    "produced from the materials; see materials_inventory.json "
                    "skipped reasons and result.json limits.\n")
        with open(os.path.join(outdir, "style_config.json"), "w",
                  encoding="utf-8") as f:
            json.dump(style, f, ensure_ascii=False, indent=2)
        report = {"style_name": style["style_name"], "figures": 0, "panels": 0,
                  "mapping": [], "series_color_index": {},
                  "warning": "no figures in spec; nothing rendered"}
        with open(os.path.join(outdir, "render_report.json"), "w",
                  encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        return report
    errs = validate_spec(spec)
    if errs: raise ValueError("; ".join(errs))
    color_idx = series_color_index(spec)
    mapping, panel_start = [], 0
    for fi, fig in enumerate(spec["figures"], 1):
        base = f"fig{fi:02d}_{slugify(fig.get('id') or fig['title'])}"
        svg_text, labels = render_svg(fig, spec, style, color_idx, panel_start)
        with open(os.path.join(outdir, base + ".svg"), "w", encoding="utf-8") as f:
            f.write(svg_text)
        png_path = os.path.join(outdir, base + ".png")
        if force_raster:
            engine = render_png_raster(fig, spec, style, color_idx, panel_start, png_path)
        else:
            try:
                engine = render_png_mpl(fig, spec, style, color_idx, panel_start, png_path)
            except Exception as e:  # degrade, never crash
                engine = render_png_raster(fig, spec, style, color_idx, panel_start, png_path) \
                    + f" [matplotlib failed: {type(e).__name__}]"
        mapping.append({
            "figure_no": fi, "figure_id": fig.get("id") or base,
            "title": fig["title"], "panel_labels": " ".join(labels),
            "chart_types": ",".join(p["chart"] for p in fig["panels"]),
            "source_materials": ";".join(fig.get("source_materials") or []),
            "series_names": ";".join(dict.fromkeys(
                s["name"] for p in fig["panels"] for s in p["series"])),
            "svg_file": base + ".svg", "png_file": base + ".png",
            "png_engine": engine})
        panel_start += len(fig["panels"])
    with open(os.path.join(outdir, "mapping.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MAPPING_FIELDS); w.writeheader(); w.writerows(mapping)
    md = ["# Material / figure mapping", "",
          "| # | Figure | Panels | Charts | Source materials | Series | SVG | PNG |",
          "|---|---|---|---|---|---|---|---|"]
    for m in mapping:
        md.append(f"| {m['figure_no']} | {m['title']} | {m['panel_labels']} | {m['chart_types']} "
                  f"| {m['source_materials'] or 'not_reported'} | {m['series_names']} "
                  f"| {m['svg_file']} | {m['png_file']} |")
    with open(os.path.join(outdir, "mapping.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open(os.path.join(outdir, "style_config.json"), "w", encoding="utf-8") as f:
        json.dump(style, f, ensure_ascii=False, indent=2)
    report = {"style_name": style["style_name"], "figures": len(mapping),
              "panels": panel_start, "mapping": mapping,
              "series_color_index": color_idx}
    with open(os.path.join(outdir, "render_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report

DEMO = {"series_title": "Demo", "figures": [
    {"id": "growth", "title": "Growth curves", "source_materials": ["demo.csv"],
     "panels": [{"chart": "line", "xlabel": "Time (h)", "ylabel": "OD600",
                 "series": [{"name": "Control", "x": [0, 2, 4, 6], "y": [0.1, 0.3, 0.7, 1.0]},
                            {"name": "Treated", "x": [0, 2, 4, 6], "y": [0.1, 0.2, 0.35, 0.5]}]}]},
    {"id": "yield", "title": "Yield by group", "source_materials": ["demo2.csv"],
     "panels": [{"chart": "grouped_bar", "xlabel": "Group", "ylabel": "Yield (g/L)",
                 "categories": ["A", "B"],
                 "series": [{"name": "Control", "y": [3.1, 4.0], "yerr": [0.2, 0.3]},
                            {"name": "Treated", "y": [2.2, 2.8], "yerr": [0.15, 0.25]}]}]}]}

def self_test():
    import tempfile
    ok = total = 0
    def check(name, cond):
        nonlocal ok, total; total += 1; ok += bool(cond)
        print(("PASS " if cond else "FAIL ") + name)
    check("demo spec valid", validate_spec(DEMO) == [])
    bad = json.loads(json.dumps(DEMO)); bad["figures"][0]["panels"][0]["series"][0]["y"] = []
    check("empty y rejected", validate_spec(bad) != [])
    bad2 = json.loads(json.dumps(DEMO)); del bad2["figures"][1]["panels"][0]["categories"]
    check("bar without categories rejected", validate_spec(bad2) != [])
    bad3 = json.loads(json.dumps(DEMO))
    bad3["figures"][0]["panels"][0]["series"][0]["y"][1] = float("nan")
    check("NaN y rejected (no silent nan coords)", validate_spec(bad3) != [])
    bad4 = json.loads(json.dumps(DEMO))
    bad4["figures"][1]["panels"][0]["series"][0]["yerr"] = [0.2, -0.1]
    check("negative yerr rejected", validate_spec(bad4) != [])
    check("same name same color index", series_color_index(DEMO) == {"Control": 0, "Treated": 1})
    check("panel labels past z", [panel_label(i) for i in (0, 25, 26, 27, 51, 52)]
          == ["(a)", "(z)", "(aa)", "(ab)", "(az)", "(ba)"])
    check("long categories rotate, short do not",
          rotate_cats(["Very long treatment name %d" % i for i in range(10)])
          and not rotate_cats(["A", "B", "C"]))
    fam = mpl_font_family({"title": "生长曲线", "panels": []})
    check("cjk text puts installed cjk font first (else dejavu)",
          fam[0] != "DejaVu Sans" or len(fam) == 1)
    check("latin text keeps dejavu first",
          mpl_font_family(DEMO["figures"][0])[0] == "DejaVu Sans")
    with tempfile.TemporaryDirectory() as d:
        rep = render_series(DEMO, d, force_raster=True)
        files = sorted(os.listdir(d))
        check("svg+png per figure", all(f in files for f in
              ["fig01_growth.svg", "fig01_growth.png", "fig02_yield.svg", "fig02_yield.png"]))
        check("mapping+style+report", all(f in files for f in
              ["mapping.csv", "mapping.md", "style_config.json", "render_report.json"]))
        svg = open(os.path.join(d, "fig01_growth.svg"), encoding="utf-8").read()
        check("svg exact text + palette", "Growth curves" in svg and "#0072B2" in svg and "(a)" in svg)
        check("svg font stack has cjk fallback", "Noto Sans CJK" in svg)
        svg2 = open(os.path.join(d, "fig02_yield.svg"), encoding="utf-8").read()
        check("panel labels continue (b)", "(b)" in svg2)
        from _common import png_size
        check("raster png valid", png_size(os.path.join(d, "fig01_growth.png")) == (1700, 1150))
        check("report counts", rep["figures"] == 2 and rep["panels"] == 2)
    with tempfile.TemporaryDirectory() as d:
        rep0 = render_series({"figures": []}, d)
        check("empty spec degrades, writes baseline, no crash",
              rep0["figures"] == 0 and all(f in os.listdir(d) for f in
              ["mapping.csv", "mapping.md", "style_config.json",
               "render_report.json"]))
    print(f"render_series self-test: {ok}/{total}")
    return 0 if ok == total else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec"); ap.add_argument("--out", default="/app/output")
    ap.add_argument("--style"); ap.add_argument("--force-raster", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: sys.exit(self_test())
    if not a.spec: ap.error("--spec required (or --self-test)")
    with open(a.spec, encoding="utf-8") as f: spec = json.load(f)
    rep = render_series(spec, a.out, load_style(a.style) if a.style else None, a.force_raster)
    print(json.dumps({"figures": rep["figures"], "panels": rep["panels"],
                      "files": [m["svg_file"] + "+" + m["png_file"] for m in rep["mapping"]]},
                     ensure_ascii=False))
