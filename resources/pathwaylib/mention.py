"""Read the source text the way a curator would: symbols, relations, places.

The Skill's job is not to invent a pathway from vibes -- it is to turn sentences
into a typed graph. This module does the mechanical half of that reading:

* **symbols** that look like genes/proteins (all-caps words, ``A:B`` complexes,
  ``A/2/3`` families, ``-`` hyphenated receptors), with their frequency and the
  sentence they came from, so the author copies a name instead of retyping it;
* **relation cues** ("activates", "inhibits", "phosphorylates", "recruits",
  "translocates", "degrades", 抑制, 激活, 磷酸化...) with the sentence, because the
  verb decides the arrowhead;
* **place cues** (membrane, cytoplasm, nucleus, extracellular, 细胞膜...) that
  decide which compartment band an entity belongs to;
* **hedges** ("may", "putative", "suggests", 可能, 推测) which must downgrade an
  edge to dashed, never to a solid claim.

Nothing here writes the figure. It only produces candidates with their evidence,
which is what makes the later grounding check possible: a symbol the author cannot
point at in this list is a symbol the author made up.
"""

import re

# cue -> relation type. Order matters: the longest cue wins ("phosphorylates"
# before "activates" when both appear in one sentence).
RELATION_CUES = {
    "phosphorylation": ("phosphorylates", "phosphorylation", "phospho-", "磷酸化"),
    "ubiquitination": ("ubiquitinates", "ubiquitination", " ubiquitin", "泛素化"),
    "methylation": ("methylates", "methylation", "甲基化"),
    "acetylation": ("acetylates", "acetylation", "乙酰化"),
    "inhibition": ("inhibits", "inhibition", "inhibitor", "suppresses", "represses",
                   "blocks", "antagonizes", "negative feedback", "抑制", "阻断", "下调"),
    "activation": ("activates", "activation", "promotes", "induces", "stimulates",
                   "enhances", "upregulates", "recruits", "drives", "激活", "促进", "上调"),
    "binding": ("binds", "binding", "binds to", "associates with", "interacts with",
                "forms a complex", "结合", "互作"),
    "translocation": ("translocates", "translocation", "transports", "enters",
                      "re-enters", "exports", "translocates to", "转位", "入核", "出核"),
    "secretion": ("secretes", "secretion", "released", "release of", "分泌"),
    "degradation": ("degrades", "degradation", "proteasomal", "cleaves", "cleavage",
                    "降解", "剪切"),
    "transcription": ("transcription of", "transcribes", "transcriptional",
                      "promoter", "转录"),
    "translation": ("translation of", "translates", "翻译"),
    "feedback": ("feedback", "feedback loop", "负反馈", "正反馈"),
}

HEDGE_CUES = ("may", "might", "could", "putative", "predicted", "suggests",
              "suggest", "likely", "proposed", "unknown", "unclear", "possibly",
              "可能", "推测", "尚未", "未知", "有待")

PLACE_CUES = {
    "extracellular": ("extracellular", "secreted", "blood", "plasma", "lumen",
                      "细胞外", "分泌到"),
    "membrane": ("membrane", "transmembrane", "cell surface", "receptor",
                 "膜", "跨膜"),
    "cytoplasm": ("cytoplasm", "cytosol", "cytoplasmic", "细胞质", "胞质"),
    "nucleus": ("nucleus", "nuclear", "nucleoplasm", "chromatin", "细胞核", "核内"),
    "mitochondria": ("mitochondri", "线粒体"),
    "er": ("endoplasmic reticulum", "ER ", "内质网"),
}

SYMBOL_RE = re.compile(r"(?<![\w-])([A-Za-z][A-Za-z0-9]*(?:[-:.][A-Za-z0-9]+)*)")
COMPLEX_RE = re.compile(r"(?<![\w-])([A-Za-z][A-Za-z0-9]*:[A-Za-z][A-Za-z0-9:]+)")
FAMILY_RE = re.compile(r"(?<![\w-])([A-Za-z]+\d*(?:/\d+){1,4})")

STOP = set("""a an the of to in on for with and or by from as at is are was were be been
this that these those its it their we they our than then which while can may might
not no all any both each more most other some such only also into over under after
before during between within without using used use shown show figure fig table
data result results method methods protein proteins gene genes cell cells pathway
wild type human mouse rat patient patients sample samples group groups time hours
min day week control treated treatment activity level levels expression increased
decreased compared relative respectively vs via""".split())


def sentences(text):
    """Split on sentence punctuation while keeping the sentence intact."""
    parts = re.split(r"(?<=[.!?。！？;；])\s*|\n{2,}", text or "")
    return [p.strip() for p in parts if p and len(p.strip()) > 8]


UNITS = set("ml ul nl pl l mg ug ng pg kg g mm cm nm um hz khz mhz kda da bp kb mb "
            "min sec ms nm um pm mm mm3 mm2 ml l mol mmol umol nmol pmol".split())


def _looks_symbolic(token):
    """A curator's heuristic, not a biochemist's: uppercase-rich, no space, a digit
    or a hyphen helps, dictionary words are rejected."""
    if not token or len(token) < 2 or len(token) > 24:
        return False
    if token.lower() in STOP or token.lower() in UNITS:
        return False
    if token.islower() and token.isalpha() and len(token) > 3:
        return False
    letters = [c for c in token if c.isalpha()]
    if len(letters) < 2:
        return False
    upper = sum(1 for c in letters if c.isupper())
    if upper == 0:
        return False
    return upper / float(len(letters)) >= 0.4 or bool(re.search(r"\d", token)) or ":" in token


def entities(text):
    """Candidate symbols, most frequent first, each with one exemplar sentence."""
    counts, examples = {}, {}
    for sent in sentences(text):
        for m in COMPLEX_RE.finditer(sent):
            tok = m.group(1)
            counts[tok] = counts.get(tok, 0) + 1
            examples.setdefault(tok, sent)
        for m in FAMILY_RE.finditer(sent):
            tok = m.group(1)
            counts[tok] = counts.get(tok, 0) + 1
            examples.setdefault(tok, sent)
        for m in SYMBOL_RE.finditer(sent):
            tok = m.group(1)
            if not _looks_symbolic(tok):
                continue
            counts[tok] = counts.get(tok, 0) + 1
            examples.setdefault(tok, sent)
    rows = []
    for tok, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        rows.append({"symbol": tok, "count": n, "sentence": examples.get(tok, "")[:240],
                     "complex": ":" in tok, "family": "/" in tok})
    return rows


def relations(text):
    """Cue hits per relation type, with the sentence that carries the cue."""
    found = {}
    for sent in sentences(text):
        low = sent.lower()
        for rel, cues in RELATION_CUES.items():
            for cue in cues:
                if cue in low:
                    found.setdefault(rel, []).append({"cue": cue, "sentence": sent[:240]})
                    break
    return found


def places(text):
    low = (text or "").lower()
    out = {}
    for place, cues in PLACE_CUES.items():
        hits = [c for c in cues if c in low]
        if hits:
            out[place] = hits
    return out


def hedges(text):
    low = (text or "").lower()
    return [c for c in HEDGE_CUES if c in low]


def survey(text):
    """Everything above, in one payload the caller can write to disk."""
    return {
        "symbols": entities(text),
        "relations": relations(text),
        "places": places(text),
        "hedges": hedges(text),
        "sentence_count": len(sentences(text)),
    }
