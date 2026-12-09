"""Deterministic layered layout for relationship / mechanism / flow diagrams.

Why not Graphviz: the evaluator compares a Skill against a base agent on the same
budget, and an external binary cannot be assumed to exist. This is a small
Sugiyama-style pipeline written in pure Python:

  rank        longest path, back edges cut
  band        when compartments are declared, each compartment owns a contiguous
              rank range, so its container becomes a clean horizontal band instead
              of an overlapping box drawn around scattered nodes
  order       compartment-first, then barycentre (reduces edge crossings)
  place       centred per rank, gap shrunk before overflowing the canvas
  route       border ports spread per side; feedback / layer-skipping edges leave
              through a reserved right gutter and return over the top

Everything is absolute point coordinates, so any emitter can draw it without
re-deriving anything.
"""

from . import bio, geom

DASHED = ("translocation", "association")


def _is_membrane_group(spec, gid):
    """True when the node's compartment is drawn as a lipid bilayer."""
    for g in spec.get("groups") or []:
        if g["id"] == gid:
            return bool(g.get("bilayer"))
    return False


def encoding_value(spec, channel, key):
    """Measured value encoded on one glyph, keyed by node id or "from->to"."""
    block = (spec.get("encoding") or {}).get(channel) or {}
    values = block.get("values") or {}
    return values.get(str(key))


def encoding_range(spec, channel):
    block = (spec.get("encoding") or {}).get(channel) or {}
    values = [v for v in (block.get("values") or {}).values() if isinstance(v, (int, float))]
    if not values:
        return None
    return min(values), max(values)


def _line_height(size_pt):
    # Matplotlib renders a line at ~1.35x the point size including ascent+descent.
    # Estimating lower than that made every label overflow by ~1pt.
    return size_pt * 1.35


def _node_metrics(node, style):
    size = style["font_size_pt"]
    detail_size = size * 0.85
    max_text_w = node.get("max_width") or max(58.0, 22.0 * size)
    lines = geom.wrap_text(node["label"], max_text_w, size, bold=(node.get("emphasis") == "strong"))
    detail_lines = []
    if node.get("detail"):
        detail_lines = geom.wrap_text(node["detail"], max_text_w, detail_size)
    text_w = max([geom.text_width(l, size, node.get("emphasis") == "strong") for l in lines] +
                 [geom.text_width(l, detail_size) for l in detail_lines] + [10.0])
    w = text_w + 2 * style["node_pad_x"]
    h = len(lines) * _line_height(size) + 2 * style["node_pad_y"] + 1.0
    if detail_lines:
        h += len(detail_lines) * _line_height(detail_size) + 1.5
    if node["shape"] == "diamond":
        w *= 1.45
        h *= 1.5
    if node["shape"] == "ellipse":
        w *= 1.12
        h = max(h * 1.1, h + 4)
    return {"w": w, "h": h, "lines": lines, "detail_lines": detail_lines,
            "line_h": _line_height(size), "detail_h": _line_height(detail_size),
            "font": size, "detail_font": detail_size, "text_w": text_w}


def _graph_maps(spec):
    ids = [n["id"] for n in spec["nodes"]]
    out_edges = {nid: [] for nid in ids}
    in_edges = {nid: [] for nid in ids}
    for e in spec["edges"]:
        out_edges[e["from"]].append(e["to"])
        in_edges[e["to"]].append(e["from"])
    return ids, out_edges, in_edges


def _back_edges(spec):
    ids, out_edges, in_edges = _graph_maps(spec)
    colour = {nid: 0 for nid in ids}
    back = set()

    def dfs(root):
        stack = [(root, iter(out_edges[root]))]
        colour[root] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                colour[node] = 2
                stack.pop()
                continue
            if colour[nxt] == 1:
                back.add((node, nxt))
            elif colour[nxt] == 0:
                colour[nxt] = 1
                stack.append((nxt, iter(out_edges[nxt])))

    for nid in ids:
        if colour[nid] == 0:
            dfs(nid)
    return back, in_edges, out_edges


def _inhibitors_share_rank(spec, rank, back):
    """A pure inhibitor sits on its target's layer, not upstream of everything.

    A20 inhibiting TRAF2 has no incoming edge, so plain longest-path ranking puts
    it at the top of the figure, where it reads as an upstream stimulus. Moving it
    beside the target makes the T-bar a short horizontal stroke and states the
    relation the way the material does.
    """
    intra = [e for e in spec["edges"] if (e["from"], e["to"]) not in back]
    for nid in list(rank):
        outs = [e for e in intra if e["from"] == nid]
        ins = [e for e in intra if e["to"] == nid]
        if not ins and len(outs) == 1 and outs[0]["type"] in (
                "inhibition", "modification", "association"):
            rank[nid] = rank[outs[0]["to"]]
    return rank


def _global_ranks(spec, back):
    ids = [n["id"] for n in spec["nodes"]]
    rank = {nid: 0 for nid in ids}
    fwd = [e for e in spec["edges"] if (e["from"], e["to"]) not in back]
    for _ in range(len(ids) + 1):
        changed = False
        for e in fwd:
            cand = min(rank[e["from"]] + 1, len(ids))
            if cand > rank[e["to"]]:
                rank[e["to"]] = cand
                changed = True
        if not changed:
            break
    return _inhibitors_share_rank(spec, rank, back)


def _banded_ranks(spec, back):
    """Give each declared compartment a contiguous block of ranks.

    Compartments in a mechanism figure are horizontal bands, not boxes around
    whatever nodes happen to share a layer. Rank order follows the compartment's
    declared biological order; inside a compartment, its own flow decides.

    Returns None when banding is not justified (no groups, ungrouped nodes,
    duplicate order values) so the caller falls back to global ranking.
    """
    groups = spec.get("groups") or []
    if not groups:
        return None
    if any(not n.get("group") for n in spec["nodes"]):
        return None
    if len({g["order"] for g in groups}) != len(groups):
        return None
    known = {g["id"] for g in groups}
    if any(n["group"] not in known for n in spec["nodes"]):
        return None

    rank, offset = {}, 0
    for g in sorted(groups, key=lambda g: g["order"]):
        ids = [n["id"] for n in spec["nodes"] if n["group"] == g["id"]]
        if not ids:
            continue
        idset = set(ids)
        intra = [e for e in spec["edges"]
                 if e["from"] in idset and e["to"] in idset
                 and (e["from"], e["to"]) not in back]
        local = {nid: 0 for nid in ids}
        for _ in range(len(ids) + 1):
            changed = False
            for e in intra:
                cand = min(local[e["from"]] + 1, len(ids) - 1)
                if cand > local[e["to"]]:
                    local[e["to"]] = cand
                    changed = True
            if not changed:
                break
        # An inhibitor/modulator with no upstream inside the compartment reads as a
        # side input, not as a step in the chain. Placing it on its target's layer
        # keeps the main chain straight instead of detouring around it.
        for nid in ids:
            outs = [e for e in intra if e["from"] == nid]
            ins = [e for e in intra if e["to"] == nid]
            if not ins and len(outs) == 1 and outs[0]["type"] in (
                    "inhibition", "modification", "association"):
                local[nid] = local[outs[0]["to"]]
        for nid in ids:
            rank[nid] = offset + local[nid]
        offset += max(local.values()) + 1
    return rank


def _order(spec, rank, in_edges, back):
    by_rank = {}
    for n in spec["nodes"]:
        by_rank.setdefault(rank[n["id"]], []).append(n)

    group_order = {g["id"]: g["order"] for g in spec["groups"]}
    order = {}
    for r in sorted(by_rank):
        order[r] = sorted(by_rank[r], key=lambda n: (group_order.get(n.get("group"), 999),
                                                     n["id"]))
    pos = {}
    for r in order:
        for i, n in enumerate(order[r]):
            pos[n["id"]] = (r, i)

    for _ in range(2):
        for r in sorted(order):
            if r == 0:
                continue

            def key(n):
                preds = [p for p in in_edges.get(n["id"], [])
                         if (p, n["id"]) not in back and pos.get(p, (r, 0))[0] == r - 1]
                if not preds:
                    return (group_order.get(n.get("group"), 999), pos[n["id"]][1], n["id"])
                bc = sum(pos[p][1] for p in preds) / float(len(preds))
                return (group_order.get(n.get("group"), 999), bc, n["id"])
            order[r] = sorted(order[r], key=key)
            for i, n in enumerate(order[r]):
                pos[n["id"]] = (r, i)
    return order, pos


def _count_crossings(order, edges, pos):
    total = 0
    for r in sorted(order):
        layer_edges = [e for e in edges
                       if pos.get(e["from"], (-1, 0))[0] == r and pos.get(e["to"], (-1, 0))[0] == r + 1]
        for i in range(len(layer_edges)):
            for j in range(i + 1, len(layer_edges)):
                a, b = layer_edges[i], layer_edges[j]
                if (pos[a["from"]][1] - pos[b["from"]][1]) * (pos[a["to"]][1] - pos[b["to"]][1]) < 0:
                    total += 1
    return total


def layout(spec, style):
    """Build the full canvas. Pure function of (spec, style)."""
    notes = []
    pt_per_mm = 72.0 / 25.4
    canvas_w = style["width_mm"] * pt_per_mm
    margin = style["margin"]
    title = spec.get("title") or ""
    title_h = (style["title_size_pt"] * 1.6) if title else 0.0

    metrics = {n["id"]: _node_metrics(n, style) for n in spec["nodes"]}
    back, in_edges, out_edges = _back_edges(spec)
    rank_banded = _banded_ranks(spec, back)
    banded = rank_banded is not None
    rank = rank_banded if banded else _global_ranks(spec, back)

    order, pos = _order(spec, rank, in_edges, back)

    # Feedback / layer-skipping edges get a reserved right-hand gutter, otherwise
    # they cut straight through every node between their endpoints.
    long_span = {(e["from"], e["to"]) for e in spec["edges"]
                 if abs(rank[e["to"]] - rank[e["from"]]) >= 2}
    gutter = 30.0 if (back or long_span) else 0.0

    # Gap between two neighbours on the same layer must fit the edge label that
    # will be drawn between them, otherwise the text is squeezed onto the boxes.
    same_rank_edges = {}
    for e in spec["edges"]:
        ra, rb = rank[e["from"]], rank[e["to"]]
        if ra == rb and e["label"]:
            same_rank_edges[tuple(sorted((e["from"], e["to"])))] = e["label"]

    rank_gaps, rank_w = {}, {}
    for r, nodes_r in order.items():
        ids_r = [n["id"] for n in nodes_r]
        gaps = []
        for i in range(len(ids_r) - 1):
            label = same_rank_edges.get(tuple(sorted((ids_r[i], ids_r[i + 1]))))
            need = style["node_gap"]
            if label:
                # The em table is tuned for prose, and long latin words set in the
                # real font run wider; 1.3 keeps the label off both boxes.
                need = max(need, geom.text_width(label, style["font_size_pt"] * 0.8) * 1.3
                           + 12.0)
            gaps.append(need)
        rank_gaps[r] = gaps
        rank_w[r] = sum(metrics[n["id"]]["w"] for n in nodes_r) + sum(gaps)
    widest = max(rank_w.values()) if rank_w else 0.0

    # A declared width is a submission requirement (single/double column), so it is
    # honoured exactly. Only when the author never named a width may the canvas
    # tighten to the content -- a bare chain on a 170 mm page wastes the page.
    fit = None
    if style.get("fit_width", True) and not style.get("width_explicit"):
        needed = widest + 2 * margin + gutter + 8.0
        target = max(needed, 80.0 * pt_per_mm)  # single-column journal floor
        if target < canvas_w:
            fit = round(canvas_w - target, 1)
            canvas_w = target

    avail_w = canvas_w - 2 * margin - gutter
    if widest > avail_w:
        # Shrink every gap proportionally (but never below 8pt) before overflowing.
        excess = widest - avail_w
        total_gap = sum(sum(g) for g in rank_gaps.values()) or 1.0
        ratio = max(0.0, 1.0 - excess / total_gap)
        for r in rank_gaps:
            rank_gaps[r] = [max(8.0, g * ratio) for g in rank_gaps[r]]
        rank_w = {r: sum(metrics[n["id"]]["w"] for n in order[r]) + sum(rank_gaps[r])
                  for r in order}
        widest = max(rank_w.values()) if rank_w else 0.0
        notes.append("layer gaps shrunk by %.0f%% so the widest layer fits %.0fpt"
                     % ((1 - ratio) * 100, canvas_w))
        if widest > avail_w:
            notes.append("content still wider than canvas (%.0f > %.0f pt)" % (widest, avail_w))

    # ---- vertical placement, extra gap when the compartment changes ----------
    has_bands = banded and bool(spec["groups"])
    cursor = margin + title_h + (10.0 if has_bands else (16.0 if gutter else 0.0))
    nodes = {}
    layers = []
    rank_group = {}
    prev_group = None
    for r in sorted(order):
        gid = order[r][0].get("group")
        if has_bands and prev_group is not None and gid != prev_group:
            cursor += 12.0
        prev_group = gid
        rank_group[r] = gid
        heights = [metrics[n["id"]]["h"] for n in order[r]]
        rank_h = max(heights) if heights else 0.0
        x = margin + (avail_w - rank_w[r]) / 2.0
        gaps_r = rank_gaps.get(r) or []
        for idx, n in enumerate(order[r]):
            m = metrics[n["id"]]
            nodes[n["id"]] = {
                "id": n["id"], "label": n["label"], "detail": n.get("detail", ""),
                "kind": n["kind"], "shape": n["shape"], "group": n.get("group"),
                "emphasis": n.get("emphasis", "normal"),
                "italic": bool(n.get("italic")),
                "span_membrane": bool(bio.kind_spec(n["kind"])["membrane"]
                                      and _is_membrane_group(spec, n.get("group"))),
                "value": n.get("value"), "value_text": n.get("value_text") or "",
                "enc_fill": encoding_value(spec, "fill", n["id"]),
                "enc_size": encoding_value(spec, "size", n["id"]),
                "cx": x + m["w"] / 2.0, "cy": cursor + rank_h / 2.0,
                "w": m["w"], "h": m["h"],
                "lines": m["lines"], "detail_lines": m["detail_lines"],
                "line_h": m["line_h"], "detail_h": m["detail_h"],
                "font": m["font"], "detail_font": m["detail_font"],
                "text_w": m["text_w"], "rank": r,
                "fill_role": n.get("fill_role", "primary"),
                "source": n.get("source"),
            }
            x += m["w"] + (gaps_r[idx] if idx < len(gaps_r) else style["node_gap"])
        layers.append({"rank": r, "y": cursor, "h": rank_h,
                       "count": len(order[r]), "group": gid})
        cursor += rank_h + style["rank_gap"]
    content_bottom = cursor - style["rank_gap"]

    # ---- compartment containers ---------------------------------------------
    groups = []
    if has_bands:
        by_group = {}
        for r, gid in rank_group.items():
            if gid:
                by_group.setdefault(gid, []).append(r)
        for g in spec["groups"]:
            if g["id"] not in by_group:
                notes.append("group %r has no placed member; band not drawn" % g["id"])
                continue
            members = [n for n in nodes.values() if n["group"] == g["id"]]
            y0 = min(n["cy"] - n["h"] / 2.0 for n in members) - 13.0
            y1 = max(n["cy"] + n["h"] / 2.0 for n in members) + 6.0
            groups.append({"id": g["id"], "label": g["label"],
                           "x": margin - 4.0, "y": y0, "w": avail_w + 8.0, "h": y1 - y0,
                           "members": [m["id"] for m in members], "band": True,
                           "bilayer": bool(g.get("bilayer")),
                           "kind": g.get("kind") or "compartment"})
    else:
        group_pad = 8.0
        for g in spec["groups"]:
            members = [nodes[n["id"]] for n in spec["nodes"]
                       if n.get("group") == g["id"] and n["id"] in nodes]
            if not members:
                notes.append("group %r has no placed member; container not drawn" % g["id"])
                continue
            x0 = min(m["cx"] - m["w"] / 2.0 for m in members) - group_pad
            x1 = max(m["cx"] + m["w"] / 2.0 for m in members) + group_pad
            y0 = min(m["cy"] - m["h"] / 2.0 for m in members) - group_pad - 11.0
            y1 = max(m["cy"] + m["h"] / 2.0 for m in members) + group_pad * 0.6
            groups.append({"id": g["id"], "label": g["label"], "x": x0, "y": y0,
                           "w": x1 - x0, "h": y1 - y0,
                           "members": [m["id"] for m in members], "band": False,
                           "bilayer": bool(g.get("bilayer")),
                           "kind": g.get("kind") or "compartment"})

    # ---- edges ---------------------------------------------------------------
    edges = []
    side_use = {}

    def pick_sides(a, b):
        dx = b["cx"] - a["cx"]
        dy = b["cy"] - a["cy"]
        if a["rank"] == b["rank"]:
            return ("right", "left") if dx >= 0 else ("left", "right")
        if abs(dy) >= abs(dx) * 0.45:
            return ("bottom", "top") if dy > 0 else ("top", "bottom")
        return ("right", "left") if dx > 0 else ("left", "right")

    def port(node, side, frac):
        w, h, cx, cy = node["w"], node["h"], node["cx"], node["cy"]
        if node["shape"] in ("diamond", "ellipse", "hexagon"):
            frac = 0.5  # a slanted side has no flat span to slide the port along
        if side == "bottom":
            return cx + (frac - 0.5) * w * 0.62, cy + h / 2.0
        if side == "top":
            return cx + (frac - 0.5) * w * 0.62, cy - h / 2.0
        if side == "right":
            return cx + w / 2.0, cy + (frac - 0.5) * h * 0.62
        return cx - w / 2.0, cy + (frac - 0.5) * h * 0.62

    min_rank = min(n["rank"] for n in nodes.values()) if nodes else 0
    gx = margin + avail_w + 13.0

    for e in spec["edges"]:
        a, b = nodes.get(e["from"]), nodes.get(e["to"])
        if not a or not b:
            continue
        s_side, t_side = pick_sides(a, b)
        k = side_use.get((a["id"], s_side), 0)
        k2 = side_use.get((b["id"], t_side), 0)
        probe0 = port(a, s_side, _frac(k))
        probe_tip = geom.box_intersection(b, probe0[0], probe0[1])
        blocked = any(_hits(probe0, probe_tip, n)
                      for nid, n in nodes.items() if nid not in (a["id"], b["id"]))
        use_channel = (e["from"], e["to"]) in back or (blocked and gutter)

        if use_channel:
            side_use[(a["id"], s_side)] = k + 1
            is_back = (e["from"], e["to"]) in back
            # A feedback edge leaves from the right flank; an edge diverted only
            # because it was blocked keeps the side it was already aiming for.
            start = (a["cx"] + a["w"] / 2.0, a["cy"]) if is_back else probe0
            # Same-rank neighbours sit between the source and the gutter, so a
            # straight run to the gutter would strike through their boxes. Detour
            # through the inter-rank gap first.
            hop = None
            if _run_hits(start, (gx, start[1]), nodes, (a["id"], b["id"])):
                hop = a["cy"] + a["h"] / 2.0 + 9.0
            siblings = [n for n in nodes.values()
                        if n["rank"] == b["rank"] and n["id"] != b["id"]
                        and n["cx"] - n["w"] / 2.0 > b["cx"] + b["w"] / 2.0]
            if siblings and b["rank"] == min_rank:
                lane_y = (min(g["y"] for g in groups) - 6.0) if groups else margin + 4.0
                lane_y = max(lane_y, margin + 2.0)
                tip = (b["cx"], b["cy"] - b["h"] / 2.0)
                points = [start, (gx, a["cy"]), (gx, lane_y), (b["cx"], lane_y), tip]
                entry = "top-channelled"
            elif siblings:
                lane_y = b["cy"] + b["h"] / 2.0 + 13.0
                tip = (b["cx"], b["cy"] + b["h"] / 2.0)
                points = [start, (gx, a["cy"]), (gx, lane_y), (b["cx"], lane_y), tip]
                entry = "bottom-channelled"
            elif hop is not None:
                tip = (b["cx"] + b["w"] / 2.0, b["cy"])
                points = [start, (start[0], hop), (gx, hop), (gx, b["cy"]), tip]
                entry = "gap-channelled"
            else:
                tip = (b["cx"] + b["w"] / 2.0, b["cy"])
                points = [start, (gx, a["cy"]), (gx, b["cy"]), tip]
                entry = "right-channelled"
        else:
            side_use[(a["id"], s_side)] = k + 1
            side_use[(b["id"], t_side)] = k2 + 1
            points = [probe0, probe_tip]
            tip = probe_tip
            entry = "%s->%s" % (s_side, t_side)

        ev = bio.evidence(e.get("evidence"))
        edges.append({
            "from": e["from"], "to": e["to"], "type": e["type"], "label": e["label"],
            "source": e["source"], "p0": points[0], "p1": points[-2], "tip": tip,
            "points": points,
            # a gutter-routed loop spends most of its length on the vertical run;
            # its label belongs near the source, not on the page margin
            "label_pos": _midpoint(points, 0.22 if ((e["from"], e["to"]) in back
                                                    or entry.endswith("channelled"))
                                   else 0.58),
            "entry": entry,
            "glyph": e.get("glyph") or bio.relation(e["type"])["glyph"],
            "badge": e.get("badge"), "known": e.get("known", True),
            "evidence": ev["tier"], "dash": ev["dash"],
            "width_scale": (encoding_value(spec, "width", "%s->%s" % (e["from"], e["to"]))
                            if encoding_value(spec, "width", "%s->%s" % (e["from"], e["to"]))
                            is not None else encoding_value(spec, "width", e["from"])),
            "dashed": bool(ev["dash"]) or e["type"] in DASHED,
            "back": (e["from"], e["to"]) in back,
            "same_rank": a["rank"] == b["rank"],
        })

    # A label that drifts into the right gutter is clipped by the page edge: the
    # reader then sees half a word and cannot tell what the feedback loop means.
    for e in edges:
        if not e.get("label"):
            continue
        lx, ly = e.get("label_pos") or (0.0, 0.0)
        half = geom.text_width(e["label"], style["font_size_pt"] * 0.8) / 2.0 + 3.0
        lo = margin + half
        hi = canvas_w - margin - half
        if hi > lo:
            e["label_pos"] = (min(max(lx, lo), hi), ly)
        else:
            e["label_pos"] = (canvas_w / 2.0, ly)

    # ---- legend --------------------------------------------------------------
    legend = {"items": [], "x": margin, "y": 0.0, "w": 0.0, "h": 0.0}
    if style["show_legend"]:
        from .spec import derive_legend
        items = derive_legend(spec)
        if items:
            legend.update(_layout_legend(items, style, margin, avail_w))

    # ---- annotations: conditions, doses, time points -------------------------
    # These are declared facts (10 ng/mL, 6 h) that belong on the figure, not only
    # in the evidence table. Drawn as a footnote block under the diagram.
    note = {"lines": [], "x": margin, "y": 0.0, "w": avail_w, "h": 0.0,
            "size_pt": round(max(6.5, style["font_size_pt"] * 0.8), 2)}
    ann_texts = [a["text"] for a in spec["annotations"] if a.get("text")]
    if ann_texts:
        note["lines"] = geom.wrap_text("；".join(ann_texts), note["w"], note["size_pt"])
        note["h"] = len(note["lines"]) * note["size_pt"] * 1.4
    note_h = note["h"] + (13.0 if note["lines"] else 0.0)

    legend_h = (legend["h"] + 12.0) if legend["items"] else 0.0
    canvas_h = content_bottom + note_h + legend_h + margin
    if style["height_mm"]:
        canvas_h = max(canvas_h, style["height_mm"] * pt_per_mm)
    if note["lines"]:
        note["y"] = canvas_h - margin - legend_h - note["h"] - 1.0
    if legend["items"]:
        legend["y"] = canvas_h - margin - legend["h"]

    return {
        "canvas": {"w": canvas_w, "h": canvas_h},
        "title": title,
        "title_pos": (canvas_w / 2.0, margin + style["title_size_pt"] * 1.05),
        "nodes": nodes,
        "groups": groups,
        "edges": edges,
        "note": note,
        "legend": legend,
        "layers": layers,
        "banded": has_bands,
        "encoding_ranges": {ch: encoding_range(spec, ch) for ch in ("fill", "width", "size")
                            if encoding_range(spec, ch)},
        "diagnostics": {
            "ranks": {str(k): len(v) for k, v in order.items()},
            "crossings": _count_crossings(order, spec["edges"], pos),
            "back_edges": sorted("%s->%s" % pair for pair in back),
            "routed_edges": sorted("%s->%s" % (e["from"], e["to"]) for e in edges
                                      if e["entry"].endswith("channelled")),
            "banded_compartments": has_bands,
            "widest_rank_pt": round(widest, 1),
            "canvas_pt": [round(canvas_w, 1), round(canvas_h, 1)],
            "width_fitted_pt": fit,
        },
        "notes": notes,
    }


def _run_hits(p0, p1, nodes, skip_ids):
    """True when the segment crosses a node box other than the two endpoints."""
    return any(_hits(p0, p1, n) for nid, n in nodes.items() if nid not in skip_ids)


def _hits(p0, p1, node, pad=1.0):
    """True when the segment passes through the node box (Liang-Barsky)."""
    x0, y0 = node["cx"] - node["w"] / 2 - pad, node["cy"] - node["h"] / 2 - pad
    x1, y1 = node["cx"] + node["w"] / 2 + pad, node["cy"] + node["h"] / 2 + pad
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


def _midpoint(points, frac=0.58):
    """Point at `frac` of the polyline length, for edge labels.

    Not 0.5: two branches leaving the same decision node share a midpoint region,
    and their labels ("合格"/"不合格") then collide. Sliding them past the middle
    along their own paths separates them.
    """
    if len(points) == 2:
        (x0, y0), (x1, y1) = points
        return (x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac)
    segs = [(points[i], points[i + 1]) for i in range(len(points) - 1)]
    lengths = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in segs]
    total = sum(lengths) or 1.0
    target = total * frac
    run = 0.0
    for (a, b), seg_len in zip(segs, lengths):
        if run + seg_len >= target and seg_len > 0:
            r = (target - run) / seg_len
            return (a[0] + (b[0] - a[0]) * r, a[1] + (b[1] - a[1]) * r)
        run += seg_len
    return points[-1]


def _frac(k):
    """Port offset sequence 0.5, 0.28, 0.72, 0.12, 0.88 ... keeps arrows legible."""
    seq = [0.5, 0.28, 0.72, 0.12, 0.88, 0.40, 0.60]
    return seq[k % len(seq)]


def _layout_legend(items, style, margin, avail_w):
    size = style["font_size_pt"] * 0.92
    sample_w = 16.0
    gap = 18.0
    row_h = size * 1.9
    x, y = margin, 0.0
    placed, rows = [], 0
    max_x = margin
    for it in items:
        # 1.12 on the estimated width: the em table is tuned for prose and long
        # Latin words set in the real font run wider, which made the last word of
        # one legend entry touch the next swatch.
        w = sample_w + 4.0 + geom.text_width(it["label"], size) * 1.12
        if x + w > margin + avail_w and x > margin:
            rows += 1
            x = margin
            y += row_h
        # every field travels with the item: the emitters read glyph/badge/dash/
        # outline from here, and dropping them silently degraded the legend to
        # "arrow + text" for relations that are not arrows.
        placed.append(dict(it, x=x, y=row_h * rows + size, w=w))
        x += w + gap
        max_x = max(max_x, x - gap)
    return {"items": placed, "x": margin, "y": 0.0,
            "w": max_x - margin, "h": row_h * (rows + 1)}
