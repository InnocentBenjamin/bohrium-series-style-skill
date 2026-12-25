# 参赛说明：系列图的素材与风格统一 Skill

- 赛事：玻尔挑战赛北化分站第二期（科研绘图方向）
- 题目：系列图的素材与风格统一（challenge-c6011c12）
- GitHub 公开链接：https://github.com/InnocentBenjamin/bohrium-series-style-skill（见 GITHUB_URL.txt）
- 一句话方法：素材机械清点（sha256/行列）→ 一条命令生成系列规格
  （数值零手抄）→ 一套写死的科研风格配置渲染全系列（每图 SVG+PNG）→
  审计脚本逐项核对风格一致性/文字逐字准确/映射完整 → 校验判定 status。

## 好任务：它解决什么问题

系列图最常见的翻车不是单图不好看，而是整组不像一组：同一种处理在
图1是蓝色、图3变红色；字号线宽各图不一；面板标号重复或跳号；素材
漏用或对不上图；标签被改写导致数字/符号错误。本 Skill 把「一组图」
当作一个整体交付：风格只定义一次、全局锁定，素材到图的对应关系
机械生成可核查，文字逐字保留。

## 好作品：怎么做到的

评分维度（质性）→ 实现对照：

| 维度 | 本包实现 |
|---|---|
| 素材对应准确 | make_spec.py 清点全部素材（sha256、行数、列名），CSV/TSV 自动成图、JSON 面板合并；不支持的素材显式 skipped+原因；mapping.csv/md 机械生成 素材→图→面板→文件 |
| 系列风格统一 | assets/style.json 写死一套风格：Okabe-Ito 色盲友好配色固定顺序、DejaVu Sans、标题11/轴10/刻度图例9pt、轴线0.8/数据线1.8pt、y 向虚线网格、无框图例、170mm、PNG 300dpi；同名系列全系列同色同标记；面板标号 (a)(b)(c) 全系列连续 |
| 文字数字符号准确 | 标题/轴标签/类别/图例逐字复制，数值由脚本从素材读入零手抄；审计脚本在每张 SVG 里逐字查找全部文本，改一个字符即报错 |
| 排版清楚易读 | 最小字号 8pt、柱状图含 0 基线、误差棒仅源数据提供时绘制、图例无框不遮数据、SVG 文字可选中 |
| 输出映射完整 | 每图 SVG+PNG（matplotlib 优先、零依赖光栅兜底永不崩）、mapping 双格式、style_config.json、audit_report.json、result.json 含 case_id+output_contract 全部字段；validate_output.py 机械判定 ok/partial/failed |

创新点：风格一致性从「审美判断」变成「机器可查的契约」——审计脚本
验证每张 SVG 的调色板子集、字号子集、字体、风格令牌、同名同色、
面板标号序列，风格漂移在交付前被拦截而非靠肉眼。

输入输出契约、规格 schema、精确命令序列见 SKILL.md；合成示例在
`examples/`（明确标注：合成数据，不是平台正式测试案例）。

复现命令：

```bash
python3 scripts/render_series.py --self-test
python3 scripts/audit_series.py --self-test
python3 scripts/make_spec.py --self-test
python3 scripts/validate_output.py --self-test
python3 scripts/render_series.py --spec examples/series_spec.json --out /tmp/out
python3 scripts/audit_series.py --spec examples/series_spec.json --dir /tmp/out --out /tmp/out/audit_report.json
```

## 好效果：验证状态（如实写）

已实测（2026-12-25 本地运行，见 README 的实测记录）：四脚本 self-test
全过（含负例：非调色板颜色、缺 PNG、轴标签被改均被审计拦截）；
合成三图系列（折线/分组柱/散点）全流程 render→audit→validate 通过，
面板标号 (a)(b)(c) 连续、同名系列同色。未在平台隐藏案例真实素材上
运行；素材为图片/PDF 时本包记录映射并要求以底层数据重绘，不描图
编造数值，相关限制写入 result.json 的 limits/uncertainty。
