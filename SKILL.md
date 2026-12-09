---
name: sci-pathway-compiler
description: Source-bound biological mechanism and pathway figure compiler. Use whenever a task supplies biological material (paper text, PDF, table) and asks for a mechanism diagram or pathway figure - receptor-to-nucleus signalling, gene regulation, drug action, compartment/transmembrane layout, activation vs inhibition arrows, or a style/label edit of an existing one - with an editable SVG plus draw.io source and print-ready PDF/PNG. Every box is a typed entity (gene, protein, complex, receptor, ligand, organelle) and every line is a typed relation (activation, inhibition, binding, phosphorylation, ubiquitination, translocation, feedback) traced to the sentence it came from. Triggers 机制图, 通路图, 信号通路, 生物机制图, 调控网络, 细胞区室, 跨膜受体, 激活/抑制箭头, 图例编码, mechanism diagram, pathway diagram, signalling figure, editable figure.
---

# 生物机制图 / 通路图编译器

把「机制材料 → 实体与关系 → 可编辑矢量图 → 合规导出件」做成一条确定性流水线。模型只做一件需要判断的事：**从材料里认出实体、关系、区室和证据强度，写成一份 `pathway_spec.json`**；布局、字形、图例、导出、核验全部由脚本完成，同一份规格每次渲染结果一致。

产出恒定：`figure.svg`（文字仍是 `<text>`，可在 Illustrator/Inkscape 改字改色）、`figure.drawio`（mxGraph 文档，每个实体是可拖动的顶点、每条关系是带 source/target 的真连接线）、`figure.pdf`（TrueType 子集嵌入，文字可选中）、`figure.png`（按声明 dpi），另加 `NODES.csv`、`EDGES.csv`、`EVIDENCE.md`、`REPORT.md`、`result.json`。

## 何时用

- 给一段机制描述、一篇论文的图 3 正文、或一张通路表，要求画「XX 信号通路 / 机制图 / 调控网络图」。
- 要求区分激活与抑制、标出跨膜受体、按细胞外→膜→胞质→核分层、给出图例与数据编码。
- 已有图稿要改：改标签、改关系类型、改区室、换配色或尺寸——改 `pathway_spec.json` 后重跑，溯源不丢。
- 要求「每个框和每条箭头都能回到材料原句」「交付可编辑源文件」。

不适用：统计检验与 p 值、实验流程与方案设计、论文正文写作、无数据的装饰插画。

## 三条命令

```bash
SKILL_DIR="/skills/weekly-skill"
[ -f "$SKILL_DIR/resources/render.py" ] || SKILL_DIR="$(cd "$(dirname "$(find /skills /app -maxdepth 5 -name render.py 2>/dev/null | head -1)")/.." && pwd)"
S="$SKILL_DIR/resources"

# 1. 读真实输入：产出 work/inputs.json、work/materials.json、work/CANDIDATES.json、work/TASK_PLAN.md
python3 "$S/scan_inputs.py" --input /input --work /app/work

# 2. 写 /app/work/pathway_spec.json，然后渲染 + 自检（退出码 0 全过 / 2 有阻断 / 3 画不出）
python3 "$S/render.py" --spec /app/work/pathway_spec.json --out /app/output \
        --work /app/work --materials /app/work/materials.json --input /input

# 3. 绑定官方合同字段，写 result.json / REPORT.md / EVIDENCE.md / NODES.csv / EDGES.csv
python3 "$S/finalize.py" --case /input/case.json --output /app/output --work /app/work

# 反查（可选）：从图面元素找回材料原句
python3 "$S/traced.py" --work /app/work --element node:egfr
```

## Step 1：先读 `work/CANDIDATES.json` 与 `work/TASK_PLAN.md`

`scan_inputs.py` 已经把材料读成四类候选，**照抄，不要重拼**：

| 文件 | 内容 |
|---|---|
| `CANDIDATES.json` | `symbols`（符号候选：出现次数 + 原句）、`relations`（关系动词命中：动词 + 原句）、`places`（区室词）、`hedges`（可能/推测/尚未） |
| `TASK_PLAN.md` | 上面四类的人读版 + 合同字段清单 + 文件清单 |
| `materials.json` | 全文，供渲染时做逐字溯源 |

符号写成材料里的样子（`IL-6` 还是 `IL6`、`NF-κB` 还是 `NF-kB`）：脚本按去分隔符的紧匹配核对，但人的核对仍以原样为准。

## Step 2：写 `pathway_spec.json`

最小骨架（一条跨膜受体通路）：

```json
{
  "figure_type": "mechanism",
  "species": "human",
  "width_mm": 170,
  "title": "EGFR-MAPK signalling",
  "groups": [
    {"id": "ecs",  "label": "Extracellular", "order": 1},
    {"id": "pm",   "label": "Plasma membrane", "compartment": "membrane"},
    {"id": "cyto", "label": "Cytoplasm"},
    {"id": "nuc",  "label": "Nucleus"}
  ],
  "nodes": [
    {"id": "egf",  "label": "EGF",    "kind": "ligand",   "group": "ecs",
     "source": {"file": "material.md", "locator": "para 1", "quote": "EGF binds EGFR"}},
    {"id": "egfr", "label": "EGFR",   "kind": "receptor", "group": "pm",
     "source": {"file": "material.md", "locator": "para 1", "quote": "EGFR on the plasma membrane"}},
    {"id": "kras", "label": "KRAS",   "kind": "protein",  "group": "cyto",
     "source": {"file": "material.md", "locator": "para 1", "quote": "activates KRAS"}},
    {"id": "myc",  "label": "MYC",    "kind": "gene",     "group": "nuc",
     "source": {"file": "material.md", "locator": "para 2", "quote": "transcription of MYC"}}
  ],
  "edges": [
    {"from": "egf",  "to": "egfr", "type": "binding", "evidence": "strong",
     "source": {"file": "material.md", "locator": "para 1", "quote": "EGF binds EGFR"}},
    {"from": "egfr", "to": "kras", "type": "activation",
     "source": {"file": "material.md", "locator": "para 1", "quote": "activates KRAS"}},
    {"from": "kras", "to": "myc",  "type": "phosphorylation", "evidence": "putative",
     "source": {"file": "material.md", "locator": "para 2", "quote": "may phosphorylate MYC"}}
  ]
}
```

### 实体（`nodes[]`）

| `kind` | 画成 | 命名约定 |
|---|---|---|
| `gene` / `rna` / `mirna` | 圆角框，**斜体** | 人全大写（TP53）、小鼠首字母大写（Tp53）、斑马鱼全小写（tp53） |
| `protein` | 圆角框，正体 | 蛋白符号大写（TP53 蛋白），全小写会被判为基因/蛋白混用 |
| `complex` | 圆角框，正体 | 冒号写成员：`NFKB1:RELA`；成员逐个核对是否在材料里 |
| `receptor` / `channel` / `transporter` | 六边形，可跨膜 | 必须放在膜区室，否则被判「可溶蛋白」 |
| `ligand` / `stimulus` / `metabolite` / `drug` | 椭圆/方框 | 多在细胞外或胞质 |
| `cell_type` / `organelle` | 椭圆/圆角 | — |
| `process` / `phenotype` | 圆角 | 表型、过程 |
| `entity` | 圆角 | 类型不明时的兜底（会提示补 `kind`） |
| `note` / `data` | 便签 / 柱体 | 注释、测量 |

家族写法 `AKT1/2/3` 保留斜杠，脚本展开成成员做核对。

### 关系（`edges[]`）

| `type` | 字形 | 语义 |
|---|---|---|
| `activation` / `transcription` / `translation` | → 箭头 | 促进、激活、转录、翻译 |
| `inhibition` / `degradation` | ⊣ T 形端 | 抑制、阻断、降解 |
| `binding` / `association` | —● 端点圆点 | 结合/互作，不做方向断言 |
| `phosphorylation` / `ubiquitination` / `methylation` / `acetylation` / `cleavage` | → 箭头 + 徽标 P / Ub / Me / Ac / ✂ | 翻译后修饰 |
| `modification`（未指明种类） | → 箭头 + 徽标 | 泛化修饰 |
| `translocation` / `secretion` / `indirect` | 虚箭头 | 转位、分泌、间接推断 |
| `feedback` | 回环（右侧廊道） | 反馈环，允许指向上游 |
| `sequence` / `flow` / `yes` / `no` | 箭头 / T 形 | 流程步骤与分支 |

`evidence` 取 `strong`（默认）/ `moderate` / `weak` / `putative` / `unknown`。**推测与未定必须用 `putative`/`unknown`**：图上自动变虚线并进图例，画成实线会被 `unsettled_not_solid` 列为问题。

### 区室（`groups[]`）

`compartment` 可写 `membrane` / `cytoplasm` / `nucleus` / `extracellular` / `mitochondria` / `er` / `golgi` / `lysosome`，也认 `pm`、`Plasma membrane`、`细胞膜`、`细胞核` 等写法。写 `membrane`（或名字带 membrane/膜）的区室画成双分子层，跨膜蛋白会画出跨界轮廓。`order` 决定上下叠放次序；不给则按规范顺序（细胞外 1 → 膜 2 → 胞质 3 → 核 4）。

### 数据编码（可选 `encoding`）

```json
"encoding": {"fill": {"field": "log2FC", "unit": "log2",
                       "values": {"kras": 1.8, "myc": -0.9}}}
```

`fill`（填充色）、`width`（线宽，键写 `from->to` 或 `from`）、`size`（框高）。给了 fill 时，实体类型改用**轮廓色**区分，图例自动加一行「轮廓=类型、填充=log2FC」并给出 min–max 色阶——不会出现「图例说蛋白是橙色、图里蛋白是蓝色」的自相矛盾。

## 三条硬规则

1. **实体必须能回到材料**：`label` 照抄 `CANDIDATES.json` 里的符号；材料里没有的实体会被 `entities_grounded` 拦下。复合物按成员逐个核对，全部成员都在材料里才算过。
2. **关系类型来自动词，不是感觉**：材料写「抑制/阻断/负反馈」只能画 `inhibition`，写「磷酸化/泛素化」只能画带徽标的修饰箭头；`from` 是**施加作用的一方**（A20 抑制 TRAF2 → `from: A20, to: TRAF2`）。动词拿不准时用 `indirect` + `evidence: putative`，不要硬猜成激活。
3. **方向和区室要自洽**：激活/转录这类有向关系必须从上游区室指向下游区室（否则 `direction_consistent` 阻断）；抑制允许朝上游（抑制性反馈），但会列为待确认项；跨膜蛋白必须在膜区室。

## 检查项

阻断项（退出码 2 表示有未过项）：

| 组 | 阻断项 | 典型修法 |
|---|---|---|
| 语义 | `entities_grounded` `numbers_grounded` `gene_symbol_case` `receptor_on_membrane` `direction_consistent` `legend_covers_languages` `legend_matches_draw` | 改为材料原文 / 补 `species` / 把受体放回膜区室 / 把箭头指对 / 补齐图例 |
| 几何 | `no_node_overlap` `text_fits` `in_canvas` `edges_clear_nodes` `edge_labels_clear_nodes` | 缩短标签、加 `width_mm`、减少同层实体 |
| 导出 | `svg_text_editable` `svg_valid` `svg_relations_traceable` `pdf_valid` `pdf_fonts_embedded` `png_valid` `drawio_valid` `drawio_complete` | 多为环境缺 matplotlib，见下方兜底 |

提示项（写进 `uncertainty`，不阻断）：`entity_kinds_declared`、`protein_symbol_case`、`gene_italic_declared`、`inhibition_direction_reviewed`、`unsettled_not_solid`、`relations_typed`、`sources_declared`、`source_quotes_found`、`svg_gene_italic`、`encoding_*_coverage`、`feedback_declared`、`layout_crossings`。

溯源是逐字的：每条 `quote` 都拿回材料里做子串核对（含 NF-κB/NF-kB、IL-6/IL6 等写法变体），编造的引文会原样列在 `checks.json` 里。

## 改图 / 改材料后重绘

- 改样式、配色、区室、关系类型：只改 `pathway_spec.json`，重跑第 2、3 步；`NODES.csv`/`EDGES.csv` 的溯源列不变。
- 材料更新：用新文本覆盖同名文件重跑，候选清单与图例跟着变。
- 留修改记录：把上一版规格存成 `work/pathway_spec.prev.json`，`finalize.py` 会把差异写进 `result.json.change_record` 与 `REPORT.md`。

## 环境与兜底

| 情况 | 行为 |
|---|---|
| 有 matplotlib | 全格式：SVG + draw.io + PDF + PNG |
| 没有 matplotlib | 自动切到零依赖 SVG 渲染器，仍出 SVG + draw.io；`export_pdf`/`export_png` 在 `result.json` 里**如实标为未落实**，`status=partial`。绝不假装出过 PDF |
| 没有 fontTools | 按家族名选字体，`provenance.font.verified=false` 写入 `uncertainty` |
| 中文标签 | 用 fontTools 逐字验证字形覆盖后再用；无覆盖时在 `uncertainty` 说明可能出方框 |
| 缺列 / 类型写错 / 空规格 / 材料缺失 | 退出码 3，不生成空图，`checks.json` 指出具体字段 |

**预算纪律**：`render.py` 一次约 2–4 秒。改一轮就重跑，最多修两轮；剩余问题写进 `uncertainty` 后交付。

## 交付清单

- `figure.svg`（`<text>` 文字、`layer-*` 图层、每个实体/关系带 id 与 `data-relation`）
- `figure.drawio`（mxGraph：实体是顶点、关系是连接线，可在 diagrams.net 继续编辑）
- `figure.pdf` / `figure.png`（字体嵌入、dpi 与声明一致）
- `NODES.csv` / `EDGES.csv`（实体与关系表，含 `source_file`/`locator`/`quote`）
- `EVIDENCE.md`（元素→原句对照）、`REPORT.md`（面板/关系/阻断项/限制）
- `result.json`（`case_id`、合同字段、`status`、`uncertainty`、`change_record`）

## 兜底 result.json（材料不可读时）

```json
{"case_id": "<case_id>", "status": "unable",
 "status_reason": "输入材料里读不到机制描述，未生成图件",
 "unresolved_contract_fields": ["editable_source", "export_pdf", "export_png"],
 "uncertainty": ["需要可读的机制材料；不得凭空编造实体或关系"]}
```
