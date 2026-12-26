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
import argparse, csv, hashlib, json, os, sys

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()

def read_table(path):
    delim = "\t" if path.lower().endswith(".tsv") else ","
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, encoding=enc, newline="") as f:
                rows = list(csv.reader(f, delimiter=delim))
            return rows
        except UnicodeDecodeError:
            continue
    raise ValueError(f"cannot decode {path}")

def is_num(s):
    try: float(s); return True
    except (TypeError, ValueError): return False

def figure_from_table(path, rows):
    header, data = rows[0], [r for r in rows[1:] if any(c.strip() for c in r)]
    name = os.path.splitext(os.path.basename(path))[0]
    numeric_cols = [j for j in range(1, len(header))
                    if data and all(is_num(r[j]) for r in data if j < len(r))]
    if not numeric_cols:
        return None, "no numeric series columns"
    first_numeric = all(is_num(r[0]) for r in data)
    series = []
    for j in numeric_cols:
        s = {"name": header[j].strip() or f"series{j}",
             "y": [float(r[j]) for r in data]}
        if first_numeric: s["x"] = [float(r[0]) for r in data]
        series.append(s)
    panel = {"chart": "line" if first_numeric else "grouped_bar",
             "xlabel": header[0].strip() or "x",
             "ylabel": series[0]["name"] if len(series) == 1 else "value",
             "series": series}
    if not first_numeric:
        panel["categories"] = [r[0].strip() for r in data]
    return {"id": name, "title": name.replace("_", " "),
            "source_materials": [os.path.basename(path)], "panels": [panel]}, None

def make_spec(input_dir):
    figures, inventory, skipped = [], [], []
    for fn in sorted(os.listdir(input_dir)):
        path = os.path.join(input_dir, fn)
        if not os.path.isfile(path): continue
        entry = {"file": fn, "bytes": os.path.getsize(path), "sha256": sha256(path)}
        low = fn.lower()
        try:
            if low.endswith((".csv", ".tsv")):
                rows = read_table(path)
                entry.update(rows=max(len(rows) - 1, 0),
                             columns=rows[0] if rows else [])
                fig, why = figure_from_table(path, rows) if len(rows) > 1 else (None, "empty")
                if fig: figures.append(fig); entry["figure_id"] = fig["id"]
                else: skipped.append({"file": fn, "reason": why})
            elif low.endswith(".json") and fn != "case.json":
                with open(path, encoding="utf-8") as f: obj = json.load(f)
                if isinstance(obj, dict) and obj.get("panels"):
                    obj.setdefault("source_materials", [fn])
                    figures.append(obj); entry["figure_id"] = obj.get("id", fn)
                else:
                    skipped.append({"file": fn, "reason": "json without panels"})
            else:
                skipped.append({"file": fn, "reason": "unsupported material type; record in mapping notes"})
        except Exception as e:
            skipped.append({"file": fn, "reason": f"{type(e).__name__}: {e}"})
        inventory.append(entry)
    return {"series_title": "Figure series", "figures": figures}, inventory, skipped

def refine_warnings(spec):
    """Flag auto-spec guesses that MUST be checked against task.md/materials
    in the mandatory refinement step (SKILL.md). Warnings only: never
    auto-rename, drop, or regroup anything here."""
    warns, names = [], set()
    for fig in spec.get("figures", []):
        fid = fig.get("id", "?")
        stems = {os.path.splitext(m)[0].replace("_", " ")
                 for m in fig.get("source_materials", [])}
        if fig.get("title") in stems:
            warns.append(f"{fid}: title is filename-derived; replace with "
                         "task.md/material title verbatim if one exists")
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
