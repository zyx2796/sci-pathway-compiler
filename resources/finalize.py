#!/usr/bin/env python3
"""Step 3: bind the official contract to real artifacts and write result.json.

    python3 finalize.py --case /input/case.json --output /app/output --work /app/work

Contract fields are matched semantically (keyword -> actual artifact), never typed
by the model. A field with no honest source stays null / empty and is listed in
`unresolved_contract_fields`, so the delivered status degrades to partial instead
of pretending completeness.
"""

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathwaylib import __version__
from pathwaylib import spec as spec_mod
from pathwaylib import validate as val

SLOT_KEYWORDS = (
    # Deliberately no bare "source" / "export": those two words appear inside
    # other field names ("drawio_source", "export_pdf") and a generic keyword that
    # long outranks the specific one.
    ("editable_source", ("editable_source", "editable", "source_file", "diagram_source",
                         "figure_source", "svg", "original")),
    ("export_pdf", ("pdf", "vector_export")),
    ("export_png", ("png", "raster", "preview", "image", "thumbnail")),
    ("drawio_source", ("drawio", "mxgraph", "diagrams.net", "draw_io")),
    ("spec_json", ("spec", "json", "diagram_spec", "scenegraph", "graph")),
    ("chart_binding", ("chart_data", "data_binding", "chart_source", "dataset", "数据绑定",
                       "数据表", "chart")),
    ("entity_table", ("entity_table", "node_table", "nodes", "node", "entit",
                      "element_table", "elements", "实体")),
    ("relation_table", ("relation", "edge", "connection", "relationship", "关系")),
    ("legend", ("legend", "key", "图例")),
    ("evidence_map", ("evidence", "source_map", "provenance", "traceab", "来源", "证据")),
    ("change_log", ("change", "edit", "modif", "diff", "revision", "修改", "变更")),
    ("export_checks", ("qa_report", "check_report", "export_checks", "qa", "check",
                       "validation", "compliance", "导出")),
    ("uncertainty", ("uncertain", "limitation", "risk", "caveat", "不确定")),
    ("report", ("report", "summary", "readme", "说明", "报告")),
    ("status", ("status", "状态")),
    ("figure", ("figure", "diagram", "artifact", "deliverable", "图")),
)


def sha256(path):
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()
    except Exception:
        return None


def read_json(path, default=None):
    try:
        if path and os.path.isfile(path):
            return json.load(open(path, "r", encoding="utf-8-sig"))
    except Exception:
        pass
    return default if default is not None else {}


def collect_artifacts(outdir, workdir, emit_report):
    formats = (emit_report or {}).get("formats") or {}
    def abspath(p):
        return os.path.abspath(p) if p and os.path.isfile(p) else None
    svg = abspath(formats.get("svg")) or abspath(os.path.join(outdir, "figure.svg"))
    pdf = abspath(formats.get("pdf")) or abspath(os.path.join(outdir, "figure.pdf"))
    png = abspath(formats.get("png")) or abspath(os.path.join(outdir, "figure.png"))
    spec_norm = abspath(os.path.join(workdir, "spec.normalized.json"))
    drawio = abspath(formats.get("drawio")) or abspath(os.path.join(outdir, "figure.drawio"))
    return {"svg": svg, "pdf": pdf, "png": png, "spec": spec_norm, "drawio": drawio}


def build_slots(spec, artifacts, checks, emit_report, materials):
    chart = (emit_report or {}).get("chart") or {}
    series_info = chart.get("series") or {}
    legend = spec_mod.derive_legend(spec)
    if not legend and chart.get("legend_entries"):
        # A chart has no glyph legend: its legend is the set of data series, which
        # is read from the data file rather than asserted.
        legend = [{"kind": "color:%d" % i, "label": name}
                  for i, name in enumerate(chart["legend_entries"])]
    entities = [{"id": n["id"], "label": n["label"], "kind": n["kind"],
                 "shape": n["shape"], "italic": bool(n.get("italic")),
                 "compartment": n["group"],
                 "value": n.get("value"), "source": n["source"]}
                for n in spec["nodes"]]
    relations = [{"from": e["from"], "to": e["to"], "type": e["type"],
                  "glyph": e.get("glyph"), "badge": e.get("badge"),
                  "evidence": e.get("evidence"), "label": e["label"],
                  "source": e["source"]} for e in spec["edges"]]
    evidence = []
    for n in spec["nodes"]:
        src = n.get("source") or {}
        evidence.append({"element": "node:" + n["id"], "text": n["label"],
                         "file": src.get("file"), "locator": src.get("locator"),
                         "quote": src.get("quote"),
                         "status": "traceable" if src.get("file") or src.get("quote")
                         else "unsourced"})
    for e in spec["edges"]:
        src = e.get("source") or {}
        evidence.append({"element": "edge:%s->%s" % (e["from"], e["to"]),
                         "text": "%s %s (%s)" % (e["label"] or e["type"], e["type"],
                                                 e.get("evidence") or "strong"),
                         "evidence": e.get("evidence"),
                         "file": src.get("file"), "locator": src.get("locator"),
                         "quote": src.get("quote"),
                         "status": "traceable" if src.get("file") or src.get("quote")
                         else "unsourced"})
    if series_info.get("ok"):
        data_file = os.path.basename(series_info.get("data_path") or "")
        for s in series_info.get("series", []):
            evidence.append({
                "element": "series:%s" % s["name"], "text": s["name"],
                "file": data_file,
                "locator": "column %s / %s" % (spec["chart"].get("group") or "-",
                                               s["name"]),
                "quote": ", ".join("%s=%s" % (c, v) for c, v in
                                   list(zip(series_info.get("categories", []),
                                            s["values"]))[:6]),
                "status": "traceable" if data_file else "unsourced",
            })
        for cat in series_info.get("categories", []):
            evidence.append({
                "element": "category:%s" % cat, "text": cat, "file": data_file,
                "locator": "column %s" % (spec["chart"].get("x") or "-"),
                "quote": cat, "status": "traceable" if data_file else "unsourced",
            })
    export_checks = [c for c in checks if c.get("group") == "export"]
    uncertainty = list(spec["uncertainty_raw"])
    for adv in val.summary(checks)["advisories"]:
        uncertainty.append("%s：%s" % (adv["id"], adv["detail"]))
    if (emit_report or {}).get("degraded"):
        uncertainty.append("matplotlib 不可用，仅交付 SVG；PDF/PNG 未生成。")
    font = (emit_report or {}).get("font") or {}
    if font.get("status") not in (None, "ok", "matplotlib_default", "ok_env"):
        uncertainty.append("字体：%s" % (font.get("note") or font.get("status")))
    if not materials.get("joined"):
        uncertainty.append("来源材料不可读，实体与数值的溯源核对未能执行。")

    return {
        "editable_source": artifacts["svg"],
        "export_pdf": artifacts["pdf"],
        "export_png": artifacts["png"],
        "drawio_source": artifacts.get("drawio"),
        "spec_json": artifacts["spec"],
        "entity_table": entities,
        "relation_table": relations,
        "legend": legend,
        "evidence_map": evidence,
        "change_log": spec.get("edits") or [{
            "element": "figure", "action": "created", "from": None,
            "to": "首次出图：%d 个实体、%d 条关系" % (len(spec["nodes"]), len(spec["edges"])),
            "reason": "由来源材料首次生成，尚无上一版可比较"},],
        "export_checks": export_checks,
        "uncertainty": uncertainty,
        "report": os.path.join(os.path.dirname(artifacts["spec"] or ""), "REPORT.md"),
        "status": None,
        "figure": artifacts["svg"] or artifacts["png"] or artifacts["pdf"],
        "chart_binding": ({
            "file": os.path.basename(series_info.get("data_path") or ""),
            "x": spec["chart"].get("x"), "y": spec["chart"].get("y"),
            "group": spec["chart"].get("group"), "error": spec["chart"].get("error"),
            "units": spec["chart"].get("units"),
            "categories": series_info.get("categories", []),
            "series": [{"name": s["name"], "values": s["values"],
                        "errors": s["errors"]} for s in series_info.get("series", [])],
            "rows": series_info.get("rows"),
        } if series_info.get("ok") else None),
    }


def match_slot(field):
    """Bind an author-chosen contract field name to one of our slots.

    Longest keyword wins, not the first slot in the table: several contract names
    overlap on purpose (`legend_map`, `source_map`, `diagram_source`), and a
    first-match rule silently binds `source_map` to the editable SVG and
    `legend_map` to the entity table -- the report then swears a file exists that
    never did.
    """
    low = str(field).lower()
    best, best_len = None, 0
    for slot, keys in SLOT_KEYWORDS:
        for key in keys:
            if key in low and len(key) > best_len:
                best, best_len = slot, len(key)
    return best


def coerce(value, type_hint, slot):
    if value is None or value == [] or value == {} or value == "":
        return value
    t = (type_hint or "").lower()
    if t in ("array", "list"):
        return value if isinstance(value, list) else [value]
    if t in ("object", "dict"):
        if isinstance(value, dict):
            return value
        return {"items": value}
    if t in ("string", "str"):
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)
    # no type hint: keep natural shape, but paths stay strings
    return value


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict, tuple)):
        return len(value) == 0
    return False


def write_report(outdir, spec, checks, summary, status, reason, context):
    lines = ["# 生物机制图 / 通路图交付报告", ""]
    lines.append("- 案例：`%s`" % (context.get("case_id") or "未提供"))
    lines.append("- 图形类型：`%s`" % spec["figure_type"])
    lines.append("- 渲染器：`%s`" % (context.get("renderer") or "unknown"))
    lines.append("- 画布：%s pt（约 %.0f × %.0f mm）"
                 % (context.get("canvas_pt"),
                    (context.get("canvas_pt") or [0, 0])[0] / 72 * 25.4,
                    (context.get("canvas_pt") or [0, 0])[1] / 72 * 25.4))
    lines.append("- 状态：**%s** — %s" % (status, reason))
    lines.append("")
    lines.append("## 1. 图稿内容")
    lines.append("")
    lines.append("实体 %d 个、关系 %d 条、区室 %d 个、注释 %d 条%s。"
                 % (len(spec["nodes"]), len(spec["edges"]), len(spec["groups"]),
                    len(spec["annotations"]),
                    "，物种 `%s`" % spec["species"] if spec.get("species") else ""))
    lines.append("")
    kinds = {}
    for n in spec["nodes"]:
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    if kinds:
        lines.append("实体类型：" + "、".join("%s %d" % (k, v) for k, v in sorted(kinds.items())))
        lines.append("")
    if spec["groups"]:
        lines.append("区室（自上而下）：" + " → ".join(
            "%s%s" % (g["label"], "（膜）" if g.get("bilayer") else "")
            for g in sorted(spec["groups"], key=lambda g: g["order"])))
        lines.append("")
    if spec["edges"]:
        counts, tiers = {}, {}
        for e in spec["edges"]:
            counts[e["type"]] = counts.get(e["type"], 0) + 1
            tier = e.get("evidence") or "strong"
            tiers[tier] = tiers.get(tier, 0) + 1
        lines.append("关系类型分布：" + "、".join("%s %d" % (k, v) for k, v in sorted(counts.items())))
        lines.append("")
        lines.append("证据分级：" + "、".join("%s %d" % (k, v) for k, v in sorted(tiers.items()))
                     + "（putative/unknown 在图上为虚线或点线）")
        lines.append("")
    lines.append("## 2. 验收自查（%d 项，通过 %d）" % (summary["total"], summary["passed"]))
    lines.append("")
    lines.append("| 检查项 | 结果 | 阻断 | 说明 |")
    lines.append("|---|---|---|---|")
    for c in checks:
        lines.append("| %s | %s | %s | %s |"
                     % (c["label"], "✅" if c["ok"] else "❌",
                        "是" if c.get("blocking") else "否", c["detail"]))
    lines.append("")
    if summary["blocking_failures"]:
        lines.append("### 未通过的阻断项")
        for f in summary["blocking_failures"]:
            lines.append("- `%s`：%s" % (f["id"], f["detail"]))
        lines.append("")
    if summary["advisories"]:
        lines.append("### 提示项（不阻断交付，已写入 uncertainty）")
        for f in summary["advisories"]:
            lines.append("- `%s`：%s" % (f["id"], f["detail"]))
        lines.append("")
    lines.append("## 3. 交付物")
    lines.append("")
    lines.append("| 文件 | 用途 | 大小 |")
    lines.append("|---|---|---|")
    for name, note in (("figure.svg", "可编辑矢量源文件（文字为 <text>，layer-* 图层）"),
                       ("figure.drawio", "draw.io 源文件（顶点=实体，连接线=关系）"),
                       ("figure.pdf", "印刷导出件（TrueType 子集嵌入，文字可选）"),
                       ("figure.png", "预览位图（按声明 dpi）"),
                       ("NODES.csv", "实体表：类型/区室/来源定位"),
                       ("EDGES.csv", "关系表：类型/字形/证据分级/来源定位"),
                       ("EVIDENCE.md", "元素 → 材料原句对照"),
                       ("spec.normalized.json", "语义规格：实体/关系/来源，可重渲染")):
        path = os.path.join(outdir, name)
        if os.path.isfile(path):
            lines.append("| `%s` | %s | %d B |" % (name, note, os.path.getsize(path)))
    lines.append("")
    lines.append("## 4. 复现方式")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 render.py --spec /app/work/pathway_spec.json --out /app/output \\")
    lines.append("        --work /app/work --materials /app/work/materials.json --input /input")
    lines.append("python3 finalize.py --case /input/case.json --output /app/output --work /app/work")
    lines.append("# 规格副本：" + os.path.join(outdir, "spec.normalized.json"))
    lines.append("```")
    lines.append("")
    if spec.get("edits"):
        lines.append("## 5. 编辑记录")
        lines.append("")
        for ed in spec["edits"]:
            lines.append("- `%s` %s：%s → %s（%s）"
                         % (ed.get("element") or "-", ed.get("action") or "changed",
                            ed.get("from") or "-", ed.get("to") or "-",
                            ed.get("reason") or "无说明"))
        lines.append("")
    with open(os.path.join(outdir, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def write_evidence(outdir, spec):
    lines = ["# 元素来源对照表", "",
             "每个图面元素对应到来源文件与位置。`quote` 为材料原文片段，可直接检索核对。", "",
             "| 元素 | 图中文字 | 来源文件 | 位置 | 原文片段 |", "|---|---|---|---|---|"]
    for n in spec["nodes"]:
        s = n.get("source") or {}
        lines.append("| `node:%s` | %s | %s | %s | %s |"
                     % (n["id"], n["label"], s.get("file") or "—", s.get("locator") or "—",
                        (s.get("quote") or "—")[:60]))
    for e in spec["edges"]:
        s = e.get("source") or {}
        lines.append("| `edge:%s→%s` | %s | %s | %s | %s |"
                     % (e["from"], e["to"], e["label"] or e["type"], s.get("file") or "—",
                        s.get("locator") or "—", (s.get("quote") or "—")[:60]))
    lines.append("")
    missing = [n["id"] for n in spec["nodes"] if not (n.get("source") or {}).get("file")]
    lines.append("未标注来源的实体：%s" % (", ".join(missing) if missing else "无"))
    with open(os.path.join(outdir, "EVIDENCE.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def write_tables(outdir, spec):
    """NODES.csv / EDGES.csv: the reviewer's spreadsheet view of the figure.

    The point of the benchmark is that a reader can go from a box to a line of the
    source, so the two tables are plain CSV with the source locator in their own
    column -- readable without any of our code.
    """
    import csv
    with open(os.path.join(outdir, "NODES.csv"), "w", encoding="utf-8-sig",
              newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["node_id", "label", "kind", "shape", "italic", "compartment",
                    "value", "source_file", "locator", "quote"])
        for n in spec["nodes"]:
            s = n.get("source") or {}
            w.writerow([n["id"], n["label"], n["kind"], n["shape"],
                        "yes" if n.get("italic") else "no", n.get("group") or "",
                        "" if n.get("value") is None else n["value"],
                        s.get("file") or "", s.get("locator") or "", s.get("quote") or ""])
    with open(os.path.join(outdir, "EDGES.csv"), "w", encoding="utf-8-sig",
              newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["from", "to", "relation", "glyph", "badge", "evidence",
                    "label", "source_file", "locator", "quote"])
        for e in spec["edges"]:
            s = e.get("source") or {}
            w.writerow([e["from"], e["to"], e["type"], e.get("glyph") or "",
                        e.get("badge") or "", e.get("evidence") or "strong",
                        e["label"] or "", s.get("file") or "", s.get("locator") or "",
                        s.get("quote") or ""])


def write_manifest(outdir, spec):
    entries = []
    for name in sorted(os.listdir(outdir)):
        path = os.path.join(outdir, name)
        if os.path.isfile(path) and not name.endswith(".json"):
            entries.append({"file": name, "bytes": os.path.getsize(path),
                            "sha256": sha256(path)})
    payload = {"generator": "pathwaylib %s" % __version__, "figure_type": spec["figure_type"],
               "files": entries}
    with open(os.path.join(outdir, "MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default=None)
    ap.add_argument("--note", default=None)
    args = ap.parse_args(argv)

    outdir = os.path.abspath(args.output)
    workdir = os.path.abspath(args.work or outdir)
    os.makedirs(outdir, exist_ok=True)

    case = read_json(args.case, {})
    if not isinstance(case, dict):
        case = {}
    case_id = str(case.get("case_id") or case.get("id") or "")
    contract = case.get("output_contract") or {}
    fields, types = [], {}
    if isinstance(contract, dict):
        if isinstance(contract.get("fields"), list):
            fields = [str(f) for f in contract["fields"]]
        elif isinstance(contract.get("properties"), dict):
            fields = list(contract["properties"].keys())
        else:
            fields = list(contract.keys())
        for name, meta in (contract.get("properties") or {}).items():
            if isinstance(meta, dict):
                types[name] = str(meta.get("type") or "")

    emit_report = read_json(os.path.join(workdir, "emit_report.json"), {})
    checks_doc = read_json(os.path.join(workdir, "checks.json"), {})
    checks = checks_doc.get("checks") or []
    spec, style, notes = spec_mod.normalize(
        read_json(os.path.join(workdir, "spec.normalized.json"), {}), [])
    materials = read_json(os.path.join(workdir, "materials.json"), {})
    if materials and not materials.get("joined") and materials.get("texts"):
        materials["joined"] = "\n".join(materials["texts"].values())

    artifacts = collect_artifacts(outdir, workdir, emit_report)
    if not checks:
        checks = val.run(spec, None, emit_report, materials, outdir, style,
                         extra={"chart_report": (emit_report.get("chart") or {})})
    summary = val.summary(checks)

    slots = build_slots(spec, artifacts, checks, emit_report, materials)

    # ---- status ------------------------------------------------------------
    have_figure = any(artifacts[k] for k in ("svg", "pdf", "png"))
    if not spec["nodes"] and not spec["chart"].get("data"):
        status, reason = "unable", "规格为空：既无实体也无数据绑定，未生成任何图稿"
    elif not have_figure:
        status, reason = "unable", "未能生成任何图稿文件（见 emit_report.json 的 error）"
    elif summary["all_blocking_passed"]:
        status, reason = "complete", "全部阻断性检查通过，源文件与导出件均已生成"
    else:
        status = "partial"
        reason = "未通过：%s" % "；".join(f["id"] for f in summary["blocking_failures"])

    # ---- contract resolution ----------------------------------------------
    resolution, unresolved, empty = [], [], []
    result = {}
    for field in fields:
        slot = match_slot(field)
        if slot == "status":
            value = status
        elif slot is None:
            value = None
        else:
            value = slots.get(slot)
        value = coerce(value, types.get(field), slot)
        if is_empty(value):
            unresolved.append(field)
            if value is not None:
                empty.append(field)
            result[field] = value if value is not None else None
        else:
            result[field] = value
        resolution.append({"field": field, "slot": slot, "filled": not is_empty(value),
                           "type": types.get(field) or None})

    contract_complete = not unresolved
    if have_figure and not contract_complete and status == "complete":
        status = "partial"
        reason = "合同字段未全部落实：%s" % ", ".join(unresolved[:6])

    # ---- result.json -------------------------------------------------------
    result.update({
        "schema_version": "1.0",
        "case_id": case_id,
        "status": status,
        "status_reason": reason + (("（补充：%s）" % args.note) if args.note else ""),
        "task_complete": status == "complete",
        "figure_type": spec["figure_type"],
        "artifacts": {k: v for k, v in artifacts.items() if v},
        "editable_source": artifacts["svg"],
        "exports": {fmt: artifacts[fmt] for fmt in ("pdf", "png") if artifacts[fmt]},
        "spec_path": artifacts["spec"],
        "entity_relation_table": {"entities": slots["entity_table"],
                                  "relations": slots["relation_table"]},
        # Charts carry no entity table: their binding to the data file is exported
        # natively as well, so a reader finds the row/series provenance even when
        # the task contract names that field something else.
        "chart_binding": slots["chart_binding"],
        "legend": slots["legend"],
        "evidence_map": slots["evidence_map"],
        "change_log": slots["change_log"],
        "checks": checks,
        "verification": summary,
        "contract_resolution": resolution,
        "unresolved_contract_fields": unresolved,
        "empty_contract_fields": empty,
        "contract_complete": contract_complete,
        "output_contract_fields": fields,
        "uncertainty": slots["uncertainty"],
        "sources": [{"path": os.path.basename(p), "kind": "artifact"}
                    for p in artifacts.values() if p],
        "provenance": {
            "generator": "pathwaylib",
            "version": __version__,
            "renderer": emit_report.get("renderer"),
            "dpi": style["dpi"],
            "canvas_pt": emit_report.get("canvas_pt") or
            (emit_report.get("chart") or {}).get("canvas_pt"),
            "font": emit_report.get("font"),
            "spec_sha256": sha256(artifacts["spec"]),
            "layout_diagnostics": (emit_report.get("diagnostics") or
                                  (read_json(os.path.join(workdir, "emit_report.json"), {})
                                   .get("diagnostics"))),
            "spec_repairs": notes,
        },
        "coverage": {
            "nodes": len(spec["nodes"]),
            "edges": len(spec["edges"]),
            "sourced_nodes": sum(1 for n in spec["nodes"] if n.get("source")),
            "sourced_edges": sum(1 for e in spec["edges"] if e.get("source")),
        },
    })

    write_report(outdir, spec, checks, summary, status, reason,
                 {"case_id": case_id, "renderer": emit_report.get("renderer"),
                  "canvas_pt": emit_report.get("canvas_pt")})
    write_evidence(outdir, spec)
    write_tables(outdir, spec)
    write_manifest(outdir, spec)
    result["artifacts"]["REPORT.md"] = os.path.join(outdir, "REPORT.md")
    result["artifacts"]["EVIDENCE.md"] = os.path.join(outdir, "EVIDENCE.md")

    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": status, "task_complete": result["task_complete"],
                      "contract_complete": contract_complete,
                      "unresolved_contract_fields": unresolved,
                      "blocking_failures": [f["id"] for f in summary["blocking_failures"]],
                      "result": os.path.join(outdir, "result.json")},
                     ensure_ascii=False, indent=2))
    return 0 if status in ("complete", "partial") else 3


if __name__ == "__main__":
    sys.exit(main())
