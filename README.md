# 系列图的素材与风格统一 Skill

把一组科研素材（CSV/TSV 表格、JSON 面板规格）变成**一套风格完全统一**
的系列图：每图 SVG+PNG、素材→图映射表、锁定风格配置、审计报告。

## 快速开始

```bash
# 1) 素材目录 -> 系列规格（数值零手抄，附素材清点表）
python3 scripts/make_spec.py --input-dir /input --out series_spec.json
# 2) 渲染全系列（SVG 直出；PNG 优先 matplotlib 300dpi，无则零依赖兜底）
python3 scripts/render_series.py --spec series_spec.json --out /app/output
# 3) 审计：风格令牌/调色板/字号/逐字文本/同名同色/面板标号/文件齐全
python3 scripts/audit_series.py --spec series_spec.json --dir /app/output --out /app/output/audit_report.json
# 4) 写 result.json 后校验完整性并判定 status
python3 scripts/validate_output.py --dir /app/output --case /input/case.json
```

或直接跑合成示例：`examples/series_spec.json`（折线/分组柱/散点三图，
数据为合成示例，非平台测试案例），预期产物见 `examples/expected_output.md`。

## 风格（写死一套，assets/style.json）

Okabe-Ito 色盲友好配色固定顺序 · DejaVu Sans · 标题 11 / 轴 10 /
刻度图例 9 pt · 轴线 0.8 / 数据线 1.8 pt · y 向虚线网格 · 无框图例 ·
面板标号 (a)(b)(c) 全系列连续 · 170 mm 宽 · PNG 300 dpi。
同名系列在所有图中同色同标记。改风格只改配置一处并全系列重渲染。

## 文件结构

```
SKILL.md                 流程契约（Harbor 输入输出/硬规则/状态表）
SUBMISSION.md            参赛说明（好任务/好作品/好效果）
GITHUB_URL.txt           公开仓库链接
assets/style.json        锁定风格配置
scripts/make_spec.py     素材清点 + 规格生成（零手抄）
scripts/render_series.py 系列渲染 SVG+PNG + 映射表
scripts/audit_series.py  风格一致性/文字/映射审计
scripts/validate_output.py 交付完整性 + status 判定
scripts/_common.py       共享：风格/刻度/零依赖 PNG 光栅器
examples/                合成三图系列 + 预期输出 + result 模板
```

每个脚本支持 `--self-test`（含负例拦截）。零第三方依赖即可运行
（matplotlib 存在时 PNG 质量更佳，缺失时自动降级不崩溃；
兜底 PNG 中非 ASCII 文字以方框占位并在 render_report 标记，
SVG 始终保留准确文字）。
