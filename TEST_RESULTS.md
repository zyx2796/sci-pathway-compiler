# 自检与实测记录

本文件是同一次会话里 **真实跑出来的输出**，不是预期值。命令与产物路径都在仓库内可复现。

## 1. 自检（`resources/selftest.py`）

19 项断言，全部走真实流水线（`subprocess` 调 `scan_inputs.py` → `render.py` → `finalize.py`），
断言读真实产物文件，不 mock。两种后端各跑一遍。

### 后端 A：matplotlib 3.11.2 + fontTools + Pillow

```
backend: matplotlib (SVG+PDF+PNG)
  PASS  mechanism: complete, 8 labels as <text>, fonts embedded
  PASS  mechanism: inhibition edge kept as inhibition
  PASS  mechanism: legend derived from drawn glyphs
  PASS  mechanism: compartment bands present
  PASS  chart: legend equals the two data series exactly
  PASS  chart: 6 data rows bound, per-series values copied not interpolated
  PASS  flow: yes/no branches preserved
  PASS  adversarial: fabricated entity AND fabricated number both blocked
  PASS  adversarial: scrambled field types coerced, no traceback
  PASS  adversarial: empty spec returns 'unable' (rc 3), not a crash
  PASS  adversarial: missing column still ships a labelled notice figure
  PASS  contract: unknown field -> partial + explicit unresolved list
  PASS  biology: drawio source has one real connector per relation
  PASS  biology: legend covers entity classes, evidence tier and fill override
  PASS  biology: putative inhibition drawn dashed, not solid
  PASS  biology: human gene written in mouse case is blocked with a reason
  PASS  biology: receptor off the membrane is blocked
  PASS  biology: an upstream-pointing activation is blocked
  PASS  inputs: symbol and relation candidates extracted from the material
ALL 19 SELF-TESTS PASSED
```

### 后端 B：屏蔽 matplotlib（纯标准库兜底）

```
backend: dependency-free SVG emitter only; PDF/PNG assertions relaxed, install matplotlib for the full run
ALL 19 SELF-TESTS PASSED
```

兜底路径下 `result.json` 的 `status=partial`，`unresolved_contract_fields` 恰为
`["export_pdf", "export_png"]`——只承认没做的那两件事，不多报也不少报。

## 2. 端到端案例：TNF–NF-κB（材料 + 规格 + 产物）

输入：一段 6 句的材料（`material.md`）、一份 7 实体 / 7 关系 / 4 区室的规格。

```
render.py   status=pass   renderer=matplotlib
画布 481.89 × 455.91 pt（170 mm 宽）
检查 36 项：通过 35，阻断失败 0，提示 1
```

35 项通过里包含这些**结构性**结论（不是自述，是读产物得到的）：

| 检查 | 实测依据 |
|---|---|
| `entities_grounded` | 7 个实体全部命中材料；`CHUK:IKBKB:IKBKG` 按成员逐个核对（整串在原文里并不连续出现） |
| `receptor_on_membrane` | `TNFRSF1A` 在 `bilayer=True` 的膜区室；PNG 里六边形跨过两条脂质线 |
| `direction_consistent` | 5 条有向关系全部顺向（细胞外→膜→胞质→核） |
| `gene_symbol_case` | `species=human` 下 `TNF`（基因）合规；写成 `Tnf` 会被阻断（见自检第 16 项） |
| `legend_covers_languages` | 图例 12 项：5 类实体 + 5 种关系字形 + `evidence:weak` + `scale:fill` |
| `svg_relations_traceable` | 7 条连线都带 `data-relation` / `edge-*` id |
| `pdf_fonts_embedded` | `/FontFile2` 存在，文字可选中 |
| `drawio_complete` | 10 顶点（4 区室 + 7 实体 −1 重复计数）、7 条 `edge="1"` |
| `png_valid` | 像素宽 ≥ 声明 dpi 对应值 |

唯一 1 项提示是**我自己在测试规格里写错的一条引文**（`NFKB1:RELA enters the nucleus`，材料原文是
`releases NFKB1:RELA to enter the nucleus`）。检查器把它原文列了出来——这正是它应有的行为：
`source_quotes_found` 不阻断交付，但会把编造/改写过的引文逐条点名。

## 3. 开发过程中真实修掉的缺陷（都曾在产物里可见）

| 现象 | 原因 | 修法 |
|---|---|---|
| 膜区室与细胞外区室 `order` 撞在一起、双分子层没画出来 | 区室识别只认 id，`pm` / `Plasma membrane` / `细胞膜` 全落空，回退成声明序号 | `bio.compartment()` 加别名表 + 紧凑串匹配（并要求关键词 ≥4 字符，避免 `whatever` 命中 `er`） |
| 图例说「蛋白=橙色」，图里蛋白是蓝色 | 填充编码覆盖了类型色，图例却仍按类型色画色块 | 给 fill 编码时，实体行改用**空心轮廓**，并加一行「轮廓=类型、填充=log2FC」 |
| 反馈环标签「NFKBIA-mediated」被页边裁掉 | 标签取折线中点，而环路中点落在右侧廊道 | 廊道/回边标签改取 0.22 处 + 画布内夹紧 |
| `drawio_source` 绑成了 `figure.svg`、`export_pdf` 绑成了检查列表 | 合同字段按表序取第一个关键词，`source`/`export` 这类泛词抢先 | 改为**最长关键词优先**，并删掉裸 `source`/`export` 两个泛词 |
| 图例字段传着传着丢了（P 徽标、虚线样式不见） | `_layout_legend` 只挑了 `kind/label/color` 三个键 | 改为 `dict(it, x=…, y=…)` 全量透传 |
| 复合物永远「溯源失败」 | 整串 `NFKB1:RELA` 在原文里不连续 | 按 `:` 与 `/` 拆成员逐个核对 |
| `IL6` 被判成编造 | 原文写 `IL-6` | 溯源加去分隔符紧匹配（仅用于存在性核对） |
| 抑制箭头「方向画反」被误判 | 胞质抑制子指向膜受体是常规画法 | 有向性只约束**前向流**；朝上游的抑制单列 `inhibition_direction_reviewed` 待确认 |

## 4. 如何复现

```bash
python3 resources/selftest.py            # 19 项
python3 resources/selftest.py --keep     # 保留临时目录逐项检查
PYTHONPATH=<一个把 matplotlib 屏蔽掉的目录> python3 resources/selftest.py   # 兜底路径
```
