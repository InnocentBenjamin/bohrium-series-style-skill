#!/usr/bin/env python3
"""Audit a rendered figure series against spec + locked style.

Checks (errors fail, warnings listed):
- every figure has SVG+PNG, mapping.csv rows match files on disk
- each SVG embeds locked style name, font family, title/axis/legend text
  verbatim from spec, panel labels sequential (a)(b)(c)...
- colors used in SVGs are subset of locked palette (+ink/grid/border/bg);
  same series name uses same color in every figure
- font sizes in SVGs are subset of locked typography (x2 svg units)
- PNGs are valid, >=1000px wide; data values in spec are finite numbers
Usage: audit_series.py --spec series_spec.json --dir /app/output [--out audit_report.json]
       audit_series.py --self-test
"""
import argparse, csv, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import load_style, palette_color, esc, png_size, panel_label
from render_series import validate_spec, series_color_index, DEMO, render_series

def audit(spec, outdir, style=None):
    style = style or load_style()
    errors, warnings = [], []
    errs = validate_spec(spec)
    if errs: return {"ok": False, "errors": errs, "warnings": []}
    color_idx = series_color_index(spec)
    allowed_colors = {c.upper() for c in style["palette"]["categorical"]} | {
        style["palette"][k].upper() for k in ("ink", "muted", "grid", "background", "panel_border")}
    allowed_sizes = {str(v * 2.0) for k, v in style["typography"].items()
                     if k.endswith("_pt") and isinstance(v, (int, float))}
    allowed_sizes |= {str(int(float(s))) for s in list(allowed_sizes)}
    # mapping
    map_path = os.path.join(outdir, "mapping.csv")
    rows = []
    if not os.path.exists(map_path):
        errors.append("mapping.csv missing")
    else:
        with open(map_path, encoding="utf-8") as f: rows = list(csv.DictReader(f))
        if len(rows) != len(spec["figures"]):
            errors.append(f"mapping rows {len(rows)} != figures {len(spec['figures'])}")
    panel_no = 0
    for fi, fig in enumerate(spec["figures"]):
        row = rows[fi] if fi < len(rows) else {}
        for key in ("svg_file", "png_file"):
            fn = row.get(key, "")
            if not fn or not os.path.exists(os.path.join(outdir, fn)):
                errors.append(f"figure {fi+1} {key} missing on disk: {fn}")
        if row.get("title") != fig["title"]:
            errors.append(f"figure {fi+1} mapping title mismatch")
        if not (fig.get("source_materials")):
            warnings.append(f"figure {fi+1} has no source_materials recorded")
        svg_path = os.path.join(outdir, row.get("svg_file", ""))
        if not os.path.exists(svg_path): continue
        svg = open(svg_path, encoding="utf-8").read()
        if f'data-style="{style["style_name"]}"' not in svg:
            errors.append(f"figure {fi+1} svg missing locked style token")
        if esc(style["typography"]["font_family"]) not in svg:
            errors.append(f"figure {fi+1} svg font family not locked style")
        for text in [fig["title"]] + [t for p in fig["panels"]
                      for t in [p["xlabel"], p["ylabel"]] +
                      [s["name"] for s in p["series"]] +
                      list(p.get("categories") or [])]:
            if esc(text) not in svg:
                errors.append(f"figure {fi+1} svg missing verbatim text: {text!r}")
        for p in fig["panels"]:
            label = panel_label(panel_no); panel_no += 1
            if label not in svg:
                errors.append(f"figure {fi+1} missing panel label {label}")
            for s in p["series"]:
                col = palette_color(style, color_idx[s["name"]])
                if col.upper() not in svg.upper():
                    errors.append(f"figure {fi+1} series {s['name']!r} color {col} absent")
        used = {c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}", svg)}
        extra = used - allowed_colors
        if extra: errors.append(f"figure {fi+1} non-palette colors: {sorted(extra)}")
        sizes = set(re.findall(r'font-size="([0-9.]+)"', svg))
        bad_sizes = {s for s in sizes if s not in allowed_sizes
                     and str(float(s)) not in allowed_sizes}
        if bad_sizes: errors.append(f"figure {fi+1} non-locked font sizes: {sorted(bad_sizes)}")
        png_path = os.path.join(outdir, row.get("png_file", ""))
        if os.path.exists(png_path):
            size = png_size(png_path)
            if not size: errors.append(f"figure {fi+1} png invalid")
            elif size[0] < 1000: warnings.append(f"figure {fi+1} png width {size[0]} < 1000")
    if not os.path.exists(os.path.join(outdir, "style_config.json")):
        errors.append("style_config.json missing")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "figures": len(spec["figures"]), "panels": panel_no,
            "style_name": style["style_name"]}

def self_test():
    import tempfile, shutil
    ok = total = 0
    def check(name, cond):
        nonlocal ok, total; total += 1; ok += bool(cond)
        print(("PASS " if cond else "FAIL ") + name)
    with tempfile.TemporaryDirectory() as d:
        render_series(DEMO, d, force_raster=True)
        rep = audit(DEMO, d)
        check("clean series audits ok", rep["ok"] and rep["panels"] == 2)
        # tamper: wrong color
        p = os.path.join(d, "fig01_growth.svg")
        svg = open(p, encoding="utf-8").read().replace("#0072B2", "#FF00FF")
        open(p, "w", encoding="utf-8").write(svg)
        check("non-palette color caught", not audit(DEMO, d)["ok"])
        render_series(DEMO, d, force_raster=True)
        os.remove(os.path.join(d, "fig02_yield.png"))
        check("missing png caught", not audit(DEMO, d)["ok"])
        render_series(DEMO, d, force_raster=True)
        svg = open(p, encoding="utf-8").read().replace("OD600", "OD999")
        open(p, "w", encoding="utf-8").write(svg)
        check("altered axis text caught", not audit(DEMO, d)["ok"])
    print(f"audit_series self-test: {ok}/{total}")
    return 0 if ok == total else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec"); ap.add_argument("--dir", default="/app/output")
    ap.add_argument("--out"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: sys.exit(self_test())
    if not a.spec: ap.error("--spec required (or --self-test)")
    with open(a.spec, encoding="utf-8") as f: spec = json.load(f)
    rep = audit(spec, a.dir)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["ok"] else 1)
