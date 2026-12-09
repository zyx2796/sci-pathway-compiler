"""Biological vocabulary: entity kinds, interaction semantics, evidence tiers.

Nothing here draws. This module is the single source of truth for the words a
mechanism figure can use, so the spec parser, the layouts, both emitters and the
validator cannot drift apart: a relation that exists here is drawn with one
glyph, coloured one way, and legend-labelled one way everywhere.

The vocabulary follows the conventions reviewers actually check:

* genes are written in italics, proteins in roman (``TP53`` vs *TP53* rules);
* human symbols are all-caps, mouse/rat symbols are Title case, so a case
  error is a species error, not a typo;
* a complex is written with a colon (``NFKB1:RELA``) and a family with slashes
  (``AKT1/2/3``) -- both keep their punctuation instead of being "cleaned";
* activation (arrowhead) and inhibition (T-bar) are different claims, and a
  modification (P, Ub, Me, Ac) is a third;
* an interaction the source does not settle is drawn dotted and labelled
  "putative", never solid.
"""

# --------------------------------------------------------------------------
# entity kinds
# --------------------------------------------------------------------------
# shape / italic / legend text / colour slot / whether it sits on a membrane
ENTITY_KINDS = {
    "gene":        {"shape": "rounded", "italic": True,  "slot": 0,
                    "label": "Gene (italic symbol)", "membrane": False},
    "protein":     {"shape": "rounded", "italic": False, "slot": 1,
                    "label": "Protein", "membrane": False},
    "complex":     {"shape": "rounded", "italic": False, "slot": 2,
                    "label": "Protein complex (A:B)", "membrane": False},
    "receptor":    {"shape": "hexagon", "italic": False, "slot": 3,
                    "label": "Receptor (membrane-spanning)", "membrane": True},
    "channel":     {"shape": "hexagon", "italic": False, "slot": 3,
                    "label": "Ion channel / transporter", "membrane": True},
    "transporter": {"shape": "hexagon", "italic": False, "slot": 3,
                    "label": "Transporter", "membrane": True},
    "ligand":      {"shape": "ellipse", "italic": False, "slot": 4,
                    "label": "Ligand / growth factor", "membrane": False},
    "stimulus":    {"shape": "ellipse", "italic": False, "slot": 4,
                    "label": "Stimulus / input signal", "membrane": False},
    "molecule":    {"shape": "ellipse", "italic": False, "slot": 4,
                    "label": "Molecule", "membrane": False},
    "metabolite":  {"shape": "ellipse", "italic": False, "slot": 4,
                    "label": "Metabolite / small molecule", "membrane": False},
    "drug":        {"shape": "rect",    "italic": False, "slot": 4,
                    "label": "Drug / inhibitor", "membrane": False},
    "rna":         {"shape": "rounded", "italic": True,  "slot": 0,
                    "label": "RNA (italic)", "membrane": False},
    "mirna":       {"shape": "rounded", "italic": True,  "slot": 0,
                    "label": "miRNA", "membrane": False},
    "cell_type":   {"shape": "ellipse", "italic": False, "slot": 5,
                    "label": "Cell type", "membrane": False},
    "organelle":   {"shape": "rounded", "italic": False, "slot": 5,
                    "label": "Organelle", "membrane": False},
    "process":     {"shape": "rounded", "italic": False, "slot": 6,
                    "label": "Process / phenotype", "membrane": False},
    "phenotype":   {"shape": "rounded", "italic": False, "slot": 6,
                    "label": "Phenotype", "membrane": False},
    "compartment": {"shape": "rect",    "italic": False, "slot": 7,
                    "label": "Compartment", "membrane": False},
    "entity":      {"shape": "rounded", "italic": False, "slot": 1,
                    "label": "Entity (type not stated)", "membrane": False},
    "note":        {"shape": "note",    "italic": False, "slot": 7,
                    "label": "Note", "membrane": False},
    "data":        {"shape": "cylinder", "italic": False, "slot": 7,
                    "label": "Data / measurement", "membrane": False},
}

# kinds that are drawn as a plain rounded box when the author was not specific
GENERIC_KINDS = ("entity", "note", "data", "process", "phenotype")

MEMBRANE_KINDS = tuple(k for k, v in ENTITY_KINDS.items() if v["membrane"])

ITALIC_KINDS = tuple(k for k, v in ENTITY_KINDS.items() if v["italic"])


# --------------------------------------------------------------------------
# interaction semantics
# --------------------------------------------------------------------------
# glyph families (implemented once per emitter):
#   arrow          plain arrowhead  -> "causes / activates / leads to"
#   tbar           T-bar            -> "inhibits / blocks / represses"
#   bar            line + dot       -> "binds / associates (no direction)"
#   dashed_arrow   dashed + head    -> "translocates / indirect / requires"
#   dashed_tbar    dashed + T-bar   -> "putative inhibition"
#   badge          arrow + badge    -> post-translational modification
#   loop           arrow with a returning lane -> feedback
RELATION_TYPES = {
    "activation":      {"glyph": "arrow",        "label": "Activation / promotes", "color": 0},
    "inhibition":      {"glyph": "tbar",         "label": "Inhibition / blocks",   "color": 1},
    "binding":         {"glyph": "bar",          "label": "Binding / interaction", "color": 2},
    "association":     {"glyph": "bar",          "label": "Association (direction unknown)", "color": 2},
    "modification":    {"glyph": "badge",        "label": "Post-translational modification", "color": 0},
    "phosphorylation": {"glyph": "badge",        "badge": "P",  "label": "Phosphorylation (P)", "color": 0},
    "ubiquitination":  {"glyph": "badge",        "badge": "Ub", "label": "Ubiquitination (Ub)", "color": 0},
    "methylation":     {"glyph": "badge",        "badge": "Me", "label": "Methylation (Me)", "color": 0},
    "acetylation":     {"glyph": "badge",        "badge": "Ac", "label": "Acetylation (Ac)", "color": 0},
    "cleavage":        {"glyph": "badge",        "badge": "✂",  "label": "Cleavage", "color": 0},
    "translocation":   {"glyph": "dashed_arrow", "label": "Translocation / transport", "color": 3},
    "secretion":       {"glyph": "dashed_arrow", "label": "Secretion / release", "color": 3},
    "transcription":   {"glyph": "arrow",        "label": "Transcriptional activation", "color": 0},
    "translation":     {"glyph": "arrow",        "label": "Translation", "color": 0},
    "degradation":     {"glyph": "arrow",        "label": "Degradation", "color": 1},
    "indirect":        {"glyph": "dashed_arrow", "label": "Indirect / inferred", "color": 3},
    "feedback":        {"glyph": "loop",         "label": "Feedback loop", "color": 1},
    "sequence":        {"glyph": "arrow",        "label": "Next step", "color": 0},
    "flow":            {"glyph": "arrow",        "label": "Flow", "color": 0},
    "containment":     {"glyph": "containment",  "label": "Contains", "color": 7},
    "yes":             {"glyph": "arrow",        "label": "Yes", "color": 0},
    "no":              {"glyph": "tbar",         "label": "No", "color": 1},
}

# relations that legitimately point "upstream" (against the compartment order)
UPWARD_OK = ("feedback", "translocation", "secretion", "indirect", "containment")

# relations that carry no direction claim -- the topology check must skip them
UNDIRECTED = ("binding", "association", "containment")


# --------------------------------------------------------------------------
# evidence tiers
# --------------------------------------------------------------------------
EVIDENCE_TIERS = {
    "strong":   {"dash": None,        "dotted": False, "label": "Strong evidence (direct experiment)"},
    "moderate": {"dash": "6 3",       "dotted": False, "label": "Moderate evidence"},
    "weak":     {"dash": "3 3",       "dotted": False, "label": "Weak evidence"},
    "putative": {"dash": "1.5 2.5",   "dotted": False, "label": "Putative / predicted"},
    "unknown":  {"dash": "1.5 2.5",   "dotted": False, "label": "Relation not settled by the source"},
}
DEFAULT_EVIDENCE = "strong"


# --------------------------------------------------------------------------
# compartments
# --------------------------------------------------------------------------
# canonical order for the usual cell-biology stack; an author may override
# `order`, and any unknown compartment name simply sorts after these.
COMPARTMENT_PRESETS = {
    "extracellular": {"label": "Extracellular space", "order": 1},
    "blood":         {"label": "Blood / circulation", "order": 1},
    "lumen":         {"label": "Lumen", "order": 1},
    "membrane":      {"label": "Plasma membrane", "order": 2, "bilayer": True},
    "surface":       {"label": "Cell surface", "order": 2, "bilayer": True},
    "cytoplasm":     {"label": "Cytoplasm", "order": 3},
    "cytosol":       {"label": "Cytosol", "order": 3},
    "mitochondria":  {"label": "Mitochondrion", "order": 3},
    "er":            {"label": "Endoplasmic reticulum", "order": 3},
    "golgi":         {"label": "Golgi apparatus", "order": 3},
    "endosome":      {"label": "Endosome", "order": 3},
    "lysosome":      {"label": "Lysosome", "order": 3},
    "nucleus":       {"label": "Nucleus", "order": 4},
    "nuclear":       {"label": "Nucleus", "order": 4},
    "chromatin":     {"label": "Chromatin", "order": 5},
    "tissue":        {"label": "Tissue", "order": 0},
}


COMPARTMENT_ALIASES = {
    "pm": "membrane", "mem": "membrane", "plasmamembrane": "membrane",
    "cellmembrane": "membrane", "细胞膜": "membrane", "质膜": "membrane",
    "cyt": "cytoplasm", "cyto": "cytoplasm", "cytosol": "cytosol",
    "细胞质": "cytoplasm", "胞质": "cytoplasm",
    "nuc": "nucleus", "nu": "nucleus", "细胞核": "nucleus", "核内": "nucleus",
    "ecs": "extracellular", "ext": "extracellular", "细胞外": "extracellular",
    "mito": "mitochondria", "线粒体": "mitochondria",
    "内质网": "er", "高尔基体": "golgi", "溶酶体": "lysosome", "内体": "endosome",
    "染色体": "chromatin", "组织": "tissue", "血液": "blood",
}


def compartment(name):
    """Resolve a compartment id, label or free phrase to (label, order, bilayer).

    Case authors do not agree on identifiers: the same band arrives as ``pm``,
    ``plasma membrane``, ``Plasma_membrane`` or 细胞膜. Matching on the compacted
    phrase (plus a small alias table) keeps the canonical stacking order -- and the
    bilayer rendering -- working for all of them, without letting an unrelated word
    such as "whatever" match a two-letter compartment key.
    """
    from re import sub
    raw = (name or "").strip()
    key = sub(r"[\s_\-]+", " ", raw.lower())
    compact = key.replace(" ", "")
    for candidate in (compact, key):
        target = COMPARTMENT_ALIASES.get(candidate)
        if target:
            preset = COMPARTMENT_PRESETS[target]
            return preset["label"], preset["order"], bool(preset.get("bilayer"))
        if candidate in COMPARTMENT_PRESETS:
            preset = COMPARTMENT_PRESETS[candidate]
            return preset["label"], preset["order"], bool(preset.get("bilayer"))
    if compact:
        for name_key, value in COMPARTMENT_PRESETS.items():
            if len(name_key) >= 4 and name_key in compact:
                return value["label"], value["order"], bool(value.get("bilayer"))
    return raw or "Other", 99, False


# --------------------------------------------------------------------------
# glyph resolution (used by every emitter and by the legend)
# --------------------------------------------------------------------------
def relation(name):
    """Return the drawing recipe for a relation type, with a safe fallback."""
    key = (name or "").strip().lower()
    spec = RELATION_TYPES.get(key)
    if not spec:
        return {"type": key or "unspecified", "glyph": "arrow", "label": key or "Relation",
                "color": 7, "badge": "?", "known": False}
    out = dict(spec)
    out["type"] = key
    out["known"] = True
    out.setdefault("badge", None)
    return out


def evidence(name):
    key = (name or "").strip().lower()
    tier = EVIDENCE_TIERS.get(key) or EVIDENCE_TIERS[DEFAULT_EVIDENCE]
    out = dict(tier)
    out["tier"] = key if key in EVIDENCE_TIERS else DEFAULT_EVIDENCE
    out["declared"] = key in EVIDENCE_TIERS
    return out


def relation_label(name):
    return relation(name)["label"]


# --------------------------------------------------------------------------
# naming rules
# --------------------------------------------------------------------------
SPECIES_RULES = {
    "human":     {"gene_case": "upper", "example": "TP53", "protein_case": "upper"},
    "mouse":     {"gene_case": "title", "example": "Tp53", "protein_case": "upper"},
    "rat":       {"gene_case": "title", "example": "Tp53", "protein_case": "upper"},
    "zebrafish": {"gene_case": "lower", "example": "tp53", "protein_case": "upper"},
    "yeast":     {"gene_case": "upper", "example": "TP53", "protein_case": "upper"},
    "drosophila": {"gene_case": "title", "example": "Tp53", "protein_case": "title"},
}


def species_rule(species):
    return SPECIES_RULES.get((species or "").strip().lower())


def _is_symbol(label):
    """A gene/protein symbol: letters/digits plus the -/.: separators, no spaces."""
    text = (label or "").strip()
    if not text or " " in text:
        return False
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 2


def gene_case_problem(label, species):
    """Return a human-readable problem when a gene symbol violates the species
    naming convention, else None.

    Only symbols are checked: "p53 target genes" or "cell cycle" are prose, and a
    figure that draws prose as a gene is a typing error the author has to fix,
    not something this function should silently rewrite.
    """
    rule = species_rule(species)
    if not rule or not _is_symbol(label):
        return None
    letters = [c for c in label if c.isalpha()]
    want = rule["gene_case"]
    letters_str = "".join(letters)
    if want == "upper" and letters_str != letters_str.upper():
        return "%s should be all-caps for %s genes (e.g. %s)" % (label, species, rule["example"])
    if want == "title" and not (letters_str[0].isupper() and letters_str[1:].islower()):
        return "%s should be Title case for %s genes (e.g. %s)" % (label, species, rule["example"])
    if want == "lower" and letters_str != letters_str.lower():
        return "%s should be lower case for %s genes (e.g. %s)" % (label, species, rule["example"])
    return None


def protein_case_problem(label, species):
    """Protein symbols are upper case in every species we support (mouse Tp53 gene
    -> TP53 protein), so a lower-case protein label is a gene/protein mix-up."""
    if not _is_symbol(label):
        return None
    if (label or "").strip().lower() == (label or "").strip():
        return "%s is lower case; protein symbols are upper case (a lower-case symbol " \
               "denotes the gene)" % label
    return None


def split_complex(label):
    """(A:B) -> ["A", "B"]; used to check the members are entities of their own."""
    text = (label or "").strip()
    if ":" not in text:
        return []
    parts = [p.strip() for p in text.split(":") if p.strip()]
    return parts if len(parts) > 1 else []


def family_members(label):
    """(AKT1/2/3) -> ["AKT1", "AKT2", "AKT3"] for the evidence table."""
    text = (label or "").strip()
    if "/" not in text:
        return []
    head, _, tail = text.partition("/")
    if not head or not tail:
        return []
    stem = head.rstrip("0123456789")
    out = [head]
    for chunk in tail.split("/"):
        chunk = chunk.strip()
        if not chunk:
            continue
        out.append(chunk if any(c.isalpha() for c in chunk) else stem + chunk)
    return out if len(out) > 1 else []


def entity_kind(name):
    key = (name or "").strip().lower()
    return key if key in ENTITY_KINDS else "entity"


def kind_spec(name):
    return ENTITY_KINDS.get(entity_kind(name), ENTITY_KINDS["entity"])


def legend_for_kinds(kinds):
    """Legend rows for the entity classes actually drawn (deduplicated by label)."""
    rows, seen = [], set()
    for kind in kinds:
        spec = kind_spec(kind)
        if spec["label"] in seen:
            continue
        seen.add(spec["label"])
        rows.append({"kind": "node:" + entity_kind(kind), "label": spec["label"],
                     "slot": spec["slot"]})
    return rows


def legend_for_relations(types):
    rows, seen = [], set()
    for t in types:
        rec = relation(t)
        if rec["label"] in seen:
            continue
        seen.add(rec["label"])
        rows.append({"kind": "edge:" + rec["type"], "label": rec["label"],
                     "glyph": rec["glyph"], "color": rec["color"],
                     "badge": rec["badge"], "known": rec["known"]})
    return rows


def legend_for_evidence(tiers):
    rows = []
    for t in tiers:
        rec = evidence(t)
        rows.append({"kind": "evidence:" + rec["tier"], "label": rec["label"],
                     "dash": rec["dash"]})
    return rows
