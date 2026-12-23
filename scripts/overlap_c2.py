"""C2: a repaired sentence-overlap rule (upload extension, further development; stage 1 offline only).

Not used by the app (which stays on B) and not part of the frozen candidates: the frozen
backend/upload.py and its add_overlap (version C) are imported unchanged. C2 is built on B's
passages, so passage IDs, pages and texts stay the same; only the copied text differs.

Intended rule: copy one sentence (or the unfinished start of a split sentence) only between
suitable prose passages in the same section. Two kinds of copy:

  split     the source passage ends in an unfinished sentence and the target looks like its
            continuation (starts in lower case, with "(" or a digit, or the source ends in an
            open word, a hyphen or a number). The unfinished start is copied in front of the
            continuation. Captions, formulas and other non-prose passages in between are skipped,
            as B's own joining does, within one page.
  boundary  the source ends a sentence and the target starts a new one: the source's last
            complete sentence is copied, as in C.

Heuristics (each can be switched off for the rule-by-rule comparison):
  caption       no copy from or into a figure/table caption ("Fig. 2 Text" counts too)
  formula       no copy of text with formula signs, or into a passage that starts with a formula
  punctuation   a boundary copy must end in . ? ! (optionally followed by a quote or bracket)
  length        a boundary copy needs at least MIN_WORDS words (drops headings)
  continuation  a split copy needs a continuation-like target; a boundary copy is not put in front
                of a target that starts in lower case (it continues a sentence from elsewhere)
  footnote      no copy from or into a footnote ("7Assuming ...")
  numbered heading  no copy into a passage that starts with a numbered section heading B missed
  references    no copies inside the reference list (the references stay available for retrieval)

Captions, formulas and references are only excluded from copying; no passage is removed.
"""
import re
from collections import OrderedDict

CAPTION_ANY = re.compile(r"^(Table|Fig\.?|Figure)\s*\d+\s*([.:|]|[A-Z(])")  # "Fig. 2 RAG-LLM ...", "Table 1: ..."; not "Table 3 presents ..."
FORMULA = re.compile(r"[¼=∑∏√≤≥ðÞ]")
TERMINAL = re.compile(r"[.!?][\"”’)\]]*$")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")
OPEN_END = re.compile(r"\b(and|or|of|the|a|an|to|in|for|with|between|by|on|that|which|whereas|while|is|are|was|"
                      r"were|as|from|at|than|its|their|our|this|these|we)$")
NUMBER_END = re.compile(r"\d[\d.,]*\s*%?$")
REFERENCES = re.compile(r"^(references|bibliography)$", re.I)
FOOTNOTE = re.compile(r"^\d{1,2}[A-Z]")                     # "7Assuming ...": footnote number joined to its text
NUMBERED_HEADING = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z][a-z]")   # "2.1 Table Extraction Tasks ...", "4 End-to-end methods"
LIST_ITEM = re.compile(r"^\(\d+\)\s+[A-Z]")                   # "(3) LLM-as-a-judge ..."
MIN_WORDS = 6
ALL_RULES = ("caption", "footnote", "formula", "punctuation", "length", "continuation", "numbered heading", "references")


def _is_caption(p):
    return bool(CAPTION_ANY.match(p["text"]))


def _eligible(p, rules):
    if not p.get("prose"):
        return False
    if "caption" in rules and _is_caption(p):
        return False
    if "footnote" in rules and FOOTNOTE.match(p["text"]):
        return False
    if "references" in rules and REFERENCES.match(str(p.get("heading") or "")):
        return False
    return True


def _unfinished(text):
    return not text.rstrip().endswith((".", "?", "!", ":", '"', "”", ")", ";"))


def _looks_like_continuation(prev_text, text):
    """For a split copy: does the target read as the rest of the unfinished source sentence?"""
    t, prev = text.lstrip(), prev_text.rstrip()
    if NUMBERED_HEADING.match(t) or LIST_ITEM.match(t) or FOOTNOTE.match(t):
        return False
    return bool(t[:1].islower() or t[:1] in "([" or prev.endswith("-") or OPEN_END.search(prev) or NUMBER_END.search(prev))


def add_overlap_c2(paragraphs, rules=ALL_RULES, min_words=MIN_WORDS):
    rules = set(rules)
    pids = list(paragraphs)
    out = OrderedDict((pid, dict(p)) for pid, p in paragraphs.items())
    for i, pid in enumerate(pids):
        tgt = paragraphs[pid]
        if not _eligible(tgt, rules):
            continue
        if "formula" in rules and FORMULA.search(tgt["text"][:60]):
            continue
        if "numbered heading" in rules and NUMBERED_HEADING.match(tgt["text"]):
            continue  # the target starts a new numbered section that B did not detect
        # the nearest earlier passage that is eligible prose, skipping captions, formulas and
        # other non-prose passages, within one page and in the same section
        src_pid = None
        for j in range(i - 1, max(-1, i - 6), -1):
            cand = paragraphs[pids[j]]
            if cand.get("heading") != tgt.get("heading"):
                break
            if (tgt.get("pages") or [tgt["page"]])[0] - (cand.get("pages") or [cand["page"]])[-1] > 1:
                break
            if _eligible(cand, rules) and not ("formula" in rules and FORMULA.search(cand["text"][-80:])):
                src_pid = pids[j]
                break
        if src_pid is None:
            continue
        src = paragraphs[src_pid]
        stext = src["text"].strip()
        parts = SENT_SPLIT.split(stext)
        last = parts[-1] if parts else stext
        if _unfinished(stext):
            kind = "split"
            if "continuation" in rules and not _looks_like_continuation(stext, tgt["text"]):
                continue
            copied = last
        else:
            kind = "boundary"
            if "continuation" in rules and tgt["text"].lstrip()[:1].islower():
                # the target continues a sentence that does not end here (reading order); a
                # new-sentence copy in front of it would mislead
                continue
            copied = last
            if "punctuation" in rules and not TERMINAL.search(copied):
                continue
            if "length" in rules and len(copied.split()) < min_words:
                continue
        if "formula" in rules and FORMULA.search(copied):
            continue
        q = out[pid]
        q["text"] = copied + " " + tgt["text"]
        q["overlap"] = {"from_pid": src_pid, "chars": len(copied) + 1, "kind": kind,
                        "from_pages": src.get("pages", [src.get("page")])}
    return out
