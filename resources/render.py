#!/usr/bin/env python3
"""Step 2: compile the spec into a real figure and verify it.

    python3 render.py --spec /app/work/diagram_spec.json \
                      --out /app/output \
                      --materials /app/work/materials.json

Writes figure.svg / figure.pdf / figure.png, emit_report.json, checks.json and
spec.normalized.json. Exit code 0 means every blocking check passed; 2 means a
blocking check failed (fix the spec and re-run); 3 means nothing could be drawn.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathwaylib import chart as chart_mod
from pathwaylib import drawio as drawio_mod
from pathwaylib import fonts as fonts_mod
from pathwaylib import layout as layout_mod
from pathwaylib import mplout
from pathwaylib import spec as spec_mod
from pathwaylib import svgout
from pathwaylib import validate as val


def all_text(spec):
    parts = [spec.get("title") or "", spec.get("caption") or ""]
    for n in spec["nodes"]:
        parts.append(n["label"])
        parts.append(n.get("detail") or "")
    for e in spec["edges"]:
        parts.append(e["label"] or "")
    for a in spec["annotations"]:
        parts.append(a["text"])
    for g in spec["groups"]:
        parts.append(g["label"])
    parts.append(spec["chart"].get("ylabel") or "")
    parts.append(spec["chart"].get("xlabel") or "")
    return " ".join(parts)


def resolve_data(spec, base_dirs):
    rel = spec["chart"].get("data")
    if not rel:
        return None
    candidates = [rel] if os.path.isabs(rel) else [os.path.join(b, rel) for b in base_dirs]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default=None, help="where checks/report go; defaults to --out")
    ap.add_argument("--materials", default=None)
    ap.add_argument("--input", default="/input", help="base dir for relative data paths")
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--formats", default="svg,pdf,png")
    ap.add_argument("--only-svg", action="store_true")
    ap.add_argument("--dpi", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    work = args.work or args.out
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    formats = ("svg",) if args.only_svg else tuple(
        f.strip() for f in args.formats.split(",") if f.strip())

    raw = spec_mod.load_soft(args.spec)
    notes = []
    spec, style, notes = spec_mod.normalize(raw, notes)
    if args.dpi:
        style["dpi"] = args.dpi
    if not spec["nodes"] and not spec["chart"].get("data"):
        print(json.dumps({"status": "unable",
                          "reason": "spec has no nodes and no chart data binding",
                          "spec": os.path.abspath(args.spec)}, ensure_ascii=False, indent=2))
        return 3

    with open(os.path.join(work, "spec.normalized.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)

    materials = {"joined": "", "texts": {}, "missing": [], "files": []}
    if args.materials and os.path.isfile(args.materials):
        try:
            payload = json.load(open(args.materials, "r", encoding="utf-8"))
            payload.setdefault("texts", {})
            payload["joined"] = "\n".join(payload["texts"].values()) if payload["texts"] else \
                payload.get("joined", "")
            materials = payload
        except Exception as exc:
            notes.append("materials.json unreadable: %s" % exc)
    elif os.path.isdir(args.input):
        materials = val.load_materials(
            [os.path.join(args.input, f) for f in os.listdir(args.input)
             if os.path.isfile(os.path.join(args.input, f))])

    text = all_text(spec)
    font = fonts_mod.override() or fonts_mod.resolve(text)

    emit_report = {"formats": {}, "renderer": "none"}
    layout = None
    chart_report = {}

    if spec["figure_type"] == "chart":
        data_path = resolve_data(spec, [os.path.dirname(os.path.abspath(args.spec)),
                                        args.input, os.getcwd()])
        if not data_path:
            notes.append("chart data file %r not found; nothing to plot" % spec["chart"].get("data"))
            emit_report["error"] = "chart data not found: %r" % spec["chart"].get("data")
            chart_report = {"ok": False, "error": emit_report["error"]}
        else:
            try:
                chart_report = chart_mod.emit_chart(spec, style, args.out, font, data_path,
                                                    stem=args.stem, formats=formats)
                emit_report.update({k: chart_report.get(k) for k in
                                    ("formats", "renderer", "font", "canvas_pt")})
                emit_report["chart"] = {k: v for k, v in chart_report.items()
                                        if k != "formats"}
            except Exception as exc:
                emit_report["error"] = "chart render failed: %s" % exc
                chart_report = {"ok": False, "error": str(exc)}
                notes.append(emit_report["error"])
    if spec["figure_type"] != "chart" or not chart_report.get("ok"):
        if spec["nodes"]:
            layout = layout_mod.layout(spec, style)
            notes.extend(layout.get("notes") or [])
            emitted = None
            try:
                emitted = mplout.emit(layout, spec, style, args.out, stem=args.stem,
                                      formats=formats, font=font)
            except ImportError:
                notes.append("matplotlib not available; using the dependency-free SVG emitter")
            except Exception as exc:
                notes.append("matplotlib emit failed (%s); falling back to SVG" % exc)
            if emitted is None:
                emitted = svgout.emit(layout, spec, style, args.out, stem=args.stem,
                                      font=font, formats=("svg",))
                emitted["degraded"] = True
            emit_report.update(emitted)
            emit_report["diagnostics"] = layout.get("diagnostics")
            if emitted.get("degraded"):
                emit_report["degraded"] = True
            # The drawio document is a second editable source (real connectors, not
            # a picture), so it is produced even when only SVG was asked for.
            try:
                drep = drawio_mod.emit(layout, spec, style, args.out, stem=args.stem)
                emit_report["formats"].update(drep["formats"])
                emit_report["drawio"] = drep["counts"]
            except Exception as exc:
                notes.append("drawio export failed: %s" % exc)

    emit_report["font"] = dict(emit_report.get("font") or {},
                               status=font.get("status"),
                               note=font.get("note"))
    emit_report["spec_notes"] = notes
    emit_report["measured"] = emit_report.get("measured") or {}
    with open(os.path.join(work, "emit_report.json"), "w", encoding="utf-8") as fh:
        json.dump({k: v for k, v in emit_report.items() if k != "measured"} |
                  {"measured": emit_report["measured"]}, fh, ensure_ascii=False, indent=2)

    checks = val.run(spec, layout, emit_report, materials, args.out, style,
                     extra={"spec_notes": notes, "chart_report": chart_report})
    summary = val.summary(checks)
    payload = {"status": "pass" if summary["all_blocking_passed"] else "blocking_failures",
               "spec": os.path.abspath(args.spec),
               "out": os.path.abspath(args.out),
               "figure_type": spec["figure_type"],
               "renderer": emit_report.get("renderer"),
               "formats": emit_report.get("formats"),
               "canvas_pt": emit_report.get("canvas_pt"),
               "checks": checks, "summary": summary,
               "notes": notes}
    with open(os.path.join(work, "checks.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    out = {k: payload[k] for k in ("status", "figure_type", "renderer", "formats",
                                   "canvas_pt")}
    out["summary"] = summary
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if summary["all_blocking_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
