---
name: series-figure-style-unification
description: Turn a set of research materials (CSV/TSV tables, JSON panel specs, notes) into ONE publication-grade figure series with a single locked style. Use when asked to make a series/set of figures, unify figure style across panels or papers, match colors/fonts/legends across figures, or produce SVG+PNG per figure with a material-to-figure mapping. Every figure uses the same colorblind-friendly palette, typography, line widths, grid, legend and panel-label rules from assets/style.json; same series name always gets the same color+marker. Produces per-figure SVG+PNG, mapping.csv/md, style_config.json, audit_report.json and result.json. Never invents data, units, or labels; text is copied verbatim from materials/spec.
---

# Series Figure Style Unification Skill

> **Execution contract first**: input `/input/case.json` + `/input/task.md`
> (+ material files under `/input`); work in `/app/work`; deliver to
> `/app/output`. Minimum complete delivery = one SVG **and** one PNG per
> figure + `mapping.csv` + `mapping.md` + `style_config.json` +
> `series_spec.json` + `materials_inventory.json` + `audit_report.json`
> (`ok: true`) + `result.json`. Exact commands in "Harbor execution
> contract"; if anything conflicts, that contract wins. Advice without
> actual figure files is a partial delivery, not a finished one.

Goal: given heterogeneous materials for a figure series, deliver figures
that look like one series — identical palette, fonts, sizes, line widths,
grid, legend style and panel labeling — with every material accounted for
in a mechanical mapping table and every text/number traceable to source.

## Hard rules (never break)

1. **One locked style.** All style tokens come from `assets/style.json`
   (Okabe-Ito palette, DejaVu Sans, title 11 / axis 10 / tick+legend 9 pt,
   axis 0.8 pt, data 1.8 pt, dashed y-grid, frameless legend, 170 mm,
   PNG 300 dpi). Never restyle a single figure; to change style, edit the
   config once and re-render the whole series.
2. **Same name, same color.** A series name maps to one palette color +
   marker across every figure (first-appearance order). Renaming a series
   in one figure only is forbidden — it breaks the mapping.
3. **Verbatim text.** Titles, axis labels, category and legend labels are
   copied character-for-character from materials/spec, including units
   and symbols. Never invent units, translate silently, or "fix" numbers.
   If a label is missing, write `not_reported` in mapping notes.
4. **No invented data.** Plotted values come from material files via
   `make_spec.py` or an explicit spec; no hand transcription of values
   into the spec when a material file exists. Error bars only when the
   source provides errors, declared in mapping notes. Missing /
   non-finite cells (empty, `NA`, `NaN`, `inf`) drop that point (or
   bar category) with a `data_notes` entry — never interpolated,
   never silently dropping the whole series; `a±b` cells become
   value + `yerr`. Every such note lands in result.json
   assumptions/limits via `refine_warnings`.
5. **Every material accounted for.** Each input material appears in
   `materials_inventory.json` (sha256, rows, columns) and either maps to
   a figure in `mapping.csv` or is listed as skipped with a reason.
   Nothing silently dropped, nothing silently merged.
6. **Audit before delivery.** Run `audit_series.py`; fix errors at the
   source (spec/materials), never edit the audit to pass. Then run
   `validate_output.py`; its status recommendation is binding.
7. **Degrade, don't crash.** Unusable material ⇒ skipped with reason +
   `status: "partial"` + explicit `limits[]`. No figures at all ⇒
   `status: "failed"` with what was received. Never return nothing,
   never claim `ok` for an incomplete set.

## Input contract

Materials under `/input` (detect by extension, subdirectories scanned
recursively and inventoried by relative path): CSV/TSV tables (utf-8 or
gb18030, Chinese headers fine, comma/semicolon/tab delimiter sniffed,
title row above the header tolerated; first column = x or categories,
remaining numeric columns = series), JSON objects with `{title, panels}`
merged as figures (missing title/labels/chart get noted placeholders
for Step B to replace verbatim), plus `case.json` (case_id,
output_contract) and `task.md` (series purpose, required figure
order/titles/labels if stated).
Images/PDFs as materials: record them in the inventory and mapping notes;
re-plot from their underlying data when provided — do not trace or
fabricate values from a picture. Excel is not read directly (export CSV).

If `task.md` prescribes figure titles, order, axis labels or series
names, those strings override file-derived ones — copy them verbatim into
the spec and note the override in `assumptions`.

## Spec schema (series_spec.json)

```json
{"series_title": "...", "figures": [
  {"id": "growth", "title": "Growth curves",
   "source_materials": ["growth.csv"], "cols": 1,
   "panels": [{"chart": "line|bar|grouped_bar|scatter",
               "title": "optional panel title",
               "xlabel": "Time (h)", "ylabel": "OD600",
               "categories": ["A","B"],
               "series": [{"name": "Control", "x": [0,2,4],
                           "y": [0.1,0.3,0.7], "yerr": [0.02,0.03,0.05]}]}]}]}
```

- `categories` required for bar/grouped_bar; `x` optional (index used).
- Multi-panel figures: `cols` sets grid columns (default 1, or 2 if >1
  panel). Panel labels (a)(b)(c)… run sequentially across the whole
  series in reading order — never restart per figure.
- Chart choice: continuous x + trend ⇒ line; discrete groups ⇒
  grouped_bar (error bars if provided); paired measurements without
  order ⇒ scatter. Bar value axes include 0.

## Style configuration (locked, assets/style.json)

| Token | Value |
|---|---|
| Palette | Okabe-Ito: #0072B2 #E69F00 #009E73 #CC79A7 #56B4E9 #D55E00 #F0E442 #000000 (fixed order, colorblind-friendly) |
| Sequential | Blues #F7FBFF → #084594 (heatmaps/gradients if needed) |
| Font | DejaVu Sans (CJK fallback Noto Sans CJK SC / Microsoft YaHei) |
| Sizes | title 11, axis label 10, tick 9, legend 9, annotation 9, panel label 11 bold; minimum 8 pt |
| Lines | axis 0.8 pt, data 1.8 pt, bar edge 0.6 pt, grid 0.5 pt dashed (y only) |
| Markers | o s ^ D v P X * in palette order; size 5 pt |
| Legend | frameless, locked 9 pt, verbatim series names |
| Panel labels | (a)(b)(c)… upper-left inside panel, bold |
| Export | SVG (text as text) + PNG 300 dpi, 170 mm wide (85 mm single column), `figNN_<slug>.svg/png` |

## Harbor execution contract

Budget: 64 model requests / 900 s / 16384 tokens per response. Scripts
are zero-dependency (matplotlib used for PNG when present, raster
fallback otherwise; SVG always generated directly).

**The one-command pipeline is only a safety baseline, never the finished
delivery.** `make_spec.py` guesses: one figure per CSV, title from the
filename, `ylabel: "value"` for multi-series panels, chart type from
x-numeric-or-not, error columns plotted as series. Those guesses are
exactly what loses marks. Run Step A to lock in a deliverable, then
Step B (mandatory refinement) to make it match the actual task, then
Step C. Skipping Step B because Step A audited `ok` is a failed run:
audit checks style tokens, not whether titles/labels/grouping are right.

Step A — baseline first (guarantees a complete delivery exists):

```bash
cd /app/work
python3 /skills/weekly-skill/scripts/make_spec.py \
  --input-dir /input --out series_spec.json   # note refine_warnings in stdout
python3 /skills/weekly-skill/scripts/render_series.py \
  --spec series_spec.json --out /app/output
python3 /skills/weekly-skill/scripts/audit_series.py \
  --spec series_spec.json --dir /app/output \
  --out /app/output/audit_report.json
cp series_spec.json baseline_spec.json
cp -a /app/output baseline_output
```

If no material is usable, render still exits 0 with an empty mapping
(`figures: 0`) and audit writes `ok: false` (exit 1 is expected there,
not a pipeline crash): skip Step B, go to Step C with
`status: "failed"` and the skipped reasons in `limits[]`.

Step B — mandatory refinement pass (one pass, spec edits only; move
whole series objects when regrouping, never retype values). Read
`/input/task.md` in full plus `materials_inventory.json`, then check
every item below against the spec and fix what is wrong; resolve every
`refine_warnings` entry or record why it is actually correct:

1. **Grouping/order**: figures/panels match task.md's intended series
   (merge CSVs into panels of one figure, or split, if the task says
   so) — not blindly one figure per file.
2. **Titles**: real titles verbatim from task.md/materials; no
   filename-derived title (`growth curves` from `growth.csv`) remains
   if a real title exists anywhere in the inputs.
3. **Axis labels**: verbatim quantity + unit from task.md/headers;
   no placeholder `value`/`x` remains if the source names the quantity.
4. **Chart semantics**: line only for ordered/continuous x, scatter
   for paired measurements, grouped_bar for discrete groups.
5. **Series hygiene**: error/SD/SEM columns moved to `yerr` (not
   plotted as series); same entity under variant names unified to one
   verbatim name so color+marker match across figures.
6. **Look at every figure** (SVG text / PNG): legend not covering
   data or the panel label, no clipped or crowded category labels
   (renderer auto-rotates long ones), panel labels sequential, and
   **no tofu boxes** — CJK text must render as real glyphs in the PNG
   (renderer picks an installed CJK font; if boxes still appear, say
   so in `limits[]` and point to the SVG, which carries exact text).
   Fix via spec (grouping/`cols`/labels), never by restyling one figure.

Then re-render + re-audit exactly as in Step A. **Fallback:** if the
refined render/audit fails and one fix attempt does not clear it,
restore the baseline (`cp baseline_spec.json series_spec.json` and
restore `baseline_output/` into `/app/output/`), note the failed
refinement in `limits[]` — a correct baseline beats a broken refinement.

Step C — finish:

```bash
cp series_spec.json materials_inventory.json /app/output/
# Write /app/output/result.json (template: examples/result_template.json):
# copy EVERY output_contract field from /input/case.json verbatim, add
# case_id/status/files/figures/style_name/mapping_file/audit_ok/
# assumptions/limits/sources/uncertainty/warnings.
# assumptions MUST list each Step B change (or "checked: <item>, no
# change" per refine_warning) so the refinement is auditable.
python3 /skills/weekly-skill/scripts/validate_output.py \
  --dir /app/output --case /input/case.json
# Set result.json status = validate recommendation, re-run validate.
```

Submission package: `/app/submission/SKILL.md` entry, mounted at
`/skills/weekly-skill`; ≤50 UTF-8 text files, single ≤500 KB, total
≤2 MB. Runtime SVG/PNG outputs are not subject to the text limit.

## Status decision table

| Situation | status |
|---|---|
| Audit ok, all figures SVG+PNG, mapping complete, contract fields present | `ok` |
| Figures delivered but material skipped / audit warnings / missing item | `partial` + `limits[]` |
| No figure could be produced / result.json unusable | `failed` + reason |

## Quality checklist (self-review before delivery)

- [ ] Step B refinement done: grouping/titles/axis labels/chart type/
      error columns checked vs task.md; every refine_warning resolved
      or justified in result.json assumptions; each figure eyeballed
- [ ] Every material in inventory; mapped or skipped-with-reason
- [ ] Same series name ⇒ same color+marker in all figures (audit-checked)
- [ ] All titles/labels verbatim; units present where source has them
- [ ] Panel labels sequential across series; no duplicate (a)
- [ ] Font sizes/palette only from locked config (audit-checked)
- [ ] Bar axes include 0; error bars only from source data
- [ ] SVG text selectable (not outlined); PNG ≥1000 px wide
- [ ] result.json: case_id + all output_contract fields + binding status

## Examples

`examples/` holds a synthetic 3-figure series (line / grouped bar /
scatter) with source CSVs, `series_spec.json`, `expected_output.md`,
`result_template.json`. Synthetic data only — not platform test cases.
Self-tests: each script accepts `--self-test`.
