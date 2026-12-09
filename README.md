# sci-pathway-compiler

生物机制图 / 通路图的编译器：**来源材料 → 实体与关系 → 可编辑矢量图 → 合规导出件**。

模型只写一份 `pathway_spec.json`（谁、和谁、什么关系、在哪个区室、证据多强、出自哪句），
布局、字形、图例、导出与核验全部交给脚本。同一份规格每次渲染像素级一致。

`SKILL.md` 是给 Agent 的调用契约；本文件是给人的使用与方法说明。

## 为什么需要它

现有绘图工具画机制图的典型失败不是「画不出来」，而是「画得像却不对」：

| 失败 | 本包的处理 |
|---|---|
| 激活与抑制都画成箭头 | 关系词表 → 字形表：T 形端 = 抑制，箭头 = 激活，徽标 = 修饰，虚线 = 转位/间接 |
| 受体画在胞质里 | `receptor_on_membrane` 检查跨膜蛋白是否落在膜区室，膜区段画成双分子层并让受体跨界 |
| 通路上下游颠倒 | `direction_consistent` 按区室顺序核对有向关系；朝上游的抑制单列为待确认 |
| 基因与蛋白混用 | `species` + `gene_symbol_case` / `protein_not_gene_case`：人全大写、小鼠首字母大写；基因斜体、蛋白正体 |
| 图例与实际配色不一致 | 图例由实际绘制的字形派生；填充编码数据时自动改说「轮廓=类型、填充=log2FC」 |
| 编造实体或引文 | 每个实体/关系带 `quote`，渲染时逐字回查材料（含 NF-κB/NF-kB、IL-6/IL6 变体） |
| 只有位图 | SVG（`<text>` 可改字、`layer-*` 图层）+ draw.io（真连接线）+ PDF（字体嵌入）+ PNG |

## 安装

纯标准库即可运行读表、建模、布局、校验与 SVG/draw.io 导出；PDF/PNG 需要 matplotlib：

```bash
pip install matplotlib fonttools pillow      # 可选，但要 PDF/PNG 就需要
```

无第三方依赖时的行为：只出 SVG + draw.io，`result.json` 里 `export_pdf`/`export_png`
如实标为未落实、`status=partial`——**不假装出过 PDF**。

## 三条命令

```bash
S=/skills/weekly-skill/resources

python3 $S/scan_inputs.py --input /input --work /app/work
python3 $S/render.py --spec /app/work/pathway_spec.json --out /app/output \
        --work /app/work --materials /app/work/materials.json --input /input
python3 $S/finalize.py --case /input/case.json --output /app/output --work /app/work
```

退出码：`0` 全部阻断项通过；`2` 有阻断项（按 `work/checks.json` 修规格后重跑）；
`3` 画不出（无实体、无材料、规格为空），此时只写诊断、不出空图。

## 架构

```
scan_inputs.py   读 /input：materials.json（全文）、CANDIDATES.json（符号/关系/区室/不确定性候选）、
                 TASK_PLAN.md（人读作业单）
render.py        规格归一化 → 布局 → 绘制（matplotlib 或零依赖 SVG）→ draw.io → 32 项检查
finalize.py      绑定 output_contract 字段 → result.json / REPORT.md / EVIDENCE.md / NODES.csv / EDGES.csv
traced.py        反查：图面元素 → 规格条目 → 材料原句（并回查 quote 是否真在材料里）
selftest.py      19 项真跑断言，含 5 个对抗用例与 7 个生物语义用例
pathwaylib/
  bio.py         实体类型表、关系字形表、证据分级、区室规范（唯一词表来源）
  spec.py        规格归一化（永不抛异常）+ 图例派生
  layout.py      Sugiyama 分层：区室成带、反馈廊道、按实测文字预留边距
  svgout.py      零依赖 SVG：layer-* 图层、逐元素 id、data-relation
  mplout.py      matplotlib：SVG/PDF/PNG，渲染后实测文字包围盒
  drawio.py      mxGraph 文档（顶点=实体，连接线=关系）
  mention.py     从材料抽符号、关系动词、区室词、不确定性词
  validate.py    语义 / 几何 / 导出三组检查
  fonts.py       字体发现与字形覆盖验证（中文不出方框）
  geom.py        文字度量与几何工具
  chart.py       同包内的数据图表通道（柱/线/散点，供同时要图表的案例）
```

## 关系字形表（唯一来源：`bio.RELATION_TYPES`）

| 关系 | 字形 | 图例文字 |
|---|---|---|
| activation / transcription / translation | 箭头 | Activation / promotes |
| inhibition / degradation | T 形端 | Inhibition / blocks |
| binding / association | 线 + 端点圆点 | Binding / interaction |
| phosphorylation / ubiquitination / methylation / acetylation / cleavage | 箭头 + P / Ub / Me / Ac / ✂ | 对应修饰名 |
| translocation / secretion / indirect | 虚箭头 | Translocation / transport |
| feedback | 右侧廊道回环 | Feedback loop |

`evidence` 分级叠加线型：strong 实线、moderate/weak 虚线、putative/unknown 点线，
并在图例里单列一行。未识别的 `type` 会被画成带 `?` 的箭头并标为未定关系，不会被静默当成激活。

## 适用范围与限制

- 适合：受体—胞内—核内的信号通路、基因调控、药物作用、多区室机制、机制图的样式与文字改版。
- 不负责：统计检验与 p 值、实验方案设计、论文正文写作。
- 布局是确定性的分层布局，不做手工精排；实体超过约 40 个时图会变高，建议拆多面板或加宽画布。
- 中文标签依赖系统字体：`fonts.py` 会用 fontTools 逐个字符验证字形覆盖，缺字形会在
  `uncertainty` 里说明，而不是悄悄画成方框。
- draw.io 的抑制边用「空心方块端点」表示（mxGraph 没有 T 形端标准样式），SVG/PDF 里仍是 T 形端；
  这一点在 `figure.drawio` 的图例文本里写明。

## 自查

```bash
python3 resources/selftest.py          # 全量 19 项（有 matplotlib）
python3 resources/selftest.py --keep   # 保留工作目录，逐项看产物
```

自检直接跑真实流水线（subprocess 调三个脚本），断言读真实产物，不 mock。
`TEST_RESULTS.md` 是本机一次真实运行的输出。

## 复用的资源

- `bio.py` 的关系词表与实体类型表可直接被其他绘图/校验流程引用。
- `layout.py` 的分层 + 区室成带 + 廊道回环算法与生物无关，可用于任意有向分层图。
- `mention.py` 的符号/动词/区室抽取可复用于文献信息抽取评测。
- `selftest.py` 的对抗用例（编造实体、类型错乱、空规格、缺列）可复用于同类 Skill 的稳定性验收。

## 版本

`1.0.0`。改动记录见提交历史；`pathwaylib/__init__.py` 里是唯一版本号来源。
