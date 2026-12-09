#!/usr/bin/env python3
"""Reverse lookup: figure element -> spec entry -> source sentence.

A reviewer's question is always the same one: "what is this arrow, and where does
the paper say it?" This CLI answers it without opening the spec by hand.

    python3 traced.py --work /app/work --element node:egfr
    python3 traced.py --work /app/work --element edge:egfr->kras
    python3 traced.py --work /app/work --label EGFR
    python3 traced.py --work /app/work --list edges
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathwaylib import bio


def read(path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--element", default="", help="node:<id> or edge:<from>-><to>")
    ap.add_argument("--label", default="", help="match by visible text")
    ap.add_argument("--list", default="", choices=["", "nodes", "edges", "legend"])
    args = ap.parse_args(argv)

    spec = read(os.path.join(args.work, "spec.normalized.json"), {})
    materials = read(os.path.join(args.work, "materials.json"), {})
    joined = materials.get("joined") or "\n".join((materials.get("texts") or {}).values())

    nodes = spec.get("nodes") or []
    edges = spec.get("edges") or []

    if args.list == "nodes":
        for n in nodes:
            print("%-14s %-22s %-10s %s" % (n["id"], n["label"], n["kind"],
                                            n.get("group") or "-"))
        return 0
    if args.list == "edges":
        for e in edges:
            rec = bio.relation(e["type"])
            print("%-14s -> %-14s %-16s %-6s %s" % (e["from"], e["to"], e["type"],
                                                    rec["glyph"], e.get("evidence") or "strong"))
        return 0
    if args.list == "legend":
        for item in spec.get("legend") or []:
            print("%-24s %s" % (item["kind"], item["label"]))
        return 0

    target_kind, ident = (args.element.split(":", 1) + [""])[:2] if args.element else ("", "")

    found = []
    if target_kind == "node" or args.label:
        for n in nodes:
            if (ident and n["id"] == ident) or (args.label and n["label"] == args.label):
                found.append(("node", n))
    if target_kind == "edge":
        for e in edges:
            if "%s->%s" % (e["from"], e["to"]) == ident or e["to"] == ident:
                found.append(("edge", e))

    if not found:
        print(json.dumps({"error": "no element matched",
                          "element": args.element, "label": args.label,
                          "hint": "run --list nodes / --list edges first"}, ensure_ascii=False))
        return 2

    out = []
    for kind, item in found:
        src = item.get("source") or {}
        quote = src.get("quote") or ""
        out.append({
            "element": ("node:" + item["id"]) if kind == "node" else
                       ("edge:%s->%s" % (item["from"], item["to"])),
            "label": item.get("label") or item.get("type"),
            "kind": item.get("kind") or item.get("type"),
            "relation": bio.relation(item["type"])["label"] if kind == "edge" else None,
            "glyph": bio.relation(item["type"])["glyph"] if kind == "edge" else None,
            "evidence": item.get("evidence") if kind == "edge" else None,
            "compartment": item.get("group"),
            "source_file": src.get("file"),
            "locator": src.get("locator"),
            "quote": quote,
            "quote_found_in_material": (quote.lower() in joined.lower()) if quote else None,
        })
    print(json.dumps(out if len(out) > 1 else out[0], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
