# Expected output (synthetic example)

Input: `examples/series_spec.json` (or the three CSVs via `make_spec.py`).
All data here is synthetic, for format demonstration only.

```bash
python3 scripts/make_spec.py --input-dir examples --out /tmp/series_spec.json
python3 scripts/render_series.py --spec examples/series_spec.json --out /tmp/out
python3 scripts/audit_series.py --spec examples/series_spec.json --dir /tmp/out --out /tmp/out/audit_report.json
# write /tmp/out/result.json from examples/result_template.json, then:
python3 scripts/validate_output.py --dir /tmp/out
```

Expected `/tmp/out` contents:

| File | Meaning |
|---|---|
| `fig01_growth.svg` / `.png` | line chart, panel (a), Control=#0072B2, Treated=#E69F00 |
| `fig02_yield.svg` / `.png` | grouped bars + error bars, panel (b), same colors for same names |
| `fig03_dose_response.svg` / `.png` | scatter, panel (c) |
| `mapping.csv` / `mapping.md` | material -> figure -> panels -> files, mechanically generated |
| `style_config.json` | copy of the locked style actually used |
| `render_report.json` | engines used per PNG, series->color index |
| `audit_report.json` | `ok: true`, 0 errors (style tokens, verbatim text, palette, font sizes, files) |
| `result.json` | case_id + output_contract fields + status from validate_output |

Style invariants across all figures: Okabe-Ito palette in fixed order,
DejaVu Sans, title 11pt / axis 10pt / tick+legend 9pt, axis linewidth
0.8pt, data linewidth 1.8pt, dashed y-grid, frameless legend, panel
labels (a)(b)(c) sequential across the series, 170mm wide, PNG 300dpi.
