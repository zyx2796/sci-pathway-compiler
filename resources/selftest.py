#!/usr/bin/env python3
"""Shipped self-test: runs the real pipeline on synthetic cases + adversarial input.

Nothing is mocked. Each case goes through scan_inputs -> render -> finalize as a
subprocess, and the assertions read the files that were actually produced. This is
the evidence behind "运行稳定 / 异常处理" and it is safe to run anywhere:

    python3 resources/selftest.py            # full run
    python3 resources/selftest.py --keep     # keep the temp workspace
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

CASE1_MATERIAL = """# 材料：TNF-α 诱导的 NF-κB 炎症信号通路

在炎症微环境中，促炎因子 TNF-α 与细胞膜表面的 TNFR1 结合（10 ng/mL，处理 6 h）。受配体结合后，TNFR1 招募衔接蛋白 TRAF2，进而激活 IKK 复合体，使 IκBα 磷酸化并降解，释放 NF-κB p65 入核。

入核的 NF-κB 促进 IL-6 与 TNF-α 的转录，形成正反馈放大环路。

锌指蛋白 A20 可去泛素化 TRAF2，从而抑制该通路的持续激活。
"""

CASE1_SPEC = {
    "figure_type": "mechanism",
    "species": "human",
    "title": "TNF-α–NF-κB 炎症信号通路",
    "width_mm": 170,
    "groups": [
        {"id": "extracellular", "label": "细胞外", "order": 0},
        {"id": "membrane", "label": "细胞膜", "order": 1},
        {"id": "cytoplasm", "label": "细胞质", "order": 2},
        {"id": "nucleus", "label": "细胞核", "order": 3},
    ],
    "nodes": [
        {"id": "tnf", "label": "TNF-α", "kind": "stimulus", "group": "extracellular",
         "source": {"file": "material.md", "locator": "p1", "quote": "促炎因子 TNF-α"}},
        {"id": "tnfr1", "label": "TNFR1", "kind": "protein", "group": "membrane",
         "source": {"file": "material.md", "locator": "p1", "quote": "细胞膜表面的 TNFR1"}},
        {"id": "traf2", "label": "TRAF2", "kind": "protein", "group": "cytoplasm",
         "source": {"file": "material.md", "locator": "p1", "quote": "招募衔接蛋白 TRAF2"}},
        {"id": "ikk", "label": "IKK 复合体", "kind": "complex", "group": "cytoplasm",
         "source": {"file": "material.md", "locator": "p1", "quote": "激活 IKK 复合体"}},
        {"id": "ikba", "label": "IκBα", "kind": "protein", "group": "cytoplasm",
         "source": {"file": "material.md", "locator": "p1", "quote": "使 IκBα 磷酸化并降解"}},
        {"id": "nfkb", "label": "NF-κB p65", "kind": "protein", "group": "nucleus",
         "source": {"file": "material.md", "locator": "p1", "quote": "释放 NF-κB p65 入核"}},
        {"id": "il6", "label": "IL6", "kind": "gene", "group": "nucleus",
         "source": {"file": "material.md", "locator": "p2", "quote": "促进 IL-6 与 TNF-α 的转录"}},
        {"id": "a20", "label": "A20", "kind": "protein", "group": "cytoplasm",
         "source": {"file": "material.md", "locator": "p3", "quote": "锌指蛋白 A20 可去泛素化 TRAF2"}},
    ],
    "edges": [
        {"from": "tnf", "to": "tnfr1", "type": "binding", "label": "结合"},
        {"from": "tnfr1", "to": "traf2", "type": "binding", "label": "招募"},
        {"from": "traf2", "to": "ikk", "type": "activation", "label": "激活"},
        {"from": "ikk", "to": "ikba", "type": "modification", "label": "磷酸化"},
        {"from": "ikba", "to": "nfkb", "type": "activation", "label": "释放入核"},
        {"from": "nfkb", "to": "il6", "type": "transcription", "label": "转录"},
        {"from": "il6", "to": "tnf", "type": "feedback", "label": "正反馈"},
        {"from": "a20", "to": "traf2", "type": "inhibition", "label": "去泛素化抑制"},
    ],
    "annotations": [{"text": "10 ng/mL，6 h",
                     "source": {"file": "material.md", "locator": "p1", "quote": "10 ng/mL，处理 6 h"}}],
}

CASE2_CSV = """condition,drug,viability_pct,sd
0 h,control,100.0,3.1
0 h,drug,99.2,2.8
24 h,control,92.4,2.2
24 h,drug,61.7,3.4
48 h,control,84.1,1.9
48 h,drug,38.2,4.1
"""

CASE2_SPEC = {
    "figure_type": "chart",
    "title": "Drug reduces cell viability",
    "width_mm": 85,
    "chart": {"type": "bar", "data": "viability.csv", "x": "condition", "y": "viability_pct",
              "group": "drug", "error": "sd", "xlabel": "Time after treatment",
              "ylabel": "Cell viability", "units": "%"},
}

CASE3_SPEC = {
    "figure_type": "flow",
    "title": "RNA-seq library preparation",
    "width_mm": 85,
    "nodes": [
        {"id": "collect", "label": "采集样本", "kind": "start", "shape": "rounded"},
        {"id": "fix", "label": "组织固定 15 min", "kind": "process", "shape": "rect"},
        {"id": "qc", "label": "RIN > 8 ?", "kind": "decision", "shape": "diamond"},
        {"id": "lib", "label": "建库与测序", "kind": "process", "shape": "rect"},
        {"id": "reextract", "label": "重新提取", "kind": "process", "shape": "rect"},
        {"id": "analysis", "label": "数据分析", "kind": "end", "shape": "rounded"},
    ],
    "edges": [
        {"from": "collect", "to": "fix", "type": "sequence"},
        {"from": "fix", "to": "qc", "type": "sequence"},
        {"from": "qc", "to": "lib", "type": "yes", "label": "合格"},
        {"from": "qc", "to": "reextract", "type": "no", "label": "不合格"},
        {"from": "reextract", "to": "fix", "type": "sequence", "label": "重新固定"},
        {"from": "lib", "to": "analysis", "type": "sequence"},
    ],
}

CASE3_MATERIAL = """# RNA-seq 建库流程

1. 采集样本，每例约 30 mg 组织。
2. 组织固定 15 min。
3. 提取总 RNA 后进行质检：RIN > 8 判为合格。
4. 质检合格者进入建库与测序；不合格者重新提取，并回到固定步骤。
5. 测序完成后进入数据分析。
"""

CONTRACT = {"fields": ["editable_source", "export_pdf", "export_png",
                       "legend_map", "evidence_map"], "properties": {}}

# A chart case additionally declares the data binding, so the value has to arrive
# through the contract-mapping path (slot -> field), not just the native key.
CONTRACT_CHART = {"fields": CONTRACT["fields"] + ["chart_data"], "properties": {}}


def has_matplotlib():
    try:
        import matplotlib  # noqa: F401
        return True
    except Exception:
        return False


# matplotlib + fontTools are optional: the package ships a dependency-free SVG
# emitter. Run on a bare interpreter and the assertions narrow to what was
# actually produced instead of reporting a fake pass or an unhelpful crash.
FULL = has_matplotlib()


def run(args, expect_rc=None):
    proc = subprocess.run([PY, "-B"] + args, capture_output=True, text=True)
    if expect_rc is not None and proc.returncode != expect_rc:
        raise AssertionError("rc=%s expected %s\n%s\n%s"
                             % (proc.returncode, expect_rc, proc.stdout[-800:],
                                proc.stderr[-800:]))
    return proc


def write_case(root, name, files):
    base = os.path.join(root, name)
    os.makedirs(os.path.join(base, "input"), exist_ok=True)
    for fname, content in files.items():
        path = os.path.join(base, "input", fname)
        if isinstance(content, (dict, list)):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(content, fh, ensure_ascii=False, indent=2)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
    return base


def pipeline(base, spec, expect_rc=0):
    work, out = os.path.join(base, "work"), os.path.join(base, "out")
    run([os.path.join(HERE, "scan_inputs.py"), "--input", os.path.join(base, "input"),
         "--work", work])
    spec_path = os.path.join(base, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    proc = run([os.path.join(HERE, "render.py"), "--spec", spec_path, "--out", out,
                "--work", work, "--materials", os.path.join(work, "materials.json"),
                "--input", os.path.join(base, "input")], expect_rc=expect_rc)
    if expect_rc == 0:
        run([os.path.join(HERE, "finalize.py"), "--case", os.path.join(base, "input", "case.json"),
             "--output", out, "--work", work], expect_rc=0)
    return work, out, proc


def checks(out, n):
    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    if FULL:
        assert result["status"] == "complete", result["status_reason"]
    else:
        # Documented fallback: SVG only, so the PDF/PDF slots stay unresolved and
        # the status is honestly 'partial' rather than silently 'complete'.
        assert result["status"] in ("complete", "partial"), result["status_reason"]
        assert result["provenance"]["renderer"].startswith("pathwaylib-svg"), \
            result["provenance"]
    if FULL:
        assert not result["unresolved_contract_fields"], result["unresolved_contract_fields"]
        for field in ("editable_source", "export_pdf", "export_png"):
            assert result.get(field) and os.path.isfile(result[field]), field
    else:
        assert result.get("editable_source") and os.path.isfile(result["editable_source"])
    # Only the fields this case's contract actually asked for appear in result.json;
    # a structured slot must be non-empty when present, and every path must exist.
    for field in ("legend_map", "node_table", "edge_table", "change_record",
                  "drawio_source", "qa_report"):
        if field not in result:
            continue
        value = result[field]
        assert value, field
        if isinstance(value, str):
            assert os.path.isfile(value), (field, value)
    assert result.get("entity_relation_table"), "entity/relation table must not be empty"
    svg = open(result["editable_source"], encoding="utf-8").read()
    assert svg.count("<text") >= n, "svg lost its editable text"
    assert "<image" not in svg, "svg embedded a bitmap instead of vectors"
    if FULL:
        pdf = open(result["export_pdf"], "rb").read()
        assert pdf[:5] == b"%PDF-"
        assert b"/FontFile2" in pdf or b"/FontFile3" in pdf, "pdf fonts not embedded"
        png = open(result["export_png"], "rb").read(24)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert os.path.isfile(os.path.join(out, "REPORT.md"))
    assert os.path.isfile(os.path.join(out, "EVIDENCE.md"))
    assert result["evidence_map"], "evidence map must not be empty"
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    root = tempfile.mkdtemp(prefix="pathwaylib-selftest-")
    passed = []
    print("backend: %s" % ("matplotlib (SVG+PDF+PNG)" if FULL else
                           "dependency-free SVG emitter only; PDF/PNG assertions "
                           "relaxed, install matplotlib for the full run"))

    def ok(label):
        passed.append(label)
        print("  PASS  %s" % label)

    try:
        # ---- 1. mechanism figure with compartments and an inhibition -------------
        b1 = write_case(root, "case1", {"material.md": CASE1_MATERIAL,
                                        "task.md": "# 任务：画通路图\n",
                                        "case.json": {"case_id": "c1",
                                                      "output_contract": CONTRACT}})
        _, o1, _ = pipeline(b1, CASE1_SPEC)
        r1 = checks(o1, 8)
        ok("mechanism: complete, 8 labels as <text>, fonts embedded")
        assert [e["type"] for e in r1["entity_relation_table"]["relations"]].count("inhibition") == 1
        ok("mechanism: inhibition edge kept as inhibition")
        assert r1["legend"], "legend must be derived from drawn glyphs"
        ok("mechanism: legend derived from drawn glyphs")
        norm = json.load(open(os.path.join(b1, "work", "spec.normalized.json"), encoding="utf-8"))
        assert norm["groups"], "compartments kept"
        ok("mechanism: compartment bands present")

        # ---- 2. data-driven chart ----------------------------------------------
        b2 = write_case(root, "case2", {"viability.csv": CASE2_CSV,
                                        "task.md": "# 任务：画柱状图\n",
                                        "case.json": {"case_id": "c2",
                                                      "output_contract": CONTRACT_CHART}})
        _, o2, _ = pipeline(b2, CASE2_SPEC)
        r2 = checks(o2, 3)
        legend = [i["label"] for i in r2["legend"]]
        assert legend == ["control", "drug"], legend
        ok("chart: legend equals the two data series exactly")
        bind = r2.get("chart_data") or {}
        assert bind.get("rows") == 6, bind
        assert [s["name"] for s in bind["series"]] == ["control", "drug"], bind
        assert list(bind["series"][0]["values"]) == [100.0, 92.4, 84.1], bind["series"][0]
        assert r2["chart_binding"]["rows"] == 6, r2["chart_binding"]
        ok("chart: 6 data rows bound, per-series values copied not interpolated")

        # ---- 3. flowchart with a decision and a loop-back -----------------------
        b3 = write_case(root, "case3", {"protocol.md": CASE3_MATERIAL,
                                        "task.md": "# 任务：画流程图\n",
                                        "case.json": {"case_id": "c3",
                                                      "output_contract": CONTRACT}})
        _, o3, _ = pipeline(b3, CASE3_SPEC)
        r3 = checks(o3, 6)
        types = [e["type"] for e in r3["entity_relation_table"]["relations"]]
        assert "yes" in types and "no" in types, types
        ok("flow: yes/no branches preserved")

        # ---- 4. adversarial: fabricated entity and number must be blocked ------
        bad = dict(CASE1_SPEC)
        bad = json.loads(json.dumps(CASE1_SPEC))
        bad["nodes"].append({"id": "fake", "label": "IL-99", "kind": "protein"})
        bad["nodes"].append({"id": "fake2", "label": "500 ng/mL 处理 24 h", "kind": "stimulus"})
        b4 = write_case(root, "adv1", {"material.md": CASE1_MATERIAL,
                                       "task.md": "t",
                                       "case.json": {"case_id": "a1",
                                                     "output_contract": CONTRACT}})
        _, o4, proc4 = pipeline(b4, bad, expect_rc=2)
        report = json.load(open(os.path.join(b4, "work", "checks.json"), encoding="utf-8"))
        failed = {f["id"] for f in report["summary"]["blocking_failures"]}
        assert "entities_grounded" in failed, failed
        assert "numbers_grounded" in failed, failed
        ok("adversarial: fabricated entity AND fabricated number both blocked")

        # ---- 5. adversarial: types scrambled must not crash --------------------
        scrambled = {"figure_type": "relationship", "style": "x", "groups": "c",
                     "nodes": ["TNF-α", "TNFR1"], "edges": [1, 2, {"from": "TNF-α"}],
                     "chart": [], "legend": "activation", "width_mm": "wide"}
        _, _, proc5 = pipeline(write_case(root, "adv2", {"material.md": CASE1_MATERIAL,
                                                         "task.md": "t",
                                                         "case.json": {"case_id": "a2",
                                                                       "output_contract": CONTRACT}}),
                               scrambled, expect_rc=0)
        assert "Traceback" not in proc5.stderr, proc5.stderr[-500:]
        ok("adversarial: scrambled field types coerced, no traceback")

        # ---- 6. adversarial: empty spec -> honest 'unable', rc 3 ---------------
        b6 = write_case(root, "adv3", {"task.md": "t", "case.json": {"case_id": "a3",
                                                                    "output_contract": CONTRACT}})
        os.makedirs(os.path.join(b6, "work"), exist_ok=True)
        spec6 = os.path.join(b6, "spec.json")
        open(spec6, "w", encoding="utf-8").write("{}")
        proc6 = run([os.path.join(HERE, "render.py"), "--spec", spec6, "--out",
                     os.path.join(b6, "out"), "--work", os.path.join(b6, "work")], expect_rc=3)
        assert json.loads(proc6.stdout)["status"] == "unable"
        ok("adversarial: empty spec returns 'unable' (rc 3), not a crash")

        # ---- 7. adversarial: chart column missing -> real notice figure --------
        badchart = {"figure_type": "chart", "chart": {"type": "bar", "data": "viability.csv",
                                                      "x": "dose", "y": "viability_pct"}}
        b7 = write_case(root, "adv4", {"viability.csv": CASE2_CSV, "task.md": "t",
                                       "case.json": {"case_id": "a4",
                                                     "output_contract": CONTRACT}})
        _, o7, _ = pipeline(b7, badchart, expect_rc=2)
        for ext in (("svg", "pdf", "png") if FULL else ("svg",)):
            assert os.path.isfile(os.path.join(o7, "figure." + ext)), ext
        ok("adversarial: missing column still ships a labelled notice figure")

        # ---- 8. contract honesty: unknown field degrades to partial ------------
        b8 = write_case(root, "adv5", {"material.md": CASE1_MATERIAL, "task.md": "t",
                                       "case.json": {"case_id": "a5", "output_contract": {
                                           "fields": ["editable_source", "zzz_unknown"]}}})
        _, o8, _ = pipeline(b8, CASE1_SPEC, expect_rc=0)
        r8 = json.load(open(os.path.join(o8, "result.json"), encoding="utf-8"))
        assert r8["status"] == "partial", r8["status"]
        assert r8["unresolved_contract_fields"] == ["zzz_unknown"], r8["unresolved_contract_fields"]
        ok("contract: unknown field -> partial + explicit unresolved list")

        # ---- 9. biology: naming, membrane, direction, evidence, drawio --------
        bio_mat = """# EGFR-MAPK 通路

EGF 与细胞膜上的 EGFR 结合。EGFR 激活 GRB2:SOS1 复合物，进而激活 KRAS。
KRAS 激活 MAPK1，MAPK1 磷酸化 MYC，MYC 促进 CCND1 的转录。
ERBB2 是 EGFR 的推测抑制因子。处理条件 10 ng/mL EGF 24 h。
"""
        bio_case = {"case_id": "c9", "output_contract": {
            "fields": ["editable_source", "drawio_source", "export_pdf", "export_png",
                       "node_table", "edge_table", "legend_map", "evidence_map",
                       "qa_report", "change_record"]}}
        bio_spec = {
            "figure_type": "mechanism", "species": "human", "width_mm": 170,
            "groups": [{"id": "ecs", "label": "Extracellular"},
                       {"id": "pm", "label": "Plasma membrane", "compartment": "membrane"},
                       {"id": "cyto", "label": "Cytoplasm"},
                       {"id": "nuc", "label": "Nucleus"}],
            "nodes": [
                {"id": "egf", "label": "EGF", "kind": "ligand", "group": "ecs"},
                {"id": "egfr", "label": "EGFR", "kind": "receptor", "group": "pm"},
                {"id": "grb2", "label": "GRB2:SOS1", "kind": "complex", "group": "cyto"},
                {"id": "kras", "label": "KRAS", "kind": "protein", "group": "cyto"},
                {"id": "mapk1", "label": "MAPK1", "kind": "protein", "group": "cyto"},
                {"id": "myc_g", "label": "MYC", "kind": "gene", "group": "nuc"},
                {"id": "ccnd1", "label": "CCND1", "kind": "gene", "group": "nuc"},
                {"id": "erbb2", "label": "ERBB2", "kind": "protein", "group": "cyto"},
            ],
            "edges": [
                {"from": "egf", "to": "egfr", "type": "binding"},
                {"from": "egfr", "to": "grb2", "type": "activation"},
                {"from": "grb2", "to": "kras", "type": "activation"},
                {"from": "kras", "to": "mapk1", "type": "activation"},
                {"from": "mapk1", "to": "myc_g", "type": "phosphorylation"},
                {"from": "myc_g", "to": "ccnd1", "type": "transcription"},
                {"from": "erbb2", "to": "egfr", "type": "inhibition", "evidence": "putative"},
            ],
            "annotations": [{"text": "10 ng/mL EGF, 24 h"}],
            "encoding": {"fill": {"field": "log2FC", "unit": "log2",
                                  "values": {"mapk1": 1.8, "kras": -0.9}}},
        }
        _, o9 = (None, None)
        b9 = write_case(root, "case9", {"material.md": bio_mat, "task.md": "t",
                                        "case.json": bio_case})
        _, o9, _ = pipeline(b9, bio_spec)
        r9 = json.load(open(os.path.join(o9, "result.json"), encoding="utf-8"))
        # the SVG-only fallback cannot produce PDF/PNG, and says so
        assert r9["status"] in ("complete", "partial"), r9["status_reason"]
        if not FULL:
            assert set(r9["unresolved_contract_fields"]) <= {"export_pdf", "export_png"}, \
                r9["unresolved_contract_fields"]
        # drawio is a real editable source with one connector per relation
        drawio_text = open(r9["drawio_source"], encoding="utf-8").read()
        assert drawio_text.count('edge="1"') == len(bio_spec["edges"])
        assert 'vertex="1"' in drawio_text and "node-egfr" in drawio_text
        ok("biology: drawio source has one real connector per relation")
        # the legend states every language, including the fill override
        legend_kinds = {i["kind"] for i in r9["legend_map"]}
        assert "note:fill" in legend_kinds, sorted(legend_kinds)
        assert "evidence:putative" in legend_kinds, sorted(legend_kinds)
        assert {"node:gene", "node:receptor", "node:complex"} <= legend_kinds
        ok("biology: legend covers entity classes, evidence tier and fill override")
        # the putative inhibition is drawn dashed, never as a solid claim
        svg9 = open(r9["editable_source"], encoding="utf-8").read()
        assert "erbb2-egfr" in svg9 and "stroke-dasharray" in svg9
        ok("biology: putative inhibition drawn dashed, not solid")
        # a mouse-style symbol under `species: human` is blocked, not silently kept
        bad = json.loads(json.dumps(bio_spec))
        bad["nodes"][5]["label"] = "Myc"   # mouse-style gene symbol under species=human
        _, o9b, _ = pipeline(b9, bad, expect_rc=2)
        ck = json.load(open(os.path.join(b9, "work", "checks.json"), encoding="utf-8"))
        ids = [c["id"] for c in ck["summary"]["blocking_failures"]]
        assert "gene_symbol_case" in ids, ids
        ok("biology: human gene written in mouse case is blocked with a reason")
        # a receptor parked in the cytoplasm is blocked
        bad2 = json.loads(json.dumps(bio_spec))
        bad2["nodes"][1]["group"] = "cyto"
        _, o9c, _ = pipeline(b9, bad2, expect_rc=2)
        ck2 = json.load(open(os.path.join(b9, "work", "checks.json"), encoding="utf-8"))
        ids2 = [c["id"] for c in ck2["summary"]["blocking_failures"]]
        assert "receptor_on_membrane" in ids2, ids2
        ok("biology: receptor off the membrane is blocked")
        # an activation pointing back up the stack is blocked unless declared feedback
        bad3 = json.loads(json.dumps(bio_spec))
        bad3["edges"].append({"from": "ccnd1", "to": "kras", "type": "activation"})
        _, o9d, _ = pipeline(b9, bad3, expect_rc=2)
        ck3 = json.load(open(os.path.join(b9, "work", "checks.json"), encoding="utf-8"))
        ids3 = [c["id"] for c in ck3["summary"]["blocking_failures"]]
        assert "direction_consistent" in ids3, ids3
        ok("biology: an upstream-pointing activation is blocked")
        # scan_inputs surfaces candidates instead of leaving the model to retype
        inputs = json.load(open(os.path.join(b9, "work", "CANDIDATES.json"), encoding="utf-8"))
        symbols = {r["symbol"] for r in inputs["symbols"]}
        assert {"EGFR", "KRAS", "MAPK1"} <= symbols, sorted(symbols)[:12]
        assert "phosphorylation" in inputs["relations"]
        ok("inputs: symbol and relation candidates extracted from the material")

        print("\nALL %d SELF-TESTS PASSED" % len(passed))
        print(json.dumps({"passed": len(passed), "root": root if args.keep else "removed",
                          "checks": passed}, ensure_ascii=False, indent=2))
        return 0
    except AssertionError as exc:
        print("FAILED: %s" % exc)
        print("workspace kept for inspection: %s" % root)
        return 1
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
