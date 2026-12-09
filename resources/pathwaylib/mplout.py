"""Matplotlib emitter: one layout -> editable SVG + journal-grade PDF + PNG.

Two settings carry most of the "editable / submittable" value:

  svg.fonttype = "none"   text stays <text>, not converted to outlines,
                          so a reviewer can retype a label in Illustrator/Inkscape.
  pdf.fonttype = 42       TrueType subsets, embedded, text selectable. Default 3
                          (Type 3) is rejected by most journals.

After drawing, every text artist's real window extent is converted back into
canvas coordinates. That measured bbox -- not an estimated character width -- is
what the validator uses to decide whether a label overflowed its box.
"""

import os

from . import bio


def _along(points, frac):
    """Point at a fraction of the polyline's length (badge / '?' placement)."""
    import math
    if not points:
        return (0.0, 0.0)
    if len(points) == 1:
        return points[0]
    segs = [math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
            for i in range(len(points) - 1)]
    total = sum(segs) or 1.0
    target = total * frac
    walked = 0.0
    for i, seg in enumerate(segs):
        if walked + seg >= target or i == len(segs) - 1:
            t = 0.0 if seg == 0 else (target - walked) / seg
            return (points[i][0] + (points[i + 1][0] - points[i][0]) * t,
                    points[i][1] + (points[i + 1][1] - points[i][1]) * t)
        walked += seg
    return points[-1]


def _hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _tint(hex_color, amount):
    r, g, b = _hex_to_rgb(hex_color)
    return (r + (1 - r) * amount, g + (1 - g) * amount, b + (1 - b) * amount)


def _dim(hex_color, amount):
    r, g, b = _hex_to_rgb(hex_color)
    return (r * (1 - amount), g * (1 - amount), b * (1 - amount))


KIND_COLOR_ORDER = ("protein", "gene", "complex", "cell", "stimulus", "pathway",
                    "phenotype", "molecule", "organelle", "process", "decision",
                    "data", "start", "end", "entity", "note")


def kind_palette(spec, style):
    """Entity class -> colour, taken from the shared bio slot table.

    The slot table (not the order of appearance) decides the colour, because the
    SVG fallback and the PDF/PNG path must produce the same figure for the same
    spec -- a reviewer comparing the two exports cannot be told "they are both
    correct".
    """
    colors = style["palette_colors"]
    out = {}
    for n in spec["nodes"]:
        out.setdefault(n["kind"], colors[bio.kind_spec(n["kind"])["slot"] % len(colors)])
    return out


def emit(layout, spec, style, outdir, stem="figure", formats=("svg", "pdf", "png"),
         font=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyBboxPatch, Ellipse, Polygon, Rectangle
    from matplotlib.lines import Line2D
    import math

    os.makedirs(outdir, exist_ok=True)
    canvas_w = layout["canvas"]["w"]
    canvas_h = layout["canvas"]["h"]

    matplotlib.rcParams.update({
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "pdf.compression": 6,
        "svg.hashsalt": "pathwaylib",
        "figure.dpi": style["dpi"],
    })

    # A family list enables matplotlib's per-glyph fallback: a CJK label keeps its
    # Chinese glyphs while a stray math symbol still resolves in DejaVu.
    family = list((font or {}).get("family_chain") or [(font or {}).get("family") or "DejaVu Sans"])
    if font and font.get("path"):
        try:
            font_manager.fontManager.addfont(font["path"])
            primary = font_manager.FontProperties(fname=font["path"]).get_name()
            family = [primary] + [f for f in family if f != primary]
        except Exception:
            pass

    fig = plt.figure(figsize=(canvas_w / 72.0, canvas_h / 72.0),
                     facecolor=style["background"])
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, canvas_w)
    ax.set_ylim(canvas_h, 0)
    ax.set_axis_off()
    ax.set_facecolor(style["background"])

    palette = style["palette_colors"]
    kind_col = kind_palette(spec, style)
    lw = style["line_width"]
    head_len = style["arrow_head_len"]
    head_w = style["arrow_head_w"]

    # ---- compartments (drawn first, behind everything) ----------------------
    for g in layout["groups"]:
        mid = g["y"] + g["h"] / 2.0
        if g.get("bilayer"):
            # two parallel lines + a faint lipid band: the membrane is a boundary a
            # receptor can span, not a box that contains it
            band = Rectangle((g["x"], mid - 2.2), g["w"], 4.4,
                             facecolor=_dim(palette[7], 0.35), alpha=0.10,
                             edgecolor="none", zorder=1)
            band.set_gid("membrane-%s" % g["id"])
            ax.add_patch(band)
            for dy in (-2.2, 2.2):
                ln = Line2D([g["x"], g["x"] + g["w"]], [mid + dy, mid + dy],
                            linewidth=lw * 1.1, color=_dim(palette[7], 0.35), zorder=1.1)
                ln.set_gid("membrane-line-%s-%s" % (g["id"], "top" if dy < 0 else "bottom"))
                ax.add_line(ln)
            ax.text(g["x"] + 5, mid - 4.0, g["label"], fontsize=style["font_size_pt"] * 0.92,
                    family=family, color=_dim(palette[7], 0.35), va="bottom", ha="left",
                    style="italic", zorder=1.2).set_gid("group-label-%s" % g["id"])
        else:
            patch = FancyBboxPatch((g["x"], g["y"]), g["w"], g["h"],
                                   boxstyle="round,pad=0,rounding_size=6",
                                   linewidth=lw * 0.9, edgecolor=_dim(palette[7], 0.25),
                                   facecolor=_tint("#FFFFFF", 0.0), alpha=1.0,
                                   linestyle=(0, (5, 3)), zorder=1)
            patch.set_gid("group-%s" % g["id"])
            ax.add_patch(patch)
            ax.text(g["x"] + 5, g["y"] + 5.5, g["label"], fontsize=style["font_size_pt"] * 0.92,
                    family=family, color=_dim(palette[7], 0.35), va="top", ha="left",
                    style="italic", zorder=1.2).set_gid("group-label-%s" % g["id"])

    # ---- edges --------------------------------------------------------------
    # One glyph resolver for every relation: an arrow asserts "activates", a T-bar
    # asserts "blocks", a badge asserts "modifies". Drawing them all as arrows is
    # the exact error the rubric names, so the glyph comes from bio, never from a
    # local if-chain.
    edge_labels = []
    width_rng = (layout.get("encoding_ranges") or {}).get("width")
    for e in layout["edges"]:
        rec = bio.relation(e["type"])
        glyph = e.get("glyph") or rec["glyph"]
        color = palette[rec["color"] % len(palette)]
        if not e.get("known", True):
            color = _dim(palette[7], 0.2)
        stroke = lw
        if e.get("width_scale") is not None and width_rng:
            lo, hi = width_rng
            t = 0.0 if hi == lo else (e["width_scale"] - lo) / float(hi - lo)
            stroke = lw * (0.7 + 1.6 * max(0.0, min(1.0, t)))
        pts = e.get("points") or [e["p0"], e["tip"]]
        p0, tip = pts[0], pts[-1]
        dx, dy = tip[0] - pts[-2][0], tip[1] - pts[-2][1]
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        end = tip
        if glyph not in ("tbar", "dashed_tbar", "bar"):
            end = (tip[0] - ux * head_len * 0.9, tip[1] - uy * head_len * 0.9)
        xs = [pt[0] for pt in pts[:-1]] + [end[0]]
        ys = [pt[1] for pt in pts[:-1]] + [end[1]]
        dash = None
        if e.get("dash"):
            dash = (0, tuple(float(v) for v in str(e["dash"]).split()))
        line = Line2D(xs, ys, linewidth=stroke, color=color,
                      linestyle=dash if dash else "-",
                      solid_capstyle="butt", solid_joinstyle="miter", zorder=2)
        line.set_gid("edge-%s-%s" % (e["from"], e["to"]))
        ax.add_line(line)

        if glyph in ("arrow", "dashed_arrow", "badge", "loop", "containment"):
            bx, by = tip[0] - ux * head_len, tip[1] - uy * head_len
            px, py = -uy * head_w / 2.0, ux * head_w / 2.0
            head = Polygon([(tip[0], tip[1]), (bx + px, by + py), (bx - px, by - py)],
                           closed=True, facecolor=color, edgecolor=color, linewidth=0.4,
                           zorder=2.5)
            head.set_gid("arrow-%s-%s" % (e["from"], e["to"]))
            ax.add_patch(head)
        elif glyph in ("tbar", "dashed_tbar"):
            # Inset the bar by 2pt: sitting exactly on the box border made the
            # symbol disappear into the outline.
            bx0, by0 = tip[0] - ux * 2.0, tip[1] - uy * 2.0
            px, py = -uy * head_w * 1.3, ux * head_w * 1.3
            bar = Line2D([bx0 - px, bx0 + px], [by0 - py, by0 + py],
                         linewidth=stroke * 1.9, color=color, zorder=2.6)
            bar.set_gid("tbar-%s-%s" % (e["from"], e["to"]))
            ax.add_line(bar)
        elif glyph == "bar":
            r = 1.5
            dot = Ellipse((tip[0], tip[1]), r * 2, r * 2, facecolor=color,
                          edgecolor=color, linewidth=0.4, zorder=2.5)
            dot.set_gid("bind-%s-%s" % (e["from"], e["to"]))
            ax.add_patch(dot)

        if glyph == "badge" and e.get("badge"):
            mx, my = _along(pts, 0.5)
            bt = ax.text(mx, my + 2.4, e["badge"], fontsize=style["font_size_pt"] * 0.72,
                         family=family, ha="center", va="center", zorder=3,
                         color=color, fontweight="bold")
            bt.set_gid("badge-%s-%s" % (e["from"], e["to"]))
        if not e.get("known", True):
            mx, my = _along(pts, 0.5)
            qt = ax.text(mx, my - 6.0, "?", fontsize=style["font_size_pt"] * 0.8,
                         family=family, ha="center", va="center", zorder=3,
                         color=_dim(palette[7], 0.2))
            qt.set_gid("unknown-%s-%s" % (e["from"], e["to"]))

        if e["label"]:
            mx, my = e.get("label_pos") or ((p0[0] + tip[0]) / 2.0, (p0[1] + tip[1]) / 2.0)
            t = ax.text(mx, my, e["label"], fontsize=style["font_size_pt"] * 0.8,
                        family=family, ha="center", va="center", zorder=3,
                        color=_dim(palette[7], 0.15),
                        bbox=dict(boxstyle="round,pad=0.18", facecolor=style["background"],
                                  edgecolor="none"))
            t.set_gid("edge-label-%s-%s" % (e["from"], e["to"]))
            edge_labels.append((e["from"], e["to"], t))

    # ---- nodes --------------------------------------------------------------
    actual_text = {}
    fill_rng = (layout.get("encoding_ranges") or {}).get("fill")
    size_rng = (layout.get("encoding_ranges") or {}).get("size")
    for nid, n in layout["nodes"].items():
        base = kind_col.get(n["kind"], palette[0])
        if n.get("fill_role") == "context":
            base = palette[7]
        elif n.get("fill_role") == "highlight":
            base = palette[1]
        fill = _tint(base, 0.86)
        if n.get("enc_fill") is not None and fill_rng:
            lo, hi = fill_rng
            if lo < 0 < hi:
                span = max(abs(lo), abs(hi)) or 1.0
                t = max(-1.0, min(1.0, n["enc_fill"] / span))
                ramp = palette[0] if t < 0 else palette[1]
                fill = _tint(ramp, 0.75 - 0.6 * abs(t))
            else:
                t = 0.0 if hi == lo else (n["enc_fill"] - lo) / float(hi - lo)
                fill = _tint(palette[0], 0.9 - 0.75 * t)
        edge_color = base
        shape = n["shape"]
        # A membrane protein has to cross the bilayer: extend the drawn box by a
        # few points on both sides so the outline breaks the two lipid lines.
        overhang = 5.0 if n.get("span_membrane") else 0.0
        dh = n["h"]
        if n.get("enc_size") is not None and size_rng:
            lo, hi = size_rng
            t = 0.0 if hi == lo else (n["enc_size"] - lo) / float(hi - lo)
            min_h = len(n["lines"]) * n["line_h"] + 4.0
            dh = max(min_h, n["h"] * (0.85 + 0.3 * max(0.0, min(1.0, t))))
        x0, y0 = n["cx"] - n["w"] / 2.0, n["cy"] - dh / 2.0 - overhang
        if shape in ("ellipse",):
            patch = Ellipse((n["cx"], n["cy"]), n["w"], dh + 2 * overhang, facecolor=fill,
                            edgecolor=edge_color, linewidth=lw, zorder=4)
        elif shape in ("diamond", "hexagon"):
            w, h, cx, cy = n["w"], dh + 2 * overhang, n["cx"], n["cy"]
            if shape == "diamond":
                pts = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
            else:
                k = w * 0.16
                pts = [(cx - w / 2 + k, cy - h / 2), (cx + w / 2 - k, cy - h / 2),
                       (cx + w / 2, cy), (cx + w / 2 - k, cy + h / 2),
                       (cx - w / 2 + k, cy + h / 2), (cx - w / 2, cy)]
            patch = Polygon(pts, closed=True, facecolor=fill, edgecolor=edge_color,
                            linewidth=lw, zorder=4)
        elif shape == "note":
            patch = Rectangle((x0, y0), n["w"], n["h"], facecolor=_tint(palette[4], 0.88),
                              edgecolor=palette[4], linewidth=lw, zorder=4)
        else:
            radius = 0.0 if shape == "rect" else style["corner_radius"] + (
                n["h"] / 2.0 if n["kind"] in ("start", "end") else 0.0)
            patch = FancyBboxPatch((x0, y0), n["w"], dh + 2 * overhang,
                                   boxstyle="round,pad=0,rounding_size=%s" % radius,
                                   facecolor=fill, edgecolor=edge_color, linewidth=lw,
                                   zorder=4)
        patch.set_gid("node-%s" % nid)
        ax.add_patch(patch)

        lines = n["lines"]
        text_y = n["cy"]
        block_h = len(lines) * n["line_h"]
        if n["detail_lines"]:
            block_h += len(n["detail_lines"]) * n["detail_h"] + 1.5
        first_baseline = n["cy"] - block_h / 2.0
        t = ax.text(n["cx"], first_baseline, "\n".join(lines),
                    fontsize=n["font"], family=family, ha="center", va="top",
                    linespacing=1.22, zorder=5, color="#111111",
                    fontweight="bold" if n.get("emphasis") == "strong" else "normal",
                    fontstyle="italic" if n.get("italic") else "normal")
        t.set_gid("label-%s" % nid)
        if n["detail_lines"]:
            d0 = first_baseline + len(lines) * n["line_h"] + 0.8
            dt = ax.text(n["cx"], d0, "\n".join(n["detail_lines"]),
                         fontsize=n["detail_font"], family=family, ha="center", va="top",
                         linespacing=1.18, zorder=5, color="#444444")
            dt.set_gid("detail-%s" % nid)
            text_y = d0
        actual_text[nid] = {"artist": t, "text_y": text_y}

    # ---- legend -------------------------------------------------------------
    legend_items = layout["legend"]["items"]
    for it in legend_items:
        y = layout["legend"]["y"] + it["y"]
        x = it["x"]
        kind = it["kind"]
        if kind.startswith("edge:"):
            etype = kind.split(":", 1)[1]
            rec = bio.relation(etype)
            color = palette[rec["color"] % len(palette)]
            glyph = it.get("glyph") or rec["glyph"]
            dash = (0, (4, 2.5)) if glyph in ("dashed_arrow", "dashed_tbar") else "-"
            ax.add_line(Line2D([x, x + 13], [y, y], linewidth=lw, color=color,
                               linestyle=dash, zorder=6))
            if glyph in ("arrow", "dashed_arrow", "badge", "loop", "containment"):
                ax.add_patch(Polygon([(x + 15, y), (x + 9, y - 2.4), (x + 9, y + 2.4)],
                                     closed=True, facecolor=color, edgecolor=color,
                                     linewidth=0.3, zorder=6))
            elif glyph in ("tbar", "dashed_tbar"):
                ax.add_line(Line2D([x + 14, x + 14], [y - 3.2, y + 3.2], linewidth=lw * 1.6,
                                   color=color, zorder=6))
            elif glyph == "bar":
                ax.add_patch(Ellipse((x + 13, y), 3, 3, facecolor=color, edgecolor=color,
                                     linewidth=0.3, zorder=6))
            if glyph == "badge" and it.get("badge"):
                ax.text(x + 7.5, y - 3.0, it["badge"], fontsize=style["font_size_pt"] * 0.66,
                        family=family, ha="center", va="center", color=color,
                        fontweight="bold", zorder=7)
        elif kind.startswith("evidence:"):
            dash = it.get("dash")
            ax.add_line(Line2D([x, x + 13], [y, y], linewidth=lw,
                               color=_dim(palette[7], 0.2),
                               linestyle=(0, tuple(float(v) for v in str(dash).split()))
                               if dash else "-", zorder=6))
        elif kind.startswith("scale:"):
            channel = kind.split(":", 1)[1]
            if channel == "fill":
                for i in range(8):
                    t = i / 7.0
                    ax.add_patch(Rectangle((x + i * 1.8, y - 3.0), 1.9, 6.0,
                                           facecolor=_tint(palette[0], 0.9 - 0.75 * t),
                                           edgecolor="none", zorder=6))
            elif channel == "width":
                for i in range(4):
                    ax.add_line(Line2D([x + i * 3.6, x + i * 3.6 + 3.0], [y, y],
                                       linewidth=lw * (0.5 + i * 0.5), color=palette[0],
                                       zorder=6))
            else:
                for i in range(3):
                    s = 3.0 + i * 1.8
                    ax.add_patch(Rectangle((x + i * 6.2, y - s / 2), s, s,
                                           facecolor="none", edgecolor=palette[0],
                                           linewidth=lw * 0.8, zorder=6))
        elif kind.startswith("node:"):
            nk = kind.split(":", 1)[1]
            ax.add_patch(FancyBboxPatch((x + 1, y - 3.4), 12, 6.8,
                                        boxstyle="round,pad=0,rounding_size=1.6",
                                        facecolor="none" if it.get("outline")
                                        else _tint(kind_col.get(nk, palette[0]), 0.86),
                                        edgecolor=kind_col.get(nk, palette[0]),
                                        linewidth=lw * 0.8, zorder=6))
        elif kind.startswith("color:"):
            ax.add_patch(Rectangle((x + 1, y - 3.4), 12, 6.8,
                                   facecolor=it.get("color") or palette[0],
                                   edgecolor=it.get("color") or palette[0],
                                   linewidth=0.3, zorder=6))
        ax.text(x + 20, y, it["label"], fontsize=style["font_size_pt"] * 0.92,
                family=family, va="center", ha="left", zorder=6,
                color="#222222").set_gid("legend-%s" % kind.replace(":", "-"))

    # ---- annotations (conditions, doses, time points) ------------------------
    note = layout.get("note") or {}
    for i, line in enumerate(note.get("lines") or []):
        ax.text(note["x"], note["y"] + (i + 0.82) * note["size_pt"] * 1.4, line,
                fontsize=note["size_pt"], family=family, ha="left", va="baseline",
                zorder=6, color="#333333").set_gid("annotation-%d" % i)

    # ---- title --------------------------------------------------------------
    if layout.get("title"):
        tx, ty = layout["title_pos"]
        ax.text(tx, ty, layout["title"], fontsize=style["title_size_pt"], family=family,
                ha="center", va="bottom", zorder=7, color="#111111",
                fontweight="bold").set_gid("figure-title")

    # ---- measured geometry: real text extents, not estimates ----------------
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    inv = ax.transData.inverted()
    measured = {}
    for nid, rec in actual_text.items():
        try:
            bb = rec["artist"].get_window_extent(renderer=renderer)
            (x0, y0) = inv.transform((bb.x0, bb.y0))
            (x1, y1) = inv.transform((bb.x1, bb.y1))
            n = layout["nodes"][nid]
            measured[nid] = {
                "text_bbox": [round(min(x0, x1), 2), round(min(y0, y1), 2),
                              round(abs(x1 - x0), 2), round(abs(y1 - y0), 2)],
                "node_bbox": [round(n["cx"] - n["w"] / 2, 2), round(n["cy"] - n["h"] / 2, 2),
                              round(n["w"], 2), round(n["h"], 2)],
            }
            tb = measured[nid]["text_bbox"]
            nb = measured[nid]["node_bbox"]
            measured[nid]["overflow_pt"] = round(max(
                0.0, nb[0] - tb[0], nb[1] - tb[1],
                (tb[0] + tb[2]) - (nb[0] + nb[2]), (tb[1] + tb[3]) - (nb[1] + nb[3])), 2)
        except Exception:
            continue

    # Edge labels are measured too: a label wider than the gap between two nodes
    # gets clipped by a box outline, which is invisible in the spec but obvious
    # on the page. Reported instead of guessed.
    label_hits = []
    label_boxes = []
    for frm, to, artist in edge_labels:
        try:
            bb = artist.get_window_extent(renderer=renderer)
            (x0, y0) = inv.transform((bb.x0, bb.y0))
            (x1, y1) = inv.transform((bb.x1, bb.y1))
            box = [min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)]
        except Exception:
            continue
        for nid, n in layout["nodes"].items():
            if nid in (frm, to):
                continue
            nx, ny = n["cx"] - n["w"] / 2.0, n["cy"] - n["h"] / 2.0
            if (box[0] < nx + n["w"] and box[0] + box[2] > nx and
                    box[1] < ny + n["h"] and box[1] + box[3] > ny):
                label_hits.append("%s→%s 的标签压到 %s" % (frm, to, nid))
        label_boxes.append({"from": frm, "to": to,
                            "bbox": [round(v, 2) for v in box]})

    # ---- save ---------------------------------------------------------------
    written = {}
    base = os.path.join(outdir, stem)
    for fmt in formats:
        path = "%s.%s" % (base, fmt)
        kwargs = {"bbox_inches": None, "dpi": style["dpi"],
                  "facecolor": style["background"]}
        if fmt == "svg":
            kwargs["format"] = "svg"
        if fmt == "png":
            kwargs["dpi"] = style["dpi"]
        fig.savefig(path, **kwargs)
        written[fmt] = path
    plt.close(fig)

    return {
        "formats": written,
        "font": {"family": ", ".join(family), "path": (font or {}).get("path"),
                 "verified": (font or {}).get("verified"),
                 "status": (font or {}).get("status", "ok")},
        "renderer": "matplotlib",
        "measured": measured,
        "edge_label_hits": label_hits,
        "edge_label_boxes": label_boxes,
        "canvas_pt": [round(canvas_w, 2), round(canvas_h, 2)],
    }
