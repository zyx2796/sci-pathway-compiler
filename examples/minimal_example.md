# 最小调用示例（示例，不是正式案例结果）

下面这一组输入是**为了说明接口**而手写的最小材料，明确标注为示例；正式案例由平台注入 `/input`。

## 输入

`/input/material.md`（唯一材料，5 句）：

```markdown
# IL-6 诱导的 STAT3 激活

IL-6 与细胞膜上的 IL6R 结合，IL6R 招募 JAK1 并使其磷酸化。
JAK1 磷酸化 STAT3，磷酸化的 STAT3 形成 STAT3:STAT3 二聚体并入核。
入核的 STAT3 促进 SOCS3 的转录；SOCS3 是 JAK1 的抑制因子。
处理条件：20 ng/mL IL-6，30 min。
```

`/input/case.json`：

```json
{"case_id": "example-01",
 "output_contract": {"fields": ["editable_source", "drawio_source", "export_pdf",
                                "export_png", "node_table", "edge_table",
                                "legend_map", "evidence_map", "qa_report"]}}
```

## 调用

```bash
S=/skills/weekly-skill/resources
python3 $S/scan_inputs.py --input /input --work /app/work
# 写下 /app/work/pathway_spec.json（见下）
python3 $S/render.py --spec /app/work/pathway_spec.json --out /app/output \
        --work /app/work --materials /app/work/materials.json --input /input
python3 $S/finalize.py --case /input/case.json --output /app/output --work /app/work
```

`pathway_spec.json`（这是示例，实体与引文都抄自上面那段材料）：

```json
{
  "figure_type": "mechanism", "species": "human", "width_mm": 150,
  "groups": [
    {"id": "ecs", "label": "Extracellular", "order": 1},
    {"id": "pm", "label": "Plasma membrane", "compartment": "membrane"},
    {"id": "cyto", "label": "Cytoplasm"},
    {"id": "nuc", "label": "Nucleus"}
  ],
  "nodes": [
    {"id": "il6", "label": "IL-6", "kind": "ligand", "group": "ecs",
     "source": {"file": "material.md", "locator": "sent 1", "quote": "IL-6 与细胞膜上的 IL6R 结合"}},
    {"id": "il6r", "label": "IL6R", "kind": "receptor", "group": "pm",
     "source": {"file": "material.md", "locator": "sent 1", "quote": "细胞膜上的 IL6R"}},
    {"id": "jak1", "label": "JAK1", "kind": "protein", "group": "cyto",
     "source": {"file": "material.md", "locator": "sent 1", "quote": "招募 JAK1 并使其磷酸化"}},
    {"id": "stat3", "label": "STAT3", "kind": "protein", "group": "cyto",
     "source": {"file": "material.md", "locator": "sent 2", "quote": "JAK1 磷酸化 STAT3"}},
    {"id": "stat3_dim", "label": "STAT3:STAT3", "kind": "complex", "group": "nuc",
     "source": {"file": "material.md", "locator": "sent 2", "quote": "STAT3:STAT3 二聚体并入核"}},
    {"id": "socs3", "label": "SOCS3", "kind": "gene", "group": "nuc",
     "source": {"file": "material.md", "locator": "sent 3", "quote": "促进 SOCS3 的转录"}}
  ],
  "edges": [
    {"from": "il6", "to": "il6r", "type": "binding",
     "source": {"file": "material.md", "locator": "sent 1", "quote": "IL-6 与细胞膜上的 IL6R 结合"}},
    {"from": "il6r", "to": "jak1", "type": "activation",
     "source": {"file": "material.md", "locator": "sent 1", "quote": "IL6R 招募 JAK1"}},
    {"from": "jak1", "to": "stat3", "type": "phosphorylation",
     "source": {"file": "material.md", "locator": "sent 2", "quote": "JAK1 磷酸化 STAT3"}},
    {"from": "stat3", "to": "stat3_dim", "type": "binding", "label": "dimerises",
     "source": {"file": "material.md", "locator": "sent 2", "quote": "形成 STAT3:STAT3 二聚体"}},
    {"from": "stat3_dim", "to": "socs3", "type": "transcription",
     "source": {"file": "material.md", "locator": "sent 3", "quote": "促进 SOCS3 的转录"}},
    {"from": "socs3", "to": "jak1", "type": "inhibition", "evidence": "strong",
     "source": {"file": "material.md", "locator": "sent 3", "quote": "SOCS3 是 JAK1 的抑制因子"}}
  ],
  "annotations": [{"text": "20 ng/mL IL-6, 30 min",
                   "source": {"file": "material.md", "locator": "sent 4", "quote": "20 ng/mL IL-6，30 min"}}]
}
```

## 示意输出（示例）

```
render.py:   status=pass   renderer=matplotlib   canvas 150 mm
checks:      36 项 → 通过 34，阻断 0，提示 2
finalize.py: status=complete  contract_complete=true  unresolved=[]
```

`/app/output` 中：

| 文件 | 说明 |
|---|---|
| `figure.svg` | 6 个实体 + 6 条关系，`<text>` 文字、`layer-compartments/-edges/-nodes/-legend`、`data-relation` 标记 |
| `figure.drawio` | 3 个区室容器 + 6 个顶点 + 6 条连接线，可在 diagrams.net 拖动重连 |
| `figure.pdf` / `figure.png` | 字体嵌入 / 按 dpi 栅格 |
| `NODES.csv` / `EDGES.csv` | 实体与关系表，含 `source_file`/`locator`/`quote` 三列 |
| `result.json` | `case_id=example-01`、9 个合同字段全部落实、`uncertainty` 列出 2 项提示 |

图面要点（示例）：`IL-6` 在细胞外椭圆框 → `IL6R` 六边形跨在双分子层上 → `JAK1`/`STAT3` 在胞质
→ `STAT3:STAT3` 与斜体基因 `SOCS3` 在核内 → `SOCS3` 的抑制箭头以 T 形端回到 `JAK1`，
方向朝上游，因此列为「抑制性反馈待确认」而不是判错。

**这是示例，不是任何正式案例的结果，也不代表平台评分。**
