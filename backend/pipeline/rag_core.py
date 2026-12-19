"""Core building blocks for my Paper Q&A assistant (Skills, step 3).

Retrieval: BM25 over PeerQA's own paragraphs, keeping the original paragraph IDs
(my initial method, k = 10 provisional; see Decisions.md and Technical Notes).
Prompts: RAG and no-passages baseline prompts, versioned in PROMPTS ("v0-draft" kept as
history; "v1" is the version I freeze after the final development check).

No model is called in this file and no API key is used.

Article-only filtering: the F1000 papers of #99 and #95 contain the published review
reports and author replies. Before they can be used, I must filter them paragraph by
paragraph (exclude reviews and author replies, keep genuine article captions, keep the
original paragraph IDs, record every exclusion or edit) and check the result. The
filter is defined paragraph by paragraph in Data/Article-only filter.csv (reviewed and
approved by me). load_paper() applies it to these two papers and refuses them while the
filter has not been checked, or if the filter file is missing, incomplete or does not
match the raw text: there is no silent fall-back to the unfiltered text. Unfiltered text
is only returned when a caller explicitly asks for it for inspection. Leaving out titles
and headings (SKIP_TYPES) is a separate indexing choice and does not do this filtering.

Titles: F1000 titles end with a status such as "[Version 3; Peer Review: 2 Approved]".
That status is a publishing notice, so it is removed from the title given to the model
(RAG and baseline); paper_title_info() keeps the raw title and the status for records.
PeerQA data (CC BY-NC-SA 4.0) is read from peerqa-data-v1.0/; nothing is copied or changed.
"""

import csv
import json
import re
from collections import OrderedDict

PAPERS = "peerqa-data-v1.0/papers.jsonl"
SKIP_TYPES = {"title", "heading"}  # not indexed, as in my step 2 comparison (NOT the article-only filter)

# Papers that need the agreed article-only filtering before any evaluation use.
ARTICLE_ONLY_REQUIRED = {
    "nlpeer/F1000-22/11-404": "#99",
    "nlpeer/F1000-22/10-654": "#95",
}
ARTICLE_ONLY_FILTER_IMPLEMENTED_AND_CHECKED = True  # check_article_filter.py passed (47 of 47); see Outputs/article_only_filter/
FILTER_FILE = "Data/Article-only filter.csv"
APPROVED = "reviewed and approved by me"

_TITLE_STATUS = re.compile(r"\s*\[Version\s+\d+;\s*Peer Review:[^\]]*\]\s*$", re.IGNORECASE)


class PaperBlockedError(RuntimeError):
    pass


class FilterError(RuntimeError):
    pass


def split_title(raw_title):
    """Return (title without F1000 status, status or '')."""
    if raw_title is None:
        return None, ""
    m = _TITLE_STATUS.search(raw_title)
    if not m:
        return raw_title.strip(), ""
    return raw_title[:m.start()].strip(), m.group(0).strip()


def _load_raw(paper_id):
    paras, raw_title = OrderedDict(), None
    with open(PAPERS, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d["paper_id"] != paper_id:
                continue
            if d["type"] == "title" and raw_title is None:
                raw_title = d["content"]
            p = paras.setdefault(d["pidx"], {"type": d["type"], "heading": d.get("last_heading"), "sents": []})
            p["sents"].append(d["content"])
    if not paras:
        raise ValueError(f"paper {paper_id} not found in {PAPERS}")
    out = OrderedDict()
    for pid, p in paras.items():
        out[pid] = {"type": p["type"], "heading": p["heading"], "text": " ".join(p["sents"])}
    return raw_title, out


def paper_title_info(paper_id):
    raw_title, _ = _load_raw(paper_id)
    clean, status = split_title(raw_title)
    return {"raw_title": raw_title, "title": clean, "title_status": status}


def load_filter_rows(paper_id, filter_file=FILTER_FILE):
    """The approved filter rows for one paper, keyed by paragraph number. Fails visibly."""
    try:
        with open(filter_file, encoding="utf-8-sig") as f:
            rows = [r for r in csv.DictReader(f) if r["paper_id"] == paper_id]
    except FileNotFoundError:
        raise FilterError(f"filter file {filter_file} not found; {paper_id} cannot be loaded")
    if not rows:
        raise FilterError(f"no filter rows for {paper_id} in {filter_file}")
    out = {}
    for r in rows:
        n = int(r["paragraph"].lstrip("P"))
        if n in out:
            raise FilterError(f"{paper_id} P{n}: more than one filter row")
        if r["action"] not in ("keep", "exclude", "edit"):
            raise FilterError(f"{paper_id} P{n}: no explicit action ({r['action']!r})")
        if r["sara_row_review"] != APPROVED:
            raise FilterError(f"{paper_id} P{n}: row not approved ({r['sara_row_review']!r})")
        if r["action"] == "edit" and not r["text_to_remove"]:
            raise FilterError(f"{paper_id} P{n}: edit without removal text")
        out[n] = r
    return out


def apply_article_filter(paper_id, filter_file=FILTER_FILE):
    """Return (title, filtered paragraphs, record). Original paragraph IDs are kept.
    Raises FilterError if any paragraph lacks a row, a row has no paragraph, or an edit's
    removal text is not found exactly once (an edit is never skipped and never deletes a
    whole paragraph)."""
    raw_title, raw = _load_raw(paper_id)
    rows = load_filter_rows(paper_id, filter_file)
    missing, extra = set(raw) - set(rows), set(rows) - set(raw)
    if missing or extra:
        raise FilterError(f"{paper_id}: paragraphs without a filter row {sorted(missing)}; "
                          f"filter rows without a paragraph {sorted(extra)}")
    out, record = OrderedDict(), []
    for pid, p in raw.items():
        r = rows[pid]
        if r["action"] == "exclude":
            record.append({"paragraph": f"P{pid}", "action": "exclude", "reason": r["reason"]})
            continue
        text = p["text"]
        if r["action"] == "edit":
            remove = r["text_to_remove"]
            count = text.count(remove)
            if count != 1:
                raise FilterError(f"{paper_id} P{pid}: removal text found {count} times (expected exactly once)")
            text = text.replace(remove, "", 1).strip()
            if not text:
                raise FilterError(f"{paper_id} P{pid}: edit would leave the paragraph empty")
            record.append({"paragraph": f"P{pid}", "action": "edit", "removed": remove, "reason": r["reason"]})
        out[pid] = {**p, "text": text}
    return split_title(raw_title)[0], out, record

# Prompt versions. "v0-draft" is kept unchanged as history (my first development run);
# "v1" adds one sentence to the RAG instruction and is the version I freeze.
_RAG_V0 = (
    "You answer a question about one scientific paper using only the passages below. "
    "Each passage starts with its paragraph ID in square brackets, for example [P12].\n"
    "- Answer the question using only the supplied passages. Give the parts of the answer that the passages support.\n"
    "- After each factual statement, cite the paragraph ID or IDs it is based on, in square brackets. "
    "Only use IDs that appear below.\n"
    "- If any requested information cannot be established from the passages, say which information is missing. "
    "If the passages answer the question fully, say so instead of naming a gap.\n"
    "- Do not fill gaps using outside knowledge. Keep the answer concise.\n"
    "Reply in this format:\n"
    "Answer: <your answer with citations>\n"
    "What's missing: <the missing information, or 'Nothing - the passages answer the question.'>"
)
_RAG_V1 = _RAG_V0.replace(
    "Only use IDs that appear below.\n",
    "Only use IDs that appear below. "
    "A statement that requested information is absent from the supplied passages does not require a citation.\n")
assert _RAG_V1 != _RAG_V0

# Baseline instruction: same question and exact title (without F1000 status), no passages,
# and it may say it does not know (Decision: title-only paper information). Same in v0 and v1.
_BASELINE = (
    "You answer a question about one scientific paper. You are given only the paper's title and the question, "
    "not the paper itself. If you do not know the answer, say so instead of guessing. Keep the answer concise."
)

PROMPTS = {
    "v0-draft": {"rag": _RAG_V0, "baseline": _BASELINE},
    "v1": {"rag": _RAG_V1, "baseline": _BASELINE},
}
PROMPT_VERSION = "v1"
RAG_INSTRUCTION = PROMPTS[PROMPT_VERSION]["rag"]
BASELINE_INSTRUCTION = PROMPTS[PROMPT_VERSION]["baseline"]


def load_paper(paper_id, allow_unfiltered=False):
    """Return (title, paragraphs). Paragraphs: OrderedDict pidx -> {type, heading, text}.

    For the papers of #99 and #95, applies the approved article-only filter, and refuses
    them while the filter is unchecked or invalid (no fall-back to unfiltered text).
    The title has any F1000 status removed. allow_unfiltered=True returns the raw title
    and raw paragraphs, only for inspection, never for retrieval or answers."""
    if paper_id in ARTICLE_ONLY_REQUIRED and not allow_unfiltered:
        if not ARTICLE_ONLY_FILTER_IMPLEMENTED_AND_CHECKED:
            raise PaperBlockedError(
                f"{paper_id} ({ARTICLE_ONLY_REQUIRED[paper_id]}) is blocked: the article-only filter has not "
                "been checked yet (run check_article_filter.py).")
        title, paras, _ = apply_article_filter(paper_id)  # raises FilterError; never falls back
        return title, paras
    raw_title, paras = _load_raw(paper_id)
    if allow_unfiltered:
        return raw_title, paras  # inspection only: raw title and raw paragraphs
    return split_title(raw_title)[0], paras


def tokenize(text):
    return re.findall(r"\w+", text.lower())


class BM25Retriever:
    """BM25 over one paper's paragraphs (title and headings not indexed)."""

    def __init__(self, paragraphs):
        from rank_bm25 import BM25Okapi
        self.paragraphs = paragraphs
        self.ids = [pid for pid, p in paragraphs.items() if p["type"] not in SKIP_TYPES]
        self.bm25 = BM25Okapi([tokenize(paragraphs[pid]["text"]) for pid in self.ids])

    def retrieve(self, question, k=10):
        scores = self.bm25.get_scores(tokenize(question))
        ranked = sorted(zip(self.ids, scores), key=lambda x: -x[1])[:k]
        return [{"pid": pid, "score": float(s), "text": self.paragraphs[pid]["text"]} for pid, s in ranked]


def build_rag_prompt(title, question, passages, version=PROMPT_VERSION):
    """Passages in rank order (most relevant first; ties in BM25 score keep the paper's
    paragraph order), each labelled with its real paragraph ID."""
    parts = [PROMPTS[version]["rag"], "", f"Paper title: {title}", "", "Passages:"]
    for p in passages:
        parts += [f"[P{p['pid']}] {p['text']}", ""]
    parts.append(f"Question: {question}")
    return "\n".join(parts)


def build_baseline_prompt(title, question, version=PROMPT_VERSION):
    return "\n".join([PROMPTS[version]["baseline"], "", f"Paper title: {title}", "", f"Question: {question}"])


def count_tokens(text):
    """APPROXIMATE, INPUT-ONLY token estimate with tiktoken's o200k_base encoding.
    It is close to gpt-oss's tokenizer but not identical, and it does not include the
    chat/message-format overhead, the model's reasoning or its answer. Returns None if
    tiktoken is unavailable."""
    try:
        import tiktoken
        return len(tiktoken.get_encoding("o200k_base").encode(text))
    except Exception:
        return None


# Citations: gpt-oss sometimes writes full-width brackets, so both [P74] and 【P74】
# count as references to paragraph 74 (also lists such as [P33, P39]). Recognising a
# citation does not make it valid: check_citations() reports IDs that were not supplied,
# and whether a cited paragraph supports the claim is checked separately in my scoring.
_CITATION = re.compile(r"[\[【]([^\]】]*?P\d+[^\]】]*)[\]】]")


def extract_citations(answer):
    """Paragraph numbers cited in an answer, in order of first appearance."""
    found = []
    for group in _CITATION.findall(answer or ""):
        for num in re.findall(r"P(\d+)", group):
            if int(num) not in found:
                found.append(int(num))
    return found


def check_citations(answer, supplied_ids):
    """Split the cited paragraph numbers into supplied and not supplied (to be flagged)."""
    cited = extract_citations(answer)
    supplied = set(supplied_ids)
    return {"cited": cited,
            "supplied": [c for c in cited if c in supplied],
            "not_supplied": [c for c in cited if c not in supplied]}
