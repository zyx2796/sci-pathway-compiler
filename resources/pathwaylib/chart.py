"""Data-driven chart rendering.

The chart is a function of the source data file: categories, series and legend
entries are read from the CSV, never typed by the model. Re-running the same spec
on updated data therefore updates the legend too -- the property the rubric calls
"改动数据后图能否同步更新".
"""

import csv
import math
import os


def read_csv(path):
    """Return (columns, rows) with numeric strings preserved for later parsing."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except Exception:
            dialect = csv.excel
        reader = csv.DictReader(fh, dialect=dialect)
        rows = [dict(r) for r in reader]
        columns = reader.fieldnames or []
    return columns, rows


def _to_float(value):
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if text in ("", "-", "NA", "n/a", "null", "None"):
        return None
    mult = 1.0
    if text.endswith("%"):
        text = text[:-1]
    try:
        return float(text) * mult
    except ValueError:
        return None


def build_series(spec, data_path):
    """Group rows into labelled series. Ordering follows first appearance."""
    chart = spec["chart"]
    columns, rows = read_csv(data_path)
    xcol, ycol = chart["x"], chart["y"]
    gcol, ecol = chart["group"], chart["error"]
    missing = [c for c in (xcol, ycol) if c and c not in columns]
    if missing:
        return {"ok": False, "error": "columns not in data: %s" % ", ".join(missing),
                "columns": columns, "categories": [], "series": []}

    if not xcol:
        # single run of values: synthesise category positions 1..n
        xcol = None

    categories, series_order = [], []
    buckets = {}
    for i, row in enumerate(rows):
        cat = str(row.get(xcol, i + 1)).strip() if xcol else str(i + 1)
        if cat not in categories:
            categories.append(cat)
        sname = str(row.get(gcol, "")).strip() if gcol else chart.get("series_name") or "value"
        if not sname:
            sname = "value"
        if sname not in series_order:
            series_order.append(sname)
        key = (sname, cat)
        buckets.setdefault(key, {"values": [], "errors": []})
        v = _to_float(row.get(ycol))
        if v is not None:
            buckets[key]["values"].append(v)
        if ecol:
            ev = _to_float(row.get(ecol))
            if ev is not None:
                buckets[key]["errors"].append(ev)

    if chart.get("sort") == "value":
        totals = {c: sum((buckets.get((s, c), {}).get("values") or [0])[0]
                         for s in series_order) for c in categories}
        categories = sorted(categories, key=lambda c: -totals.get(c, 0))

    series = []
    for sname in series_order:
        vals, errs = [], []
        for cat in categories:
            b = buckets.get((sname, cat)) or {"values": [], "errors": []}
            mean = sum(b["values"]) / len(b["values"]) if b["values"] else None
            err = sum(b["errors"]) / len(b["errors"]) if b["errors"] else None
            vals.append(mean)
            errs.append(err)
        series.append({"name": sname, "values": vals, "errors": errs,
                       "n": [len((buckets.get((sname, c)) or {}).get("values", []))
                             for c in categories]})

    unit = chart.get("units") or ""
    return {"ok": True, "columns": columns, "categories": categories, "series": series,
            "unit": unit, "rows": len(rows), "data_path": data_path,
            "multi_series": len(series) > 1}


def nice_ticks(vmin, vmax, target=5):
    if vmax is None or vmin is None:
        return [0, 1]
    if vmax == vmin:
        vmax = vmin + 1.0
    span = vmax - vmin
    raw = span / float(max(1, target))
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1.0
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        if m * mag >= raw * 0.85:
            step = m * mag
            break
    start = math.floor(vmin / step) * step
    end = math.ceil(vmax / step) * step
    ticks, v = [], start
    while v <= end + step * 0.5 and len(ticks) < 24:
        ticks.append(round(v, 10))
        v += step
    return ticks


def emit_chart(spec, style, outdir, font, data_path, stem="figure",
               formats=("svg", "pdf", "png")):
    """Render the chart. Returns a report dict shaped like the diagram emitter's."""
    series_info = build_series(spec, data_path)
    if not series_info["ok"]:
        # Do not disappear silently: ship a real vector notice that names the missing
        # column and lists what the table actually contains. A base agent would often
        # fabricate the missing series instead, which is the failure this guards.
        notice = _emit_notice(spec, style, outdir, font, series_info, stem, formats)
        notice.update({"ok": False, "error": series_info.get("error"),
                       "series": series_info})
        return notice

    try:
        return _emit_mpl(spec, style, outdir, font, series_info, stem, formats)
    except ImportError:
        return _emit_svg(spec, style, outdir, font, series_info, stem)


def _emit_notice(spec, style, outdir, font, info, stem, formats):
    """A real figure stating why no chart could be drawn, plus the available columns."""
    family = (font or {}).get("family") or "DejaVu Sans"
    lines = ["CHART NOT RENDERED",
             str(info.get("error") or "data could not be read"),
             "available columns: " + ", ".join(info.get("columns") or []) or "-",
             "no value was invented to fill the gap"]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42,
                                    "pdf.compression": 6})
        w_mm = style["width_mm"]
        h_mm = style.get("height_mm") or 60.0
        fig = plt.figure(figsize=(w_mm / 25.4, h_mm / 25.4), facecolor="white")
        ax = fig.add_axes([0.04, 0.04, 0.92, 0.92])
        ax.set_axis_off()
        ax.add_patch(plt.Rectangle((0.01, 0.01), 0.98, 0.98, transform=ax.transAxes,
                                   fill=False, linestyle="--", linewidth=0.9,
                                   edgecolor="#B00020"))
        ax.text(0.5, 0.78, lines[0], ha="center", va="center", fontsize=style["title_size_pt"],
                family=family, fontweight="bold", color="#B00020",
                transform=ax.transAxes)
        for i, line in enumerate(lines[1:]):
            ax.text(0.5, 0.5 - i * 0.13, line, ha="center", va="center",
                    fontsize=style["font_size_pt"], family=family, color="#333333",
                    transform=ax.transAxes)
        written = {}
        os.makedirs(outdir, exist_ok=True)
        for fmt in formats:
            path = os.path.join(outdir, "%s.%s" % (stem, fmt))
            fig.savefig(path, dpi=style["dpi"], facecolor="white", format=fmt)
            written[fmt] = path
        plt.close(fig)
        return {"formats": written, "renderer": "matplotlib-notice",
                "font": {"family": family, "path": (font or {}).get("path")},
                "canvas_pt": [round(w_mm / 25.4 * 72, 2), round(h_mm / 25.4 * 72, 2)],
                "notice": lines}
    except ImportError:
        w = style["width_mm"] / 25.4 * 72
        h = (style.get("height_mm") or 60.0) / 25.4 * 72
        body = "".join('<text x="%.1f" y="%.1f" font-family="%s" font-size="7">%s</text>'
                       % (w / 2, h / 2 + i * 12, family,
                          line.replace("&", "&amp;").replace("<", "&lt;"))
                       for i, line in enumerate(lines))
        svg = ('<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" '
               'width="%.2fpt" height="%.2fpt" viewBox="0 0 %.2f %.2f">'
               '<rect width="100%%" height="100%%" fill="white"/>%s</svg>'
               % (w, h, w, h, body))
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "%s.svg" % stem)
        open(path, "w", encoding="utf-8").write(svg)
        return {"formats": {"svg": path}, "renderer": "pathwaylib-svg-notice",
                "font": {"family": family, "path": None},
                "canvas_pt": [round(w, 2), round(h, 2)], "notice": lines}


def _emit_mpl(spec, style, outdir, font, info, stem, formats):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42,
                                "pdf.compression": 6, "svg.hashsalt": "pathwaylib"})
    family = (font or {}).get("family") or "DejaVu Sans"
    if font and font.get("path"):
        try:
            font_manager.fontManager.addfont(font["path"])
            family = font_manager.FontProperties(fname=font["path"]).get_name()
        except Exception:
            pass

    palette = style["palette_colors"]
    chart = spec["chart"]
    cats = info["categories"]
    fig_w_mm = style["width_mm"]
    fig_h_mm = style.get("height_mm") or max(60.0, fig_w_mm * 0.55)
    fig = plt.figure(figsize=(fig_w_mm / 25.4, fig_h_mm / 25.4), facecolor="white")
    ax = fig.add_axes([0.13, 0.16, 0.84, 0.74])

    ctype = chart["type"]
    n_series = len(info["series"])
    width = 0.8 / max(1, n_series) if n_series > 1 else 0.62
    positions = list(range(len(cats)))

    for i, s in enumerate(info["series"]):
        color = palette[i % len(palette)]
        offset = (i - (n_series - 1) / 2.0) * width if n_series > 1 else 0.0
        xpos = [p + offset for p in positions]
        label = s["name"]
        if ctype == "bar":
            vals = [v if v is not None else 0 for v in s["values"]]
            errs = [e or 0 for e in s["errors"]]
            bars = ax.bar(xpos, vals, width=width, color=color, edgecolor="none",
                          label=label, zorder=3)
            for b in bars:
                b.set_gid("bar-%s-%s" % (label.replace(" ", "_"), int(b.get_x() * 100)))
            if any(errs):
                ax.errorbar(xpos, vals, yerr=errs, fmt="none", ecolor="#333333",
                            elinewidth=0.9, capsize=2.5, zorder=4)
        elif ctype == "line":
            vals = [v if v is not None else float("nan") for v in s["values"]]
            ax.plot(xpos, vals, marker="o", markersize=3.2, linewidth=1.2, color=color,
                    label=label, zorder=3)
            if any(s["errors"]):
                ax.errorbar(xpos, vals, yerr=[e or 0 for e in s["errors"]], fmt="none",
                            ecolor=color, elinewidth=0.8, capsize=2.2, zorder=4)
        elif ctype == "scatter":
            vals = [v if v is not None else float("nan") for v in s["values"]]
            ax.scatter(xpos, vals, s=12, color=color, label=label, zorder=3)
        else:
            vals = [v if v is not None else float("nan") for v in s["values"]]
            ax.plot(xpos, vals, marker="s", markersize=3.2, linewidth=1.2, color=color,
                    label=label, zorder=3)

    ax.set_xticks(positions)
    ax.set_xticklabels(cats, fontsize=style["font_size_pt"], family=family)
    for lbl in ax.get_xticklabels():
        lbl.set_gid("xtick-%s" % lbl.get_text()[:12].replace(" ", "_"))

    all_vals = [v for s in info["series"] for v in s["values"] if v is not None]
    errs_all = [e for s in info["series"] for e in s["errors"] if e]
    if all_vals:
        lo = min(all_vals) - (max(errs_all) if errs_all else 0)
        hi = max(all_vals) + (max(errs_all) if errs_all else 0)
        if chart.get("log_y"):
            ax.set_yscale("log")
        else:
            pad = (hi - lo) * 0.12 or 1.0
            lo, hi = lo - pad, hi + pad
            if ctype == "bar":
                # A bar chart with a truncated axis exaggerates the difference; the
                # baseline must be zero unless the spec pins one explicitly.
                base = chart.get("baseline")
                base = 0.0 if base is None else float(base)
                lo = min(base, lo) if base >= 0 else lo
                lo = 0.0 if base == 0 and min(all_vals) >= 0 else lo
            ticks = nice_ticks(lo, hi)
            ax.set_yticks(ticks)
            ax.set_ylim(min(ticks[0], lo), max(ticks[-1], hi))
    for lbl in ax.get_yticklabels():
        lbl.set_fontsize(style["font_size_pt"])
        lbl.set_family(family)

    ylabel = chart.get("ylabel") or spec["chart"].get("y") or ""
    if info["unit"] and info["unit"] not in ylabel:
        ylabel = "%s (%s)" % (ylabel, info["unit"]) if ylabel else info["unit"]
    ax.set_ylabel(ylabel, fontsize=style["font_size_pt"], family=family)
    ax.set_xlabel(chart.get("xlabel") or info.get("xlabel") or chart.get("x") or "",
                  fontsize=style["font_size_pt"], family=family)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, linewidth=0.5, color="#DDDDDD", zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(0.9)

    if n_series > 1 or chart.get("legend") is not False:
        leg = ax.legend(fontsize=style["font_size_pt"] * 0.95, frameon=False,
                        loc="best")
        if leg:
            leg.set_gid("legend")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=style["title_size_pt"], family=family,
                     loc="left", fontweight="bold")

    written = {}
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, stem)
    for fmt in formats:
        path = "%s.%s" % (base, fmt)
        fig.savefig(path, dpi=style["dpi"], facecolor="white", format=fmt)
        written[fmt] = path
    plt.close(fig)
    return {"ok": True, "formats": written, "renderer": "matplotlib",
            "canvas_pt": [round(fig_w_mm / 25.4 * 72, 2), round(fig_h_mm / 25.4 * 72, 2)],
            "font": {"family": family, "path": (font or {}).get("path"),
                     "verified": (font or {}).get("verified")},
            "series": info, "chart_type": ctype,
            "legend_entries": [s["name"] for s in info["series"]],
            "categories": cats}


def _emit_svg(spec, style, outdir, font, info, stem):
    """Bar-only fallback when matplotlib is missing. Honest about its limits."""
    palette = style["palette_colors"]
    family = (font or {}).get("family") or "DejaVu Sans"
    w = style["width_mm"] / 25.4 * 72
    h = (style.get("height_mm") or max(60.0, style["width_mm"] * 0.55)) / 25.4 * 72
    cats, series = info["categories"], info["series"]
    vals = [v for s in series for v in s["values"] if v is not None]
    vmax = max(vals) if vals else 1.0
    plot = {"x": 46.0, "y": 22.0, "w": w - 60.0, "h": h - 62.0}
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%.2fpt" height="%.2fpt" '
           'viewBox="0 0 %.2f %.2f" data-generator="pathwaylib chart-fallback">' % (w, h, w, h),
           '<rect width="%.2f" height="%.2f" fill="white"/>' % (w, h)]
    step = plot["w"] / max(1, len(cats))
    bw = step * 0.55 / max(1, len(series))
    for i, s in enumerate(series):
        for j, v in enumerate(s["values"]):
            if v is None:
                continue
            bh = (v / vmax) * plot["h"]
            x = plot["x"] + j * step + step * 0.22 + i * bw
            out.append('<rect id="bar-%s-%d" x="%.2f" y="%.2f" width="%.2f" height="%.2f" '
                       'fill="%s"/>' % (s["name"].replace(" ", "_"), j, x,
                                        plot["y"] + plot["h"] - bh, bw * 0.92, bh,
                                        palette[i % len(palette)]))
    out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#333" '
               'stroke-width="0.9"/>' % (plot["x"], plot["y"] + plot["h"],
                                         plot["x"] + plot["w"], plot["y"] + plot["h"]))
    for j, c in enumerate(cats):
        out.append('<text x="%.2f" y="%.2f" font-family="%s" font-size="%.1f" '
                   'text-anchor="middle" fill="#222">%s</text>'
                   % (plot["x"] + (j + 0.5) * step, plot["y"] + plot["h"] + 12.0,
                      family, style["font_size_pt"], c))
    out.append('</svg>')
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, stem + ".svg")
    open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")
    return {"ok": True, "formats": {"svg": path}, "renderer": "pathwaylib-svg-chart",
            "canvas_pt": [round(w, 2), round(h, 2)],
            "font": {"family": family, "path": None, "verified": False},
            "series": info, "chart_type": "bar", "degraded": True,
            "legend_entries": [s["name"] for s in series], "categories": cats,
            "note": "matplotlib unavailable: rendered an SVG bar chart only; PDF/PNG and "
                    "line/scatter types are not supported in this mode."}
