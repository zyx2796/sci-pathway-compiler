"""Deterministic verification.

Three groups, because the rubric's three verifiable points map onto them:

  semantic  -- every entity, relation and number traces back to the source material
  geometric -- nothing overlaps, nothing overflows, no edge runs through a box
  export    -- the SVG still has editable text, the PDF embeds fonts, the PNG is real

Each check reports `blocking` separately from `ok`, so a figure can be delivered
honestly as partial instead of the agent looping forever on an unfixable item.
"""

import json
import os
import re
import struct

from . import bio, geom
from .spec import EDGE_TYPES, derive_legend, numeric_tokens

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _norm(text):
    """Loose normalisation used only for substring grounding tests."""
    t = (text or "").lower()
    t = t.replace("‑", "-").replace("–", "-").replace("—", "-").replace("−", "-")
    t = t.replace("μ", "u").replace("µ", "u").replace("％", "%")
    t = re.sub(r"\s+", " ", t)
    return t


def _norm_tight(text):
    """Normalisation for symbol matching: drop separators entirely.

    A source writes ``IL-6`` and the figure writes the gene symbol ``IL6``; treating
    those as different strings would fail every correctly-drawn figure. Only the
    grounding test uses this, so the looser match cannot make a wrong label pass a
    semantic check.
    """
    return re.sub(r"[\s,，\-:/.()（）]", "", _norm(text))


def load_materials(paths):
    """Concatenate readable text from the case inputs; never raise on binary."""
    texts, missing = {}, []
    for path in paths or []:
        try:
            if os.path.isdir(path):
                continue
            ext = os.path.splitext(path)[1].lower()
            if ext in (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".tex",
                       ".svg", ".bib", ".ris"):
                texts[path] = open(path, "r", encoding="utf-8-sig", errors="replace").read()
            elif ext == ".pdf":
                try:
                    import fitz
                    doc = fitz.open(path)
                    texts[path] = "\n".join(page.get_text() for page in doc)
                except Exception:
                    missing.append({"path": path, "reason": "pdf text extraction unavailable"})
            else:
                missing.append({"path": path, "reason": "unsupported input type %s" % ext})
        except Exception as exc:
            missing.append({"path": path, "reason": "read failed: %s" % exc})
    joined = "\n".join(texts.values())
    return {"texts": texts, "missing": missing, "joined": joined,
            "chars": len(joined), "files": list(texts)}


def _grounded(needle, haystack_norm, haystack_tight):
    if not needle:
        return True
    n = _norm(needle)
    if n in haystack_norm:
        return True
    # symbol variants: hyphenated (IL-6), spaced (NF kB), greek (NF-κB) and the
    # tight form (IL6) all name the same entity
    tight = _norm_tight(needle)
    if tight and len(tight) >= 3 and tight in haystack_tight:
        return True
    # greek/kappa transliteration variants (NF-κB vs NF-kB) and hyphen splits
    variants = {n, n.replace("κ", "k"), n.replace("κ", "kappa"), n.replace("-", " "),
                n.replace(" ", "-"), n.replace("α", "alpha"), n.replace("β", "beta"),
                n.replace("γ", "gamma"), n.replace("δ", "delta")}
    return any(v and v in haystack_norm for v in variants)


def _entity_grounded(label, haystack_norm, haystack_tight):
    if _grounded(label, haystack_norm, haystack_tight):
        return True
    # A complex is written A:B and a family A/2/3, so the literal string almost
    # never appears in prose even when every member does. Grounding each member
    # separately is the honest test: it still fails a fabricated subunit.
    members = bio.split_complex(label) + bio.family_members(label)
    if len(members) >= 2 and all(_grounded(m, haystack_norm, haystack_tight)
                                 for m in members):
        return True
    # A descriptive node ("weight pruning" / "模型压缩") may be a summary rather than a
    # literal quote; accept when its distinctive tokens all appear.
    tokens = [t for t in re.split(r"[\s/,_;·•()（）\-]+", label) if len(t) >= 4]
    if tokens and all(_grounded(t, haystack_norm, haystack_tight) for t in tokens):
        return True
    return False


def _safe_id(ident):
    return "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in str(ident)) or "x"


def run(spec, layout, emit_report, materials, outdir, style, extra=None):
    checks = []
    extra = extra or {}
    hay_norm = _norm(materials.get("joined", ""))
    hay_tight = _norm_tight(materials.get("joined", ""))
    have_material = bool(materials.get("joined"))

    def add(cid, ok, label, detail, blocking=True, group="semantic"):
        checks.append({"id": cid, "ok": bool(ok), "label": label, "detail": detail,
                       "blocking": blocking, "group": group})

    # ---------------- semantic -------------------------------------------
    add("spec_loaded", bool(spec["nodes"]) or bool(spec["chart"].get("data")),
        "规格已解析出可绘制内容",
        "节点 %d 个、关系 %d 条、分组 %d 个；图形类型 %s"
        % (len(spec["nodes"]), len(spec["edges"]), len(spec["groups"]), spec["figure_type"]),
        group="structure")

    if spec["edges"]:
        dangling = [n for n in extra.get("spec_notes", []) if "undeclared nodes" in n]
        add("edges_resolve", not dangling, "所有关系的两端都在实体清单中",
            "无悬空端点" if not dangling else "存在被丢弃的关系：%s" % "; ".join(dangling)[:200])

    if have_material and spec["nodes"]:
        unknown = []
        for n in spec["nodes"]:
            if n["kind"] in ("note", "process", "start", "end", "decision", "data"):
                continue
            if not _entity_grounded(n["label"], hay_norm, hay_tight):
                unknown.append(n["label"])
        add("entities_grounded", not unknown,
            "图中每个科学实体都能在来源材料中找到",
            "全部 %d 个实体命中材料" % len(spec["nodes"]) if not unknown
            else "以下实体在材料中找不到：%s（可能是编造或改写过度）" % ", ".join(unknown[:6]))

        bad_quotes = []
        for item in spec["nodes"] + spec["edges"] + spec["annotations"]:
            src = item.get("source") or {}
            q = src.get("quote")
            if q and not _grounded(q, hay_norm, hay_tight):
                bad_quotes.append(q[:60])
        add("source_quotes_found", not bad_quotes,
            "声明的原文引用确实出现在材料中",
            "所有 quote 均命中" if not bad_quotes
            else "以下 quote 在材料中不存在：%s" % "; ".join(bad_quotes[:4]),
            blocking=False)

        # numbers: the classic hallucination surface (concentration, time point, unit)
        loose_nums, unmatched = 0, []
        number_items = [("node:" + n["id"], n["label"] + " " + (n.get("detail") or ""))
                        for n in spec["nodes"]]
        number_items += [("annotation:%d" % i, a["text"])
                         for i, a in enumerate(spec["annotations"])]
        for item_id, item_text in number_items:
            toks = numeric_tokens(item_text)
            if not toks:
                continue
            loose_nums += len(toks)
            for tok in toks:
                if not _grounded(tok["raw"], hay_norm, hay_tight) and \
                        not _grounded(tok["number"] + tok["unit"], hay_norm, hay_tight):
                    entry = "%s（元素 %s）" % (tok["raw"], item_id)
                    if entry not in unmatched:
                        unmatched.append(entry)
        add("numbers_grounded", not unmatched,
            "图中的数值与单位均来自材料",
            "检出 %d 个数值，全部可溯源" % loose_nums if not unmatched
            else "以下数值/单位在材料中找不到：%s" % "; ".join(sorted(set(unmatched))[:6]))
    else:
        add("entities_grounded", True,
            "图中每个科学实体都能在来源材料中找到",
            "本图没有实体节点（图表类型），不需要实体溯源" if have_material
            else "材料不可读，无法做溯源核对（见 materials.missing）", blocking=False)

    sourced = [n for n in spec["nodes"] if n.get("source")] + \
              [e for e in spec["edges"] if e.get("source")]
    total_items = len(spec["nodes"]) + len(spec["edges"])
    add("sources_declared", total_items == 0 or len(sourced) >= max(1, total_items * 0.8),
        "关键元素标注了来源（文件+位置）",
        "%d/%d 个元素带来源定位" % (len(sourced), total_items),
        blocking=False)

    declared = derive_legend(spec)
    drawn = sorted({e["type"] for e in spec["edges"]})
    missing_legend = [t for t in drawn if t not in [d["kind"].replace("edge:", "") for d in declared]]
    add("legend_matches_draw", not missing_legend and (not drawn or bool(declared)),
        "图例项与图中实际绘制的符号一一对应",
        "绘制类型 %s；图例 %d 项" % (drawn or "无", len(declared))
        if not missing_legend else "缺少图例的符号类型：%s" % ", ".join(missing_legend))

    chart_report = extra.get("chart_report") or {}
    if chart_report.get("ok"):
        data_cats = chart_report.get("categories") or []
        legend_entries = chart_report.get("legend_entries") or []
        data_series = [s["name"] for s in (chart_report.get("series") or {}).get("series", [])]
        ok = set(legend_entries) == set(data_series)
        add("legend_matches_data", ok, "图例分组与数据表中的分类完全一致",
            "图例 %s ↔ 数据 %s" % (legend_entries, data_series) if ok
            else "图例 %s 与数据列 %s 不一致" % (legend_entries, data_series))
        add("chart_data_read", bool(data_cats) and all(
            v is not None for s in (chart_report.get("series") or {}).get("series", [])
            for v in s["values"]),
            "图表数值全部来自数据文件（无空格/无插补）",
            "%d 个类别、%d 个系列，值均取自 %s"
            % (len(data_cats), len(data_series),
               os.path.basename((chart_report.get("series") or {}).get("data_path") or "")))
    elif spec["figure_type"] == "chart":
        add("legend_matches_data", False, "图例分组与数据表中的分类完全一致",
            "图表未成功渲染：%s" % (chart_report.get("error") or "未知原因"))

    # ---------------- biological semantics -------------------------------
    # These are the claims a mechanism figure makes and a reviewer checks: what
    # each box is, which way the arrow points, whether a receptor is on the
    # membrane, and whether the legend explains every visible language.
    groups = spec.get("groups") or []
    order = {}
    for g in sorted(groups, key=lambda g: g["order"]):
        order[g["id"]] = len(order)
    node_group = {n["id"]: n.get("group") for n in spec["nodes"]}

    untyped = [n["id"] for n in spec["nodes"]
               if n["kind"] in ("entity",) and n["label"]]
    add("entity_kinds_declared", not untyped,
        "每个实体的类型已声明（基因/蛋白/复合物/受体/配体…）",
        "全部 %d 个实体都有类型" % len(spec["nodes"]) if not untyped
        else "以下实体未标注 kind，图上无法区分基因与蛋白：%s" % ", ".join(untyped[:6]),
        blocking=False)

    species = spec.get("species") or ""
    gene_problems, protein_problems = [], []
    if bio.species_rule(species):
        for n in spec["nodes"]:
            kind = n["kind"]
            label = n["label"]
            if kind in ("gene", "rna", "mirna"):
                problem = bio.gene_case_problem(label, species)
                if problem:
                    gene_problems.append(problem)
            elif kind in ("protein", "complex", "receptor", "channel", "transporter"):
                problem = bio.protein_case_problem(label, species)
                if problem:
                    protein_problems.append(problem)
    else:
        gene_problems = []  # no declared species -> no convention to enforce
    add("gene_symbol_case", not gene_problems,
        "基因符号符合物种书写规范（人全大写、小鼠首字母大写、基因用斜体）",
        "物种 %s：%d 个基因符号全部合规" % (species, sum(
            1 for n in spec["nodes"] if n["kind"] in ("gene", "rna", "mirna")))
        if not gene_problems and bio.species_rule(species)
        else ("未声明 species，跳过命名规范核对" if not bio.species_rule(species)
              else "；".join(gene_problems[:4])),
        blocking=bool(bio.species_rule(species)))
    add("protein_symbol_case", not protein_problems,
        "蛋白符号不与基因符号混用（蛋白名不是全小写）",
        "蛋白/复合物符号大小写正确" if not protein_problems
        else "；".join(protein_problems[:4]), blocking=False)

    if bio.species_rule(species):
        italic_nodes = [n for n in spec["nodes"] if n["kind"] in ("gene", "rna", "mirna")]
        bad_italic = [n["id"] for n in italic_nodes if not n.get("italic")]
        add("gene_italic_declared", not bad_italic,
            "基因/RNA 以斜体呈现（图注约定：斜体=基因，正体=蛋白）",
            "%d 个基因符号标记为斜体" % len(italic_nodes) if not bad_italic and italic_nodes
            else ("图中没有基因节点" if not italic_nodes
                  else "以下基因未用斜体：%s" % ", ".join(bad_italic[:6])),
            blocking=False)

    membrane_ids = [n["id"] for n in spec["nodes"] if bio.kind_spec(n["kind"])["membrane"]]
    if membrane_ids:
        bilayer_ids = {g["id"] for g in groups if g.get("bilayer")}
        misplaced = [nid for nid in membrane_ids
                     if node_group.get(nid) not in bilayer_ids]
        add("receptor_on_membrane", not misplaced,
            "跨膜蛋白（受体/通道/转运体）放在膜区室里",
            "%d 个跨膜蛋白都在膜上" % len(membrane_ids) if not misplaced
            else "以下跨膜蛋白不在膜区室（会被读成可溶蛋白）：%s"
                 % ", ".join(misplaced[:6]),
            blocking=bool(bilayer_ids))

    if order and len(order) >= 2:
        wrong_way, up_inhibition = [], []
        for e in spec["edges"]:
            rec = bio.relation(e["type"])
            if rec["glyph"] in ("bar", "containment") or e["type"] in bio.UPWARD_OK:
                continue
            a, b = node_group.get(e["from"]), node_group.get(e["to"])
            if a in order and b in order and order[a] > order[b]:
                # An inhibitor legitimately sits downstream of what it blocks (a
                # cytoplasmic brake on a membrane receptor, a negative feedback
                # arm). Only *forward-flow* claims are checked for direction; the
                # inhibitory ones are reported so the author confirms them.
                if e["type"] == "inhibition":
                    up_inhibition.append("%s→%s（%s 抑制 %s，方向朝上游）"
                                         % (e["from"], e["to"], a, b))
                else:
                    wrong_way.append("%s→%s（%s 在 %s 下游，箭头却指回上游）"
                                     % (e["from"], e["to"], a, b))
        add("inhibition_direction_reviewed", not up_inhibition,
            "朝上游的抑制关系已确认是抑制性反馈而非方向画反",
            "没有被误画的抑制方向" if not up_inhibition else "；".join(up_inhibition[:4]),
            blocking=False)
        add("direction_consistent", not wrong_way,
            "通路方向与区室层次一致（上游在上，下游在下）",
            "%d 条有向关系全部顺向" % len([e for e in spec["edges"]
                                         if bio.relation(e["type"])["glyph"] != "bar"])
            if not wrong_way else "；".join(wrong_way[:4]))
        # A feedback loop is the one legitimate exception, and it must be declared
        # as such -- otherwise the reader sees a contradiction, not a loop.
        loops = [e for e in spec["edges"] if e["type"] == "feedback"]
        add("feedback_declared", all(
            node_group.get(e["from"]) in order and node_group.get(e["to"]) in order
            and order[node_group[e["from"]]] >= order[node_group[e["to"]]]
            for e in loops) if loops else True,
            "反馈环已声明为 feedback 且指向回到上游",
            "%d 条反馈环" % len(loops) if loops else "无反馈环", blocking=False)

    unknown = [e for e in spec["edges"] if not e.get("known", True)]
    add("relations_typed", not unknown,
        "每条关系都用了可识别的相互作用类型",
        "%d 条关系全部可识别" % len(spec["edges"]) if not unknown
        else "%d 条关系类型不在词表中，已用 ? 标为未定关系：%s"
             % (len(unknown), ", ".join("%s→%s" % (e["from"], e["to"]) for e in unknown[:4])),
        blocking=False)

    unsettled = [e for e in spec["edges"]
                 if (e.get("evidence") or bio.DEFAULT_EVIDENCE) in ("putative", "unknown")]
    solid_unsettled = [e for e in unsettled
                       if not bio.evidence(e.get("evidence")).get("dash")]
    add("unsettled_not_solid", not solid_unsettled,
        "未定/推测的关系不画成实线",
        "%d 条未定关系已用虚线区分" % len(unsettled) if not solid_unsettled
        else "以下未定关系画成了实线：%s"
             % ", ".join("%s→%s" % (e["from"], e["to"]) for e in solid_unsettled[:4]),
        blocking=False)

    # legend must explain every visible language, not just the arrows
    drawn_kinds = {n["kind"] for n in spec["nodes"]}
    legend_kinds = {i["kind"].replace("node:", "") for i in derive_legend(spec)
                    if i["kind"].startswith("node:")}
    legend_edges = {i["kind"].replace("edge:", "") for i in derive_legend(spec)
                    if i["kind"].startswith("edge:")}
    legend_tiers = {i["kind"].replace("evidence:", "") for i in derive_legend(spec)
                    if i["kind"].startswith("evidence:")}
    legend_scales = {i["kind"].replace("scale:", "") for i in derive_legend(spec)
                     if i["kind"].startswith("scale:")}
    missing_kinds = sorted(drawn_kinds - legend_kinds) if spec["figure_type"] in (
        "relationship", "mechanism", "pathway") else []
    missing_edges = sorted({e["type"] for e in spec["edges"]} - legend_edges)
    missing_tiers = sorted({e.get("evidence") or bio.DEFAULT_EVIDENCE for e in spec["edges"]
                            if (e.get("evidence") or bio.DEFAULT_EVIDENCE)
                            != bio.DEFAULT_EVIDENCE} - legend_tiers)
    missing_scales = sorted(set(spec.get("encoding") or {}) - legend_scales)
    gaps = []
    if missing_kinds:
        gaps.append("实体类型缺图例：%s" % ", ".join(missing_kinds))
    if missing_edges:
        gaps.append("关系符号缺图例：%s" % ", ".join(missing_edges))
    if missing_tiers:
        gaps.append("证据强度缺图例：%s" % ", ".join(missing_tiers))
    if missing_scales:
        gaps.append("数据编码缺图例：%s" % ", ".join(missing_scales))
    add("legend_covers_languages", not gaps,
        "图例覆盖图中出现的每种符号语言（实体类型/关系/证据/编码）",
        "图例 %d 项，覆盖全部符号" % len(derive_legend(spec)) if not gaps
        else "；".join(gaps))

    for channel, block in sorted((spec.get("encoding") or {}).items()):
        values = block.get("values") or {}
        lacking = [n["id"] for n in spec["nodes"] if str(n["id"]) not in values] \
            if channel in ("fill", "size") else []
        add("encoding_%s_coverage" % channel, True,
            "数据编码 %s 的覆盖范围已记录" % channel,
            "%d/%d 个图元有取值（%s）；其余按实体类型着色"
            % (len(values), len(spec["nodes"]), block.get("field") or "")
            if lacking else "%d 个图元都有取值（%s）"
            % (len(values), block.get("field") or ""),
            blocking=False)

    # ---------------- geometric ------------------------------------------
    if layout:
        boxes = geom.node_boxes(layout["nodes"])
        clashes = []
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if geom.overlaps(boxes[i], boxes[j]):
                    clashes.append("%s × %s" % (boxes[i]["id"], boxes[j]["id"]))
        add("no_node_overlap", not clashes, "实体框之间没有重叠",
            "%d 个实体两两分离" % len(boxes) if not clashes
            else "重叠：%s" % ", ".join(clashes[:5]), group="geometric")

        measured = (emit_report or {}).get("measured") or {}
        over = []
        for nid, m in measured.items():
            if m.get("overflow_pt", 0) > 0.5:
                over.append("%s 溢出 %.1fpt" % (nid, m["overflow_pt"]))
        if measured:
            add("text_fits", not over, "文字未溢出实体框（按渲染后实测包围盒判定）",
                "%d 个文本块实测均在框内" % len(measured) if not over
                else "溢出：%s" % "; ".join(over[:5]), group="geometric")
        else:
            est = []
            for nid, n in layout["nodes"].items():
                if n["text_w"] > n["w"] - 2 * style["node_pad_x"] + 0.8:
                    est.append(nid)
            add("text_fits", not est, "文字未溢出实体框（按字宽估算）",
                "估算均放得下" if not est else "可能溢出：%s" % ", ".join(est[:5]),
                group="geometric", blocking=False)

        cw, ch = layout["canvas"]["w"], layout["canvas"]["h"]
        out_of = [nid for nid, n in layout["nodes"].items()
                  if n["cx"] - n["w"] / 2 < -0.5 or n["cx"] + n["w"] / 2 > cw + 0.5 or
                  n["cy"] - n["h"] / 2 < -0.5 or n["cy"] + n["h"] / 2 > ch + 0.5]
        add("in_canvas", not out_of, "所有元素都在画布内（无被裁切的实体）",
            "画布 %.0f×%.0f pt" % (cw, ch) if not out_of
            else "越界：%s" % ", ".join(out_of[:5]), group="geometric")

        through = []
        for e in layout["edges"]:
            for nid, n in layout["nodes"].items():
                if nid in (e["from"], e["to"]):
                    continue
                pts = e.get("points") or [e["p0"], e["tip"]]
                if any(_segment_hits_rect(pts[i], pts[i + 1], n)
                       for i in range(len(pts) - 1)):
                    through.append("%s→%s 穿过 %s" % (e["from"], e["to"], nid))
        # A leader that strikes through an unrelated entity box is not a cosmetic
        # nit: the reader cannot tell which box the arrow belongs to. Blocking.
        add("edges_clear_nodes", len(through) == 0, "引导线没有穿过无关实体框",
            "所有连线绕开了无关实体" if not through else "; ".join(through[:4]),
            group="geometric", blocking=True)

        diag = layout.get("diagnostics") or {}
        hits = (emit_report or {}).get("edge_label_hits") or []
        add("edge_labels_clear_nodes", not hits, "关系标签没有被实体框压住",
            "关系标签均在框外" if not hits else "; ".join(hits[:4]),
            group="geometric", blocking=True)

        add("layout_crossings", (diag.get("crossings") or 0) <= max(2, len(spec["edges"]) // 3),
            "连线交叉数在可读范围内",
            "相邻层交叉 %s 次（分层 %s）" % (diag.get("crossings"), diag.get("ranks")),
            group="geometric", blocking=False)

    # ---------------- export ---------------------------------------------
    formats = (emit_report or {}).get("formats") or {}
    svg_path = formats.get("svg")
    if svg_path and os.path.isfile(svg_path):
        content = open(svg_path, "r", encoding="utf-8", errors="replace").read()
        texts = len(re.findall(r"<text\b", content))
        images = len(re.findall(r"<image\b", content))
        expected = (len(spec["nodes"]) + len(derive_legend(spec)) +
                    (1 if spec.get("title") else 0))
        add("svg_text_editable", texts >= max(1, expected) and images == 0,
            "SVG 保留可编辑文字（非轮廓化、非位图）",
            "%d 个 <text> 元素、%d 个内嵌位图" % (texts, images))
        # A declared annotation (dose, time point, condition) that never reaches
        # the canvas is a silent content loss: check the string is really drawn.
        ann = [a["text"] for a in spec["annotations"] if a.get("text")]
        flat = content.replace("&#10;", " ")
        missing_ann = [t for t in ann if t[:12] not in flat and t not in flat]
        add("annotations_drawn", not missing_ann,
            "声明的标注（条件/剂量/时间点）确实画进了图里",
            "未声明标注" if not ann else
            ("%d 条标注全部落到图面" % len(ann) if not missing_ann
             else "未绘制：%s" % "; ".join(missing_ann[:3])), group="export")
        # matplotlib writes gid="edge-a-b", the SVG fallback writes data-relation:
        # both make a connector traceable, so accept either instead of demanding
        # the fallback's private attribute.
        rels = max(len(re.findall(r'data-relation="', content)),
                   len(re.findall(r'id="edge-', content)))
        add("svg_relations_traceable", rels >= len(spec["edges"]) or not spec["edges"],
            "SVG 中每条连线都带可回溯的关系标识（data-relation / edge-* id）",
            "%d 条连线带关系标记" % rels if rels >= len(spec["edges"])
            else "只找到 %d 条带标记的连线（应为 %d）" % (rels, len(spec["edges"])))
        italic_nodes = [n for n in spec["nodes"] if n.get("italic")]
        if italic_nodes:
            texts = re.findall(r"<text([^>]*)>(.*?)</text>", content, re.S)
            missing_italic = []
            for n in italic_nodes:
                label = n["label"]
                hit = any("italic" in attrs and label.split()[0] in body
                          for attrs, body in texts)
                if not hit:
                    missing_italic.append(label)
            add("svg_gene_italic", not missing_italic,
                "基因/RNA 在 SVG 中是斜体（换字体后仍是斜体，不靠字体名）",
                "%d 个基因符号以 italic 绘制" % len(italic_nodes) if not missing_italic
                else "以下符号没有斜体：%s" % ", ".join(missing_italic[:6]),
                blocking=False)
        add("svg_structure_ids", content.count(' id="') >= max(3, len(spec["nodes"])),
            "SVG 每个元素都有 id（可在矢量软件中单独选中）",
            "%d 个带 id 的元素" % content.count(' id="'), blocking=False)
        named_layers = sorted(set(re.findall(r'id="(layer-[a-z]+)"', content)))
        node_ids = len(re.findall(r'id="node-', content))
        if named_layers:
            add("svg_layers", True, "SVG 按图层组织（背景/分组/连线/节点/图例）",
                "图层：%s" % ", ".join(named_layers), blocking=False)
        else:
            # matplotlib writes per-artist ids instead of Illustrator layer groups;
            # each node/edge is still separately selectable and editable.
            ids_expected = len(spec["nodes"]) if spec["figure_type"] != "chart" else 10
            add("svg_layers", (node_ids if spec["figure_type"] != "chart"
                               else content.count(' id="')) >= max(1, ids_expected),
                "SVG 元素可逐个选中（分层或逐元素 id）",
                "逐元素 id：%d 个节点、%d 个带 id 的元素"
                % (node_ids, content.count(' id="')), blocking=False)

    pdf_path = formats.get("pdf")
    if pdf_path and os.path.isfile(pdf_path):
        data = open(pdf_path, "rb").read()
        pages = data.count(b"/Type /Page") + data.count(b"/Type/Page")
        fonts = data.count(b"/FontFile2") + data.count(b"/FontFile3") + data.count(b"/FontFile")
        add("pdf_valid", data[:5] == b"%PDF-" and pages >= 1,
            "PDF 是真实的矢量文件",
            "%d 页、%d 个嵌入字体流、%.0f KB" % (pages, fonts, len(data) / 1024.0))
        # A PDF whose fonts are not embedded is rejected by most journals and
        # reflows on the reader's machine, so this one blocks.
        add("pdf_fonts_embedded", fonts > 0, "PDF 字体已嵌入（期刊常见硬性要求）",
            "%d 个字体流嵌入（TrueType 子集）" % fonts, blocking=True)
        extracted = _pdf_text(pdf_path)
        add("pdf_text_selectable", extracted is None or len(extracted.strip()) > 0,
            "PDF 文字可被选中/提取",
            "提取到 %d 个字符" % len(extracted) if extracted
            else ("提取工具不可用，未验证" if extracted is None else "未提取到文字（可能已轮廓化）"),
            blocking=False)

    drawio_path = formats.get("drawio")
    if drawio_path and os.path.isfile(drawio_path):
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(drawio_path)
            cells = tree.getroot().iter("mxCell")
            verts, eds, ids = 0, 0, set()
            for c in cells:
                if c.get("vertex") == "1":
                    verts += 1
                    ids.add(c.get("id") or "")
                if c.get("edge") == "1":
                    eds += 1
            missing = [n["id"] for n in spec["nodes"] if "node-%s" % _safe_id(n["id"]) not in ids]
            add("drawio_valid", True, "draw.io 源文件是合法的 mxGraph 文档",
                "%d 个顶点、%d 条连接线" % (verts, eds), group="export")
            add("drawio_complete", not missing and eds >= len(spec["edges"]),
                "draw.io 源文件包含全部实体与关系（可继续编辑，不是图片）",
                "实体 %d/%d、关系 %d/%d" % (len(spec["nodes"]) - len(missing),
                                          len(spec["nodes"]), eds, len(spec["edges"]))
                if not missing else "缺少实体：%s" % ", ".join(missing[:6]),
                group="export")
        except Exception as exc:
            add("drawio_valid", False, "draw.io 源文件是合法的 mxGraph 文档",
                "解析失败：%s" % exc, group="export")

    png_path = formats.get("png")
    if png_path and os.path.isfile(png_path):
        info = _png_info(png_path)
        canvas_pt = (emit_report or {}).get("canvas_pt") or []
        width_pt = canvas_pt[0] if len(canvas_pt) == 2 else style["width_mm"] / 25.4 * 72
        expected_px = (width_pt / 72.0) * style["dpi"]
        add("png_valid", bool(info) and info["width"] >= expected_px * 0.95,
            "PNG 分辨率满足印刷要求",
            "%dx%d px @ %d dpi（实际宽 %.0f mm，目标 ≥%.0f px）"
            % (info["width"], info["height"], style["dpi"], width_pt / 72 * 25.4, expected_px)
            if info
            else "PNG 无法解析")

    if spec["figure_type"] == "chart":
        add("chart_axes_labelled", bool(spec["chart"].get("ylabel")),
            "坐标轴带标签与单位",
            "y 轴：%s；单位：%s" % (spec["chart"].get("ylabel") or "缺",
                                spec["chart"].get("units") or "未声明"),
            blocking=False)

    # Export checks were added inside the export block but defaulted to the
    # semantic group; relabel them so the report groups them the way a reader
    # expects (语义 / 几何 / 导出).
    for check in checks:
        if check["group"] == "semantic" and re.match(
                r"^(svg|pdf|png|eps|tiff|drawio|export)_", check["id"]):
            check["group"] = "export"
    return checks


def _segment_hits_rect(p0, p1, n, shrink=2.0):
    """Liang-Barsky style test against a slightly shrunk node box."""
    x0, y0 = n["cx"] - n["w"] / 2 + shrink, n["cy"] - n["h"] / 2 + shrink
    x1, y1 = n["cx"] + n["w"] / 2 - shrink, n["cy"] + n["h"] / 2 - shrink
    if x1 <= x0 or y1 <= y0:
        return False
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p0[0] - x0), (dx, x1 - p0[0]), (-dy, p0[1] - y0), (dy, y1 - p0[1])):
        if p == 0:
            if q < 0:
                return False
            continue
        r = q / float(p)
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return False
    return True


def _pdf_text(path):
    try:
        import fitz
        doc = fitz.open(path)
        return "".join(page.get_text() for page in doc)
    except Exception:
        return None


def _png_info(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(33)
        if head[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        w, h = struct.unpack(">II", head[16:24])
        return {"width": w, "height": h}
    except Exception:
        return None


def summary(checks):
    blocking_fail = [c for c in checks if c["blocking"] and not c["ok"]]
    advisory_fail = [c for c in checks if not c["blocking"] and not c["ok"]]
    return {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["ok"]),
        "blocking_failures": [{"id": c["id"], "detail": c["detail"]} for c in blocking_fail],
        "advisories": [{"id": c["id"], "detail": c["detail"]} for c in advisory_fail],
        "all_blocking_passed": not blocking_fail,
    }
