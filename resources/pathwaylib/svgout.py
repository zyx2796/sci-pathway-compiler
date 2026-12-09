"""Dependency-free SVG emitter.

Used when matplotlib is unavailable. Same layout object, same geometry, plain
string building. Text is emitted as <text>/<tspan> so the file stays editable in
Illustrator, Inkscape, Figma and PowerPoint; nothing is converted to outlines.
"""

import math
from xml.sax.saxutils import escape

from . import bio, geom


def _mm(pt):
    return pt / 72.0 * 25.4


def _num(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _tint_hex(hex_color, amount):
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    r = int(r + (255 - r) * amount)
    g = int(g + (255 - g) * amount)
    b = int(b + (255 - b) * amount)
    return "#%02X%02X%02X" % (r, g, b)


def _dim_hex(hex_color, amount):
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r * (1 - amount)), int(g * (1 - amount)), int(b * (1 - amount)))


def kind_color(kind, palette):
    """Entity class -> colour. Shared by both emitters so SVG and PDF agree."""
    slot = bio.kind_spec(kind)["slot"]
    return palette[slot % len(palette)]


def encoding_color(value, rng, palette):
    """Diverging colour for a signed measurement, sequential for a positive scale.

    Repeatability beats decoration: the same value always lands on the same colour
    because the endpoints come from the declared data, not from the drawn subset.
    """
    if value is None or not rng:
        return None
    lo, hi = rng
    if hi == lo:
        return _tint_hex(palette[7], 0.5)
    if lo < 0 < hi:
        span = max(abs(lo), abs(hi)) or 1.0
        t = max(-1.0, min(1.0, value / span))
        base = palette[0] if t < 0 else palette[1]
        return _tint_hex(base, 0.75 - 0.6 * abs(t))
    t = (value - lo) / float(hi - lo)
    return _tint_hex(palette[0], 0.9 - 0.75 * t)


def _dash_attr(dash):
    return ' stroke-dasharray="%s"' % escape(dash) if dash else ""


def _along(points, frac):
    """Point at a fraction of the polyline's length (for badges on the line)."""
    if not points:
        return (0.0, 0.0)
    if len(points) == 1:
        return points[0]
    total = 0.0
    for i in range(len(points) - 1):
        total += math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
    target = total * frac
    walked = 0.0
    for i in range(len(points) - 1):
        seg = math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
        if walked + seg >= target or i == len(points) - 2:
            t = 0.0 if seg == 0 else (target - walked) / seg
            return (points[i][0] + (points[i + 1][0] - points[i][0]) * t,
                    points[i][1] + (points[i + 1][1] - points[i][1]) * t)
        walked += seg
    return points[-1]


def _width_range(layout):
    values = [e.get("width_scale") for e in layout["edges"]
              if isinstance(e.get("width_scale"), (int, float))]
    if len(values) < 2:
        return None
    return min(values), max(values)


def _encoding_range(layout, channel):
    return (layout.get("encoding_ranges") or {}).get(channel)


def emit(layout, spec, style, outdir, stem="figure", font=None, formats=("svg",)):
    import os
    os.makedirs(outdir, exist_ok=True)
    w, h = layout["canvas"]["w"], layout["canvas"]["h"]
    family = (font or {}).get("family") or "DejaVu Sans"
    palette = style["palette_colors"]
    lw = style["line_width"]
    out = []
    add = out.append

    add('<?xml version="1.0" encoding="UTF-8"?>')
    add('<svg xmlns="http://www.w3.org/2000/svg" '
        'width="%smm" height="%smm" viewBox="0 0 %s %s" '
        'data-generator="pathwaylib %s">' % (_num(_mm(w)), _num(_mm(h)), _num(w), _num(h), "1.0"))
    add('<title>%s</title>' % escape(layout.get("title") or "scientific diagram"))
    add('<desc>Layered vector diagram; every element carries an id and data-entity so it '
        'can be edited or traced back to source.</desc>')

    # layers keep the document navigable in Illustrator / Inkscape
    add('<g id="layer-background">')
    add('<rect x="0" y="0" width="%s" height="%s" fill="%s"/>'
        % (_num(w), _num(h), style["background"]))
    add('</g>')

    add('<g id="layer-compartments">')
    for g in layout["groups"]:
        add('<g id="group-%s" data-group="%s" data-label="%s">'
            % (escape(g["id"]), escape(g["id"]), escape(g["label"])))
        if g.get("bilayer"):
            # A membrane is a bilayer, not a dashed box: two parallel lines with a
            # lipid gap read as "spanning this boundary" at a glance, which is
            # exactly the claim a receptor placement makes.
            mid = g["y"] + g["h"] / 2.0
            label_y = mid - 5.0
            for dy in (-2.2, 2.2):
                add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"/>'
                    % (_num(g["x"]), _num(mid + dy), _num(g["x"] + g["w"]),
                       _num(mid + dy), _dim_hex(palette[7], 0.35), _num(lw * 1.1)))
            add('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" fill-opacity="0.06"/>'
                % (_num(g["x"]), _num(mid - 2.2), _num(g["w"]), _num(4.4),
                   _dim_hex(palette[7], 0.35)))
        else:
            label_y = g["y"] + 10.0
            add('<rect x="%s" y="%s" width="%s" height="%s" rx="6" fill="none" '
                'stroke="%s" stroke-width="%s" stroke-dasharray="5 3"/>'
                % (_num(g["x"]), _num(g["y"]), _num(g["w"]), _num(g["h"]),
                   _dim_hex(palette[7], 0.25), _num(lw * 0.9)))
        add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
            'font-style="italic">%s</text>'
            % (_num(g["x"] + 5), _num(label_y), escape(family),
               _num(style["font_size_pt"] * 0.92), _dim_hex(palette[7], 0.35),
               escape(g["label"])))
        add('</g>')
    add('</g>')

    add('<g id="layer-edges">')
    for e in layout["edges"]:
        rec = bio.relation(e["type"])
        glyph = e.get("glyph") or rec["glyph"]
        color = palette[rec["color"] % len(palette)]
        if not e.get("known", True):
            color = _dim_hex(palette[7], 0.2)
        pts = e.get("points") or [e["p0"], e["tip"]]
        p0, tip = pts[0], pts[-1]
        dx, dy = tip[0] - pts[-2][0], tip[1] - pts[-2][1]
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        head_len, head_w = style["arrow_head_len"], style["arrow_head_w"]
        stroke_w = lw
        wide = e.get("width_scale")
        if wide is not None:
            rng = _width_range(layout)
            if rng:
                lo, hi = rng
                t = 0.0 if hi == lo else (wide - lo) / float(hi - lo)
                stroke_w = lw * (0.7 + 1.6 * max(0.0, min(1.0, t)))
        end = tip
        if glyph not in ("tbar", "dashed_tbar", "bar"):
            end = (tip[0] - ux * head_len, tip[1] - uy * head_len)
        poly = [pt for pt in pts[:-1]] + [end]
        poly_attr = " ".join("%s,%s" % (_num(x), _num(y)) for x, y in poly)
        add('<g id="edge-%s-%s" data-from="%s" data-to="%s" data-relation="%s" '
            'data-evidence="%s">'
            % (escape(e["from"]), escape(e["to"]), escape(e["from"]), escape(e["to"]),
               escape(e["type"]), escape(e.get("evidence") or "")))
        add('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" '
            'stroke-linejoin="miter"%s/>'
            % (poly_attr, color, _num(stroke_w), _dash_attr(e.get("dash"))))
        if glyph in ("arrow", "dashed_arrow", "badge", "loop", "containment"):
            bx, by = tip[0] - ux * head_len, tip[1] - uy * head_len
            px, py = -uy * head_w / 2.0, ux * head_w / 2.0
            add('<polygon points="%s,%s %s,%s %s,%s" fill="%s"/>'
                % (_num(tip[0]), _num(tip[1]), _num(bx + px), _num(by + py),
                   _num(bx - px), _num(by - py), color))
        elif glyph in ("tbar", "dashed_tbar"):
            bx0, by0 = tip[0] - ux * 2.0, tip[1] - uy * 2.0
            px, py = -uy * head_w * 1.3, ux * head_w * 1.3
            add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"/>'
                % (_num(bx0 - px), _num(by0 - py), _num(bx0 + px),
                   _num(by0 + py), color, _num(stroke_w * 1.9)))
        elif glyph == "bar":
            add('<circle cx="%s" cy="%s" r="1.5" fill="%s"/>'
                % (_num(tip[0]), _num(tip[1]), color))
        if glyph == "badge" and e.get("badge"):
            # The modification badge sits on the line itself: P / Ub / Me / Ac is
            # the semantic content of the edge, so it may not be relegated to a
            # free-text label that can drift away from the arrow.
            mx, my = _along(pts, 0.5)
            add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                'text-anchor="middle" dominant-baseline="middle" font-weight="bold">%s</text>'
                % (_num(mx), _num(my + 2.4), escape(family),
                   _num(style["font_size_pt"] * 0.72), color, escape(e["badge"])))
        if not e.get("known", True):
            mx, my = _along(pts, 0.5)
            add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                'text-anchor="middle" dominant-baseline="middle">?</text>'
                % (_num(mx), _num(my - 6.0), escape(family),
                   _num(style["font_size_pt"] * 0.8), _dim_hex(palette[7], 0.2)))
        if e["label"]:
            mx, my = e.get("label_pos") or ((p0[0] + tip[0]) / 2.0, (p0[1] + tip[1]) / 2.0)
            add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                'text-anchor="middle" dominant-baseline="middle">%s</text>'
                % (_num(mx), _num(my), escape(family), _num(style["font_size_pt"] * 0.8),
                   _dim_hex(palette[7], 0.15), escape(e["label"])))
        add('</g>')
    add('</g>')

    add('<g id="layer-nodes">')
    fill_range = _encoding_range(layout, "fill")
    size_range = _encoding_range(layout, "size")
    for nid, n in layout["nodes"].items():
        base = kind_color(n["kind"], palette)
        fill = encoding_color(n.get("enc_fill"), fill_range, palette) or _tint_hex(base, 0.86)
        overhang = 5.0 if n.get("span_membrane") else 0.0
        h = n["h"]
        if n.get("enc_size") is not None and size_range:
            lo, hi = size_range
            t = 0.0 if hi == lo else (n["enc_size"] - lo) / float(hi - lo)
            min_h = (len(n["lines"]) * n["line_h"] + 4.0)
            h = max(min_h, n["h"] * (0.85 + 0.3 * max(0.0, min(1.0, t))))
        cy = n["cy"]
        w = n["w"]
        x0, y0 = n["cx"] - w / 2.0, cy - h / 2.0 - overhang
        hh = h + 2 * overhang
        add('<g id="node-%s" data-entity="%s" data-kind="%s"%s>'
            % (escape(nid), escape(n["label"]), escape(n["kind"]),
               ' data-value="%s"' % escape("%g" % n["value"]) if n.get("value") is not None else ""))
        radius = 0 if n["shape"] == "rect" else style["corner_radius"]
        if n["shape"] == "ellipse":
            add('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" stroke="%s" '
                'stroke-width="%s"/>' % (_num(n["cx"]), _num(cy), _num(w / 2), _num(hh / 2),
                                         fill, base, _num(lw)))
        elif n["shape"] == "hexagon":
            # a hexagon straddling the membrane reads as a transmembrane protein
            dxh, dyh = w / 2.0, hh / 2.0
            cut = min(6.0, dyh * 0.6)
            pts = [(n["cx"] - dxh + cut, cy - dyh), (n["cx"] + dxh - cut, cy - dyh),
                   (n["cx"] + dxh, cy), (n["cx"] + dxh - cut, cy + dyh),
                   (n["cx"] - dxh + cut, cy + dyh), (n["cx"] - dxh, cy)]
            add('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%s"/>'
                % (" ".join("%s,%s" % (_num(x), _num(y)) for x, y in pts), fill, base, _num(lw)))
        else:
            add('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" '
                'stroke="%s" stroke-width="%s"/>'
                % (_num(x0), _num(y0), _num(w), _num(hh), _num(radius), fill,
                   base, _num(lw)))
        block_h = len(n["lines"]) * n["line_h"] + (
            len(n["detail_lines"]) * n["detail_h"] + 1.5 if n["detail_lines"] else 0)
        top = cy - block_h / 2.0
        # Gene symbols are italic, proteins are not: that is the convention, and a
        # reviewer reads a roman gene symbol as a protein.
        add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
            'text-anchor="middle" font-weight="%s" font-style="%s">'
            % (_num(n["cx"]), _num(top + n["line_h"] * 0.76), escape(family),
               _num(n["font"]), "bold" if n.get("emphasis") == "strong" else "normal",
               "italic" if n.get("italic") else "normal"))
        for i, line in enumerate(n["lines"]):
            dy = 0 if i == 0 else n["line_h"]
            add('<tspan x="%s" dy="%s">%s</tspan>'
                % (_num(n["cx"]), _num(dy), escape(line)))
        add('</text>')
        if n["detail_lines"]:
            dtop = top + len(n["lines"]) * n["line_h"] + 0.8
            add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#444444" '
                'text-anchor="middle">' % (_num(n["cx"]), _num(dtop + n["detail_h"] * 0.76),
                                           escape(family), _num(n["detail_font"])))
            for i, line in enumerate(n["detail_lines"]):
                add('<tspan x="%s" dy="%s">%s</tspan>'
                    % (_num(n["cx"]), _num(0 if i == 0 else n["detail_h"]), escape(line)))
            add('</text>')
        add('</g>')
    add('</g>')

    add('<g id="layer-legend">')
    for it in layout["legend"]["items"]:
        y = layout["legend"]["y"] + it["y"]
        x = it["x"]
        kind = it["kind"]
        if kind.startswith("edge:"):
            etype = kind.split(":", 1)[1]
            rec = bio.relation(etype)
            color = palette[rec["color"] % len(palette)]
            glyph = it.get("glyph") or rec["glyph"]
            dash = ' stroke-dasharray="4 2.5"' if glyph in ("dashed_arrow", "dashed_tbar") else ""
            add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>'
                % (_num(x), _num(y), _num(x + 15), _num(y), color, _num(lw), dash))
            if glyph in ("arrow", "dashed_arrow", "badge", "loop", "containment"):
                add('<polygon points="%s,%s %s,%s %s,%s" fill="%s"/>'
                    % (_num(x + 15), _num(y), _num(x + 9), _num(y - 2.4),
                       _num(x + 9), _num(y + 2.4), color))
            elif glyph in ("tbar", "dashed_tbar"):
                add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"/>'
                    % (_num(x + 14), _num(y - 3.2), _num(x + 14), _num(y + 3.2),
                       color, _num(lw * 1.6)))
            elif glyph == "bar":
                add('<circle cx="%s" cy="%s" r="1.5" fill="%s"/>'
                    % (_num(x + 15), _num(y), color))
            if glyph == "badge" and it.get("badge"):
                add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                    'text-anchor="middle" font-weight="bold">%s</text>'
                    % (_num(x + 7.5), _num(y - 3.0), escape(family),
                       _num(style["font_size_pt"] * 0.66), color, escape(it["badge"])))
        elif kind.startswith("evidence:"):
            dash = it.get("dash")
            add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>'
                % (_num(x), _num(y), _num(x + 15), _num(y), _dim_hex(palette[7], 0.2),
                   _num(lw), _dash_attr(dash)))
        elif kind.startswith("scale:"):
            channel = kind.split(":", 1)[1]
            base = palette[0] if channel != "fill" else palette[0]
            if channel == "fill":
                for i in range(8):
                    t = i / 7.0
                    col = _tint_hex(palette[0], 0.9 - 0.75 * t)
                    add('<rect x="%s" y="%s" width="%s" height="6" fill="%s"/>'
                        % (_num(x + i * 1.8), _num(y - 3.0), _num(1.9), col))
            elif channel == "width":
                for i in range(4):
                    add('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" '
                        'stroke-width="%s"/>'
                        % (_num(x + i * 3.6), _num(y), _num(x + i * 3.6 + 3.0), _num(y),
                           base, _num(lw * (0.5 + i * 0.5))))
            else:
                for i in range(3):
                    s = 3.0 + i * 1.8
                    add('<rect x="%s" y="%s" width="%s" height="%s" rx="1" fill="none" '
                        'stroke="%s" stroke-width="%s"/>'
                        % (_num(x + i * 6.2), _num(y - s / 2), _num(s), _num(s),
                           base, _num(lw * 0.8)))
        elif kind.startswith("node:"):
            nkind = kind.split(":", 1)[1]
            base = kind_color(nkind, palette)
            add('<rect x="%s" y="%s" width="12" height="6.8" rx="1.6" fill="%s" '
                'stroke="%s" stroke-width="%s"/>'
                % (_num(x + 1), _num(y - 3.4),
                   "none" if it.get("outline") else _tint_hex(base, 0.86), base,
                   _num(lw * 0.8)))
        add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#222222">%s</text>'
            % (_num(x + 20), _num(y + 2.6), escape(family), _num(style["font_size_pt"] * 0.92),
               escape(it["label"])))
    add('</g>')

    note = layout.get("note") or {}
    if note.get("lines"):
        add('<g id="layer-annotations">')
        for i, line in enumerate(note["lines"]):
            add('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#333333">%s</text>'
                % (_num(note["x"]), _num(note["y"] + (i + 0.82) * note["size_pt"] * 1.4),
                   escape(family), _num(note["size_pt"]), escape(line)))
        add('</g>')

    if layout.get("title"):
        tx, ty = layout["title_pos"]
        add('<g id="layer-title"><text x="%s" y="%s" font-family="%s" font-size="%s" '
            'fill="#111111" text-anchor="middle" font-weight="bold">%s</text></g>'
            % (_num(tx), _num(ty), escape(family), _num(style["title_size_pt"]),
               escape(layout["title"])))

    add('</svg>')
    path = os.path.join(outdir, stem + ".svg")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    return {"formats": {"svg": path}, "renderer": "pathwaylib-svg",
            "font": {"family": family, "path": (font or {}).get("path"),
                     "verified": (font or {}).get("verified"),
                     "status": (font or {}).get("status", "ok")},
            "measured": {}, "canvas_pt": [round(w, 2), round(h, 2)]}
