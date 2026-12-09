"""draw.io (mxGraph) export: a second, genuinely editable source.

The SVG is the primary editable source, but a lab that already draws in draw.io
or diagrams.net wants the mechanism as a *diagram document*, not as a flat SVG:
each entity becomes a named vertex, each relation a real connector with source and
target ids, so dragging a box in the editor re-routes the arrow instead of
detaching it.

Everything here comes from the same layout object the renderers use, so the
drawio file and the PDF cannot disagree about positions, labels or relation types.
No third-party library: mxGraph XML is a small, documented text format.
"""

import os
from xml.sax.saxutils import escape, quoteattr

from . import bio

PT_TO_PX = 96.0 / 72.0  # draw.io works in CSS pixels at 96 dpi

# Geometry presets are deliberately left at draw.io defaults for boxes, and only
# the parts that carry meaning are set (shape, colours, italics, arrow ends).
_ARROW_STYLE = {
    "arrow": "endArrow=block;endFill=1;endSize=6;",
    "dashed_arrow": "endArrow=block;endFill=1;endSize=6;dashed=1;dashPattern=4 2;",
    "badge": "endArrow=block;endFill=1;endSize=6;",
    "loop": "endArrow=block;endFill=1;endSize=6;edgeStyle=orthogonalEdgeStyle;",
    "containment": "endArrow=none;",
    "tbar": "endArrow=block;endFill=0;endSize=7;",
    "dashed_tbar": "endArrow=block;endFill=0;endSize=7;dashed=1;dashPattern=4 2;",
    "bar": "endArrow=oval;endFill=1;endSize=4;",
}


def _style_for_edge(edge):
    parts = ["edgeStyle=orthogonalEdgeStyle", "rounded=1", "html=1", "fontSize=10",
             "strokeColor=%s" % _color(edge)]
    glyph = edge.get("glyph") or "arrow"
    parts.append(_ARROW_STYLE.get(glyph, _ARROW_STYLE["arrow"]))
    if edge.get("dash") and "dashed=1" not in " ".join(parts):
        parts.append("dashed=1;dashPattern=%s" % str(edge["dash"]).replace(" ", " "))
    if not edge.get("known", True):
        parts.append("endArrow=open")
    return ";".join(p for p in parts if p) + ";"


# draw.io has no palette negotiation: hex strings are copied from the same
# Okabe-Ito table the renderers use.
def _color(edge):
    rec = bio.relation(edge.get("type"))
    palette = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00",
               "#56B4E9", "#000000", "#8C8C8C")
    return palette[rec["color"] % len(palette)]


def _kind_color(kind):
    palette = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00",
               "#56B4E9", "#000000", "#8C8C8C")
    return palette[bio.kind_spec(kind)["slot"] % len(palette)]


def _fill(color, amount=0.86):
    color = color.lstrip("#")
    r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r + (255 - r) * amount),
                              int(g + (255 - g) * amount),
                              int(b + (255 - b) * amount))


def emit(layout, spec, style, outdir, stem="figure"):
    os.makedirs(outdir, exist_ok=True)
    w = layout["canvas"]["w"] * PT_TO_PX
    h = layout["canvas"]["h"] * PT_TO_PX
    cells = []
    cells.append('<mxCell id="0"/>')
    cells.append('<mxCell id="1" parent="0"/>')

    # ---- compartments as background containers ------------------------------
    for g in layout["groups"]:
        gid = "comp-%s" % _safe(g["id"])
        x, y = g["x"] * PT_TO_PX, g["y"] * PT_TO_PX
        gw, gh = g["w"] * PT_TO_PX, g["h"] * PT_TO_PX
        if g.get("bilayer"):
            cstyle = ("rounded=0;whiteSpace=wrap;html=1;fillColor=none;"
                      "strokeColor=#8C8C8C;strokeWidth=3;dashed=0;")
            label = "%s (membrane)" % g["label"]
        else:
            cstyle = ("rounded=1;arcSize=6;whiteSpace=wrap;html=1;fillColor=none;"
                      "strokeColor=#B0B0B0;dashed=1;dashPattern=5 3;"
                      "verticalAlign=top;align=left;spacingLeft=6;fontStyle=2;"
                      "fontColor=#7A7A7A;")
            label = g["label"]
        cells.append('<mxCell id="%s" value=%s style="%s" vertex="1" parent="1">'
                     '<mxGeometry x="%.2f" y="%.2f" width="%.2f" height="%.2f" '
                     'as="geometry"/></mxCell>'
                     % (gid, quoteattr(label), cstyle, x, y, gw, gh))

    # ---- entities -----------------------------------------------------------
    for nid, n in layout["nodes"].items():
        base = _kind_color(n["kind"])
        style = ["rounded=%d" % (1 if n["shape"] in ("rounded", "ellipse") else 0),
                 "whiteSpace=wrap", "html=1",
                 "fillColor=%s" % _fill(base), "strokeColor=%s" % base,
                 "fontSize=%d" % int(round(n["font"])),
                 "fontStyle=%d" % (1 if n.get("italic") else 0),
                 "verticalAlign=middle", "align=center"]
        if n["shape"] == "ellipse":
            style.append("ellipse")
        elif n["shape"] == "hexagon":
            style.append("shape=hexagon;perimeter=hexagonPerimeter2;size=0.12")
        cells.append('<mxCell id="node-%s" value=%s style="%s" vertex="1" parent="1">'
                     '<mxGeometry x="%.2f" y="%.2f" width="%.2f" height="%.2f" '
                     'as="geometry"/></mxCell>'
                     % (_safe(nid), quoteattr(n["label"]), ";".join(style) + ";",
                        (n["cx"] - n["w"] / 2.0) * PT_TO_PX,
                        (n["cy"] - n["h"] / 2.0) * PT_TO_PX,
                        n["w"] * PT_TO_PX, n["h"] * PT_TO_PX))

    # ---- relations ----------------------------------------------------------
    for i, e in enumerate(layout["edges"]):
        eid = "edge-%s-%s-%d" % (_safe(e["from"]), _safe(e["to"]), i)
        label = e["label"] or bio.relation(e["type"])["label"]
        cells.append(
            '<mxCell id="%s" value=%s style="%s" edge="1" parent="1" '
            'source="node-%s" target="node-%s">'
            '<mxGeometry relative="1" as="geometry"/></mxCell>'
            % (eid, quoteattr(label), _style_for_edge(e), _safe(e["from"]),
               _safe(e["to"])))

    # ---- legend as text so the editor keeps the vocabulary with the drawing --
    items = (layout.get("legend") or {}).get("items") or []
    if items:
        x0 = (layout["legend"]["x"]) * PT_TO_PX
        y0 = (layout["legend"]["y"]) * PT_TO_PX
        rows = []
        for it in items:
            rows.append(it["label"])
        cells.append('<mxCell id="legend" value=%s style="text;html=1;align=left;'
                     'verticalAlign=top;fontSize=9;fontColor=#333333;" vertex="1" '
                     'parent="1"><mxGeometry x="%.2f" y="%.2f" width="%.2f" '
                     'height="%.2f" as="geometry"/></mxCell>'
                     % (quoteattr("Legend:  " + " · ".join(rows)), x0, y0,
                        w - 2 * x0, len(rows) * 12 + 8))

    xml = ('<mxfile host="app.diagrams.net" type="device" '
           'data-generator="pathwaylib">\n'
           '  <diagram id="%s" name=%s>\n'
           '    <mxGraphModel dx="%.0f" dy="%.0f" grid="0" gridSize="10" guides="1" '
           'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
           'pageWidth="%.0f" pageHeight="%.0f" math="0" shadow="0">\n'
           '      <root>\n        %s\n      </root>\n'
           '    </mxGraphModel>\n  </diagram>\n</mxfile>\n'
           % (_safe(spec.get("title") or "figure"), quoteattr(spec.get("title") or "figure"),
              w, h, w, h, "\n        ".join(cells)))

    path = os.path.join(outdir, stem + ".drawio")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(xml)
    return {"formats": {"drawio": path},
            "counts": {"vertices": len(layout["nodes"]) + len(layout["groups"]),
                       "edges": len(layout["edges"])}}


def _safe(ident):
    out = []
    for ch in str(ident):
        out.append(ch if (ch.isalnum() or ch in "-_") else "_")
    return "".join(out) or "x"
