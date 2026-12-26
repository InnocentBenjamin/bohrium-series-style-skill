#!/usr/bin/env python3
"""Build a series spec from material files WITHOUT hand transcription.

Scans an input directory: each CSV/TSV becomes one figure (first column =
x/categories, remaining numeric columns = series, names verbatim from
headers); each JSON with {title,panels} is merged as a figure. Writes
series_spec.json + materials_inventory.json (file, sha256, rows, columns)
so material->figure mapping is mechanical and auditable.

Usage: make_spec.py --input-dir /input --out series_spec.json
       make_spec.py --self-test
"""
import argparse, csv, hashlib, json, math, os, re, sys

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()

def read_table(path):
    text = None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, encoding=enc, newline="") as f:
                text = f.read()
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"cannot decode {path}")
    if path.lower().endswith(".tsv"):
        delim = "\t"
    else:  # sniff: European Excel exports use ;, some tools use tabs
        first = next((ln for ln in text.splitlines() if ln.strip()), "")
        delim = max((",", ";", "\t"), key=first.count)
    import io
    return list(csv.reader(io.StringIO(text), delimiter=delim))

def is_num(s):
    try: return math.isfinite(float(s))
    except (TypeError, ValueError): return False

_MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "--", "inf",
            "+inf", "-inf", "infinity", "+infinity", "-infinity", "缺失"}

def parse_cell(s):
    """-> ("num", value, err|None) | ("missing", None, None) | ("text",).
    Missing/non-finite cells (empty, NA, NaN, inf: pandas/Excel defaults)
    must never poison a figure or silently drop a whole series; "a±b"
    cells carry their error bar with them."""
    t = str(s).strip()
    if t.lower() in _MISSING: return ("missing", None, None)
    for sep in ("±", "+/-"):
        if sep in t:
            a, _, b = t.partition(sep)
            try:
                v, e = float(a), float(b)
            except ValueError:
                return ("text", None, None)
            if math.isfinite(v) and math.isfinite(e):
                return ("num", v, abs(e))
            return ("missing", None, None)
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return ("text", None, None)
    return ("num", v, None) if math.isfinite(v) else ("missing", None, None)

def figure_from_table(path, rows):
    width = max(len(r) for r in rows)
    header = rows[0] + [""] * (width - len(rows[0]))
    data = [r + [""] * (width - len(r)) for r in rows[1:]
            if any(c.strip() for c in r)]
    name = os.path.splitext(os.path.basename(path))[0]
    notes, parsed = [], {}
    for j in range(width):
        parsed[j] = [parse_cell(r[j]) for r in data]
    numeric_cols = []
    for j in range(1, width):
        kinds = [c[0] for c in parsed[j]]
        if "num" in kinds and "text" not in kinds:
            numeric_cols.append(j)
        elif header[j].strip():
            why = "mixed numeric/text cells" if "num" in kinds else "non-numeric"
            notes.append(f"column '{header[j].strip()}' not plotted ({why}); "
                         "check it is not a series")
    if not numeric_cols or not data:
        return None, "no numeric series columns"
    first_kinds = [c[0] for c in parsed[0]]
    first_numeric = "num" in first_kinds and "text" not in first_kinds
    series = []
    if first_numeric:
        for j in numeric_cols:
            sname = header[j].strip() or f"series{j}"
            pts = [(x[1], y[1], y[2]) for x, y in zip(parsed[0], parsed[j])
                   if x[0] == y[0] == "num"]
            dropped = len(data) - len(pts)
            if not pts:
                notes.append(f"series '{sname}' dropped: no usable points")
                continue
            if dropped:
                notes.append(f"series '{sname}': {dropped} missing/non-finite "
                             "point(s) dropped, not interpolated")
            s = {"name": sname, "x": [p[0] for p in pts], "y": [p[1] for p in pts]}
            if any(p[2] is not None for p in pts):
                s["yerr"] = [p[2] or 0.0 for p in pts]
                notes.append(f"series '{sname}': error bars parsed from ± cells")
            series.append(s)
    else:
        live = []
        for j in numeric_cols:
            if any(c[0] == "num" for c in parsed[j]):
                live.append(j)
            else:
                notes.append(f"series '{header[j].strip() or j}' dropped: "
                             "all values missing")
        keep = [i for i in range(len(data))
                if all(parsed[j][i][0] == "num" for j in live)]
        dropped_cats = [data[i][0].strip() for i in range(len(data)) if i not in keep]
        if dropped_cats:
            notes.append(f"categories dropped (missing value in some series): "
                         f"{dropped_cats}; not imputed")
        if not keep or not live:
            return None, "all rows have missing values"
        for j in live:
            sname = header[j].strip() or f"series{j}"
            s = {"name": sname, "y": [parsed[j][i][1] for i in keep]}
            if any(parsed[j][i][2] is not None for i in keep):
                s["yerr"] = [parsed[j][i][2] or 0.0 for i in keep]
                notes.append(f"series '{sname}': error bars parsed from ± cells")
            series.append(s)
    if not series:
        return None, "no usable series"
    panel = {"chart": "line" if first_numeric else "grouped_bar",
             "xlabel": header[0].strip() or "x",
             "ylabel": series[0]["name"] if len(series) == 1 else "value",
             "series": series}
    if not first_numeric:
        panel["categories"] = [data[i][0].strip() for i in keep]
    fig = {"id": name, "title": name.replace("_", " "),
           "source_materials": [os.path.basename(path)], "panels": [panel]}
    if notes: fig["data_notes"] = notes
    return fig, None

def _json_num(v):
    if isinstance(v, bool): return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    kind, val, _ = parse_cell(v) if isinstance(v, str) else ("text", None, None)
    return val if kind == "num" else None

def clean_json_figure(obj, rel):
    """Fill contract defaults + drop non-finite points so a JSON material
    that is merely incomplete still renders a baseline instead of
    crashing the pipeline; every default/drop is noted for refinement."""
    notes = []
    stem = os.path.splitext(os.path.basename(rel))[0]
    if not obj.get("id"): obj["id"] = stem
    if not obj.get("title"):
        obj["title"] = stem.replace("_", " ")
        notes.append("JSON figure had no title; filename title inserted, "
                     "replace verbatim if a real title exists")
    obj.setdefault("source_materials", [rel])
    for p in obj.get("panels", []):
        if not isinstance(p, dict): continue
        if p.get("chart") not in ("line", "bar", "grouped_bar", "scatter"):
            p["chart"] = "grouped_bar" if p.get("categories") else "line"
            notes.append(f"panel chart defaulted to {p['chart']}; verify semantics")
        for key, default in (("xlabel", "x"), ("ylabel", "value")):
            if not p.get(key):
                p[key] = default
                notes.append(f"panel {key} missing; placeholder '{default}' "
                             "inserted, replace with verbatim quantity+unit")
        series = [s for s in p.get("series", []) if isinstance(s, dict)]
        p["series"] = series
        for i, s in enumerate(series):
            if not s.get("name"): s["name"] = f"series{i + 1}"
        cats = p.get("categories")
        if cats and series and all(isinstance(s.get("y"), list)
                                   and len(s["y"]) == len(cats) for s in series):
            keep = [i for i in range(len(cats))
                    if all(_json_num(s["y"][i]) is not None for s in series)]
            if len(keep) < len(cats):
                notes.append(f"categories dropped (missing/non-finite value): "
                             f"{[cats[i] for i in range(len(cats)) if i not in keep]}")
            p["categories"] = [cats[i] for i in keep]
            for s in series:
                for key in ("y", "x", "yerr"):
                    if isinstance(s.get(key), list) and len(s[key]) == len(cats):
                        s[key] = [(_json_num(v) if key == "y" else v)
                                  for v in (s[key][i] for i in keep)]
        else:
            for s in series:
                ys = s.get("y") if isinstance(s.get("y"), list) else []
                keep = [i for i, v in enumerate(ys) if _json_num(v) is not None]
                if len(keep) < len(ys):
                    notes.append(f"series '{s['name']}': {len(ys) - len(keep)} "
                                 "missing/non-finite point(s) dropped")
                for key in ("y", "x", "yerr"):
                    if isinstance(s.get(key), list) and len(s[key]) == len(ys):
                        s[key] = [(_json_num(v) if key == "y" else v)
                                  for v in (s[key][i] for i in keep)]
        p["series"] = [s for s in series if s.get("y")]
    if notes:
        obj["data_notes"] = list(obj.get("data_notes", [])) + notes
    return obj

def make_spec(input_dir):
    figures, inventory, skipped, used_ids = [], [], [], set()
    paths = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fn in sorted(files):
            paths.append(os.path.relpath(os.path.join(root, fn), input_dir))
    for rel in sorted(paths):
        path = os.path.join(input_dir, rel)
        fn = os.path.basename(rel)
        entry = {"file": rel, "bytes": os.path.getsize(path), "sha256": sha256(path)}
        low = fn.lower()
        try:
            if low.endswith((".csv", ".tsv")):
                rows = read_table(path)
                entry.update(rows=max(len(rows) - 1, 0),
                             columns=rows[0] if rows else [])
                fig, why = (figure_from_table(path, rows)
                            if len(rows) > 1 else (None, "empty"))
                # title row(s) above the real header (common Excel export)
                skip = 1
                while fig is None and len(rows) - skip > 1 and skip <= 2:
                    fig, why = figure_from_table(path, rows[skip:])
                    if fig is not None:
                        title_row = " ".join(c.strip() for c in rows[skip - 1]
                                             if c.strip())
                        fig.setdefault("data_notes", []).insert(0,
                            f"row(s) above header treated as title row "
                            f"('{title_row}'); header is row {skip + 1}")
                        entry["columns"] = rows[skip]
                    skip += 1
                if fig:
                    fig["source_materials"] = [rel]
                    figures.append(fig); entry["figure_id"] = fig["id"]
                else: skipped.append({"file": rel, "reason": why})
            elif low.endswith(".json") and fn != "case.json":
                with open(path, encoding="utf-8") as f: obj = json.load(f)
                if isinstance(obj, dict) and obj.get("panels"):
                    obj = clean_json_figure(obj, rel)
                    figures.append(obj); entry["figure_id"] = obj.get("id", rel)
                else:
                    skipped.append({"file": rel, "reason": "json without panels"})
            else:
                skipped.append({"file": rel, "reason": "unsupported material type; record in mapping notes"})
        except Exception as e:
            skipped.append({"file": rel, "reason": f"{type(e).__name__}: {e}"})
        inventory.append(entry)
    for fig in figures:  # duplicate stems (a.csv + a.tsv, subdirs): unique ids
        base, n = fig.get("id") or "figure", 2
        while fig.get("id") in used_ids:
            fig["id"] = f"{base}_{n}"; n += 1
        used_ids.add(fig.get("id"))
    return {"series_title": "Figure series", "figures": figures}, inventory, skipped

def refine_warnings(spec):
    """Flag auto-spec guesses that MUST be checked against task.md/materials
    in the mandatory refinement step (SKILL.md). Warnings only: never
    auto-rename, drop, or regroup anything here."""
    warns, names = [], set()
    for fig in spec.get("figures", []):
        fid = fig.get("id", "?")
        stems = {os.path.splitext(os.path.basename(m))[0].replace("_", " ")
                 for m in fig.get("source_materials", [])}
        if fig.get("title") in stems:
            warns.append(f"{fid}: title is filename-derived; replace with "
                         "task.md/material title verbatim if one exists")
        for note in fig.get("data_notes", []):
            warns.append(f"{fid}: {note}; record in result.json "
                         "assumptions/limits")
        for p in fig.get("panels", []):
            if p.get("ylabel") == "value":
                warns.append(f"{fid}: ylabel='value' is a placeholder; set the "
                             "verbatim quantity+unit from task.md/headers")
            cats = p.get("categories") or []
            if len(cats) > 8 or any(len(str(c)) > 14 for c in cats):
                warns.append(f"{fid}: many/long category labels; check crowding")
            for s in p.get("series", []):
                names.add(s.get("name", ""))
                low = str(s.get("name", "")).lower()
                if any(k in low for k in ("err", "sd", "sem", "std",
                        "uncertain", "误差", "标准差", "标准误")):
                    warns.append(f"{fid}: series '{s.get('name')}' looks like "
                                 "an error column; if so move it to yerr, "
                                 "do not plot it as a series")
    if len(names) > 8:
        warns.append(f"{len(names)} distinct series > 8 palette colors; "
                     "colors will repeat — check grouping/naming")
    return warns

def self_test():
    import tempfile
    ok = total = 0
    def check(name, cond):
        nonlocal ok, total; total += 1; ok += bool(cond)
        print(("PASS " if cond else "FAIL ") + name)
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "growth.csv"), "w").write(
            "Time (h),Control,Treated\n0,0.1,0.1\n2,0.3,0.2\n4,0.7,0.35\n")
        open(os.path.join(d, "yield.csv"), "w").write(
            "Group,Control,Treated\nA,3.1,2.2\nB,4.0,2.8\n")
        open(os.path.join(d, "notes.txt"), "w").write("hello")
        spec, inv, skipped = make_spec(d)
        check("two figures built", len(spec["figures"]) == 2)
        check("line vs bar detected", [f["panels"][0]["chart"] for f in spec["figures"]]
              == ["line", "grouped_bar"])
        check("values verbatim", spec["figures"][0]["panels"][0]["series"][1]["y"] == [0.1, 0.2, 0.35])
        check("inventory hashes", all(len(e["sha256"]) == 64 for e in inv))
        check("unsupported skipped with reason", skipped and skipped[0]["file"] == "notes.txt")
        from render_series import validate_spec
        check("spec passes render validation", validate_spec(spec) == [])
        w = refine_warnings(spec)
        check("refine warnings flag filename title + placeholder ylabel",
              any("filename-derived" in x for x in w)
              and any("ylabel='value'" in x for x in w))
        bad = {"figures": [{"id": "f", "title": "Real title",
                "source_materials": ["f.csv"], "panels": [{"ylabel": "OD600",
                "series": [{"name": "Control_err", "y": [0.1]}]}]}]}
        check("refine warnings flag error column as series",
              any("error column" in x for x in refine_warnings(bad)))
        # missing/non-finite cells: drop the point, never the series,
        # never emit NaN into the spec
        open(os.path.join(d, "miss.csv"), "w").write(
            "Time,Control,Treated\n0,0.1,0.1\n2,NaN,\n4,0.7,NA\n6,inf,0.5\n")
        spec2, _, _ = make_spec(d)
        miss = [f for f in spec2["figures"] if f["id"] == "miss"][0]
        ms = {s["name"]: s for s in miss["panels"][0]["series"]}
        check("missing cells drop points not series",
              ms["Control"]["y"] == [0.1, 0.7] and ms["Control"]["x"] == [0.0, 4.0]
              and ms["Treated"]["y"] == [0.1, 0.5])
        check("spec is strict JSON (no NaN/Infinity)",
              "NaN" not in json.dumps(spec2) and "Infinity" not in json.dumps(spec2))
        check("dropped points surfaced as refine warnings",
              any("dropped, not interpolated" in x for x in refine_warnings(spec2)))
        check("missing-data spec passes render validation",
              validate_spec(spec2) == [])
        open(os.path.join(d, "pm.csv"), "w").write(
            "Group,Control,Treated\nA,3.1±0.2,2.2±0.1\nB,4.0±0.3,\nC,3.6±0.2,2.5±0.2\n")
        spec3, _, _ = make_spec(d)
        pm = [f for f in spec3["figures"] if f["id"] == "pm"][0]
        ps = {s["name"]: s for s in pm["panels"][0]["series"]}
        check("± cells become y+yerr",
              ps["Control"]["y"] == [3.1, 3.6] and ps["Control"]["yerr"] == [0.2, 0.2])
        check("bar category with missing value dropped+noted",
              pm["panels"][0]["categories"] == ["A", "C"]
              and any("categories dropped" in n for n in pm["data_notes"]))
        open(os.path.join(d, "ragged.csv"), "w").write(
            "Time,Control,Treated\n0,0.1\n2,0.3,0.2\n")
        spec4, _, skipped4 = make_spec(d)
        check("ragged row keeps file, drops short point",
              any(f["id"] == "ragged" for f in spec4["figures"])
              and not any(s["file"] == "ragged.csv" for s in skipped4))
        # input-shape diversity: subdirs, ; delimiter, title row, JSON gaps
        os.makedirs(os.path.join(d, "materials"))
        open(os.path.join(d, "materials", "sub.csv"), "w").write(
            "x,Y\n1,2\n2,3\n")
        open(os.path.join(d, "semi.csv"), "w").write(
            "Time;Control\n0;0.1\n2;0.3\n")
        open(os.path.join(d, "titled.csv"), "w").write(
            "Growth experiment,,\nTime,Control,Treated\n0,0.1,0.1\n2,0.3,0.2\n")
        json.dump({"panels": [{"series": [{"name": "S", "x": [1, 2],
                                            "y": [3, float("nan")]}]}]},
                  open(os.path.join(d, "panel.json"), "w"))
        spec5, inv5, _ = make_spec(d)
        ids = [f["id"] for f in spec5["figures"]]
        check("subdir material found + inventoried by relative path",
              "sub" in ids and any(e["file"] == os.path.join("materials", "sub.csv")
                                   for e in inv5))
        check("semicolon-delimited csv parsed", "semi" in ids)
        titled = [f for f in spec5["figures"] if f["id"] == "titled"]
        check("title row above header handled+noted",
              titled and any("title row" in n
                             for n in titled[0].get("data_notes", [])))
        panel = [f for f in spec5["figures"] if f["id"] == "panel"][0]
        check("json gaps defaulted, NaN point dropped, spec valid",
              panel["title"] == "panel"
              and panel["panels"][0]["ylabel"] == "value"
              and panel["panels"][0]["series"][0]["y"] == [3.0]
              and validate_spec({"figures": [panel]}) == [])
        check("figure ids unique", len(ids) == len(set(ids)))
    print(f"make_spec self-test: {ok}/{total}")
    return 0 if ok == total else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input"); ap.add_argument("--out", default="series_spec.json")
    ap.add_argument("--inventory-out"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: sys.exit(self_test())
    spec, inv, skipped = make_spec(a.input_dir)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    inv_path = a.inventory_out or os.path.join(os.path.dirname(os.path.abspath(a.out)),
                                               "materials_inventory.json")
    with open(inv_path, "w", encoding="utf-8") as f:
        json.dump({"materials": inv, "skipped": skipped}, f, ensure_ascii=False, indent=2)
    print(json.dumps({"figures": len(spec["figures"]), "materials": len(inv),
                      "skipped": skipped,
                      "refine_warnings": refine_warnings(spec)},
                     ensure_ascii=False))
