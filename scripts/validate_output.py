#!/usr/bin/env python3
"""Mechanically validate /app/output/result.json + delivery completeness.

Status decision (binding): ok = audit ok AND every figure SVG+PNG+mapping
present AND result.json carries case_id + all output_contract fields;
partial = figures delivered but something missing/warned; failed = no
figures or result.json unusable. Never claim ok for an incomplete set.

Usage: validate_output.py --dir /app/output --case /input/case.json
       validate_output.py --self-test
"""
import argparse, json, os, sys

REQUIRED = ["case_id", "status", "files", "figures", "style_name",
            "mapping_file", "audit_ok", "assumptions", "limits",
            "sources", "uncertainty", "warnings"]

def contract_fields(case):
    oc = (case or {}).get("output_contract") or {}
    if isinstance(oc, dict):
        fields = oc.get("fields") or oc.get("required_fields") or []
        if isinstance(fields, dict): fields = list(fields.keys())
        return [str(f) for f in fields]
    if isinstance(oc, list):
        return [str(f.get("name", f)) if isinstance(f, dict) else str(f) for f in oc]
    return []

def validate(outdir, case=None):
    errors, warnings = [], []
    result_path = os.path.join(outdir, "result.json")
    result = None
    if not os.path.exists(result_path):
        errors.append("result.json missing")
    else:
        try:
            with open(result_path, encoding="utf-8") as f: result = json.load(f)
        except Exception as e:
            errors.append(f"result.json unparseable: {e}")
    if result is not None:
        for k in REQUIRED:
            if k not in result: errors.append(f"result.json missing field: {k}")
        for k in contract_fields(case):
            if k not in result: errors.append(f"result.json missing output_contract field: {k}")
        if case and case.get("case_id") and result.get("case_id") != case["case_id"]:
            errors.append("result.json case_id != case.json case_id")
        for fn in result.get("files") or []:
            if not os.path.exists(os.path.join(outdir, fn)):
                errors.append(f"listed file missing: {fn}")
    svgs = [f for f in os.listdir(outdir) if f.endswith(".svg")] if os.path.isdir(outdir) else []
    pngs = [f for f in os.listdir(outdir) if f.endswith(".png")] if os.path.isdir(outdir) else []
    if not svgs: errors.append("no SVG figures delivered")
    if len(pngs) < len(svgs): errors.append(f"PNG count {len(pngs)} < SVG count {len(svgs)}")
    for fn in ("mapping.csv", "mapping.md", "style_config.json", "audit_report.json"):
        if not os.path.exists(os.path.join(outdir, fn)):
            errors.append(f"{fn} missing")
    audit_ok = None
    ap = os.path.join(outdir, "audit_report.json")
    if os.path.exists(ap):
        try:
            audit_ok = json.load(open(ap, encoding="utf-8")).get("ok")
            if audit_ok is not True: warnings.append("audit_report ok != true")
        except Exception:
            errors.append("audit_report.json unparseable")
    if not svgs or result is None:
        status = "failed"
    elif errors or audit_ok is not True:
        status = "partial"
    else:
        status = "ok"
    return {"ok": status == "ok", "recommended_status": status,
            "errors": errors, "warnings": warnings,
            "svg_count": len(svgs), "png_count": len(pngs)}

def self_test():
    import tempfile
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from render_series import DEMO, render_series
    from audit_series import audit
    ok = total = 0
    def check(name, cond):
        nonlocal ok, total; total += 1; ok += bool(cond)
        print(("PASS " if cond else "FAIL ") + name)
    with tempfile.TemporaryDirectory() as d:
        render_series(DEMO, d, force_raster=True)
        rep = audit(DEMO, d)
        json.dump(rep, open(os.path.join(d, "audit_report.json"), "w"))
        files = sorted(os.listdir(d)) + ["result.json"]
        result = {"case_id": "demo-1", "status": "ok", "files": files,
                  "figures": 2, "style_name": rep["style_name"],
                  "mapping_file": "mapping.csv", "audit_ok": True,
                  "assumptions": [], "limits": [], "sources": ["demo.csv"],
                  "uncertainty": "none", "warnings": [], "summary": "demo"}
        json.dump(result, open(os.path.join(d, "result.json"), "w"))
        case = {"case_id": "demo-1", "output_contract": {"fields": ["summary"]}}
        check("complete delivery ok", validate(d, case)["recommended_status"] == "ok")
        del result["summary"]
        json.dump(result, open(os.path.join(d, "result.json"), "w"))
        check("missing contract field -> partial",
              validate(d, case)["recommended_status"] == "partial")
        os.remove(os.path.join(d, "fig01_growth.svg")); os.remove(os.path.join(d, "fig02_yield.svg"))
        check("no figures -> failed", validate(d, case)["recommended_status"] == "failed")
    print(f"validate_output self-test: {ok}/{total}")
    return 0 if ok == total else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/app/output"); ap.add_argument("--case")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test: sys.exit(self_test())
    case = json.load(open(a.case, encoding="utf-8")) if a.case and os.path.exists(a.case) else None
    rep = validate(a.dir, case)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["ok"] else 1)
