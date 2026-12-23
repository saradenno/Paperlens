"""Inspection aid for copied sentences (upload extension, stage 1 offline; not used by the app).

Judges whether one copy follows the intended rule (one sentence, or the unfinished start of a
split sentence, copied only between suitable prose passages in the same section). It is kept
separate from overlap_c2.py and, where possible, uses different evidence:

  reading order   the PDF's own text order from pdftotext (a different extractor from pdfminer):
                  the target's first words must follow the copied text's last words within
                  MAX_GAP words (captions and footnotes may lie between)
  table cell      many digits, or several "Key: value" pairs
  heading         the target passage's first raw line is short and unpunctuated and the text
                  after it starts a new sentence, or the copied text has fewer than 4 words
  fragment        a copy that starts in the middle of a sentence
  caption, formula, reference list  (the same signals as C2 uses; they are definitions, so
                  these three cannot reveal C2's own misses, which is why a sample is read by hand)

Each copy gets a list of problems; an empty list means "suitable" for this aid. Results are
checked by reading every disputed copy and a sample of the rest.
"""
import re
import subprocess

CAPTION_ANY = re.compile(r"^(Table|Fig\.?|Figure)\s*\d+\s*([.:|]|[A-Z(])")  # "Fig. 2 RAG-LLM ...", "Table 1: ..."; not "Table 3 presents ..."
FORMULA = re.compile(r"[¼=∑∏√≤≥ðÞ]")
REFERENCES = re.compile(r"^(references|bibliography)$", re.I)
FOOTNOTE = re.compile(r"^\d{1,2}[A-Z]")
NUMBERED_HEADING = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z][a-z]")
MAX_GAP = 150
WORD = re.compile(r"[a-z0-9]+")


def pdf_words(path):
    text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
    text = re.sub(r"-\n(?=[a-z])", "", text)          # rejoin hyphenated line breaks
    return WORD.findall(text.lower())


def _find_all(words, seq):
    n = len(seq)
    if not n:
        return []
    first = seq[0]
    return [i for i, w in enumerate(words) if w == first and words[i:i + n] == seq]


def follows(words, copied, target, k=5):
    """True when the target's first k words come after the copied text's last k words, within MAX_GAP."""
    a = WORD.findall(copied.lower())[-k:]
    b = WORD.findall(target.lower())[:k]
    if len(a) < 2 or len(b) < 2:
        return None
    ends = [i + len(a) for i in _find_all(words, a)]
    starts = _find_all(words, b)
    if not ends or not starts:
        return None                                     # damaged text: cannot be located
    return any(0 <= s - e <= MAX_GAP for e in ends for s in starts)


def table_like(t):
    letters = len(re.findall(r"[A-Za-z]", t)) or 1
    return len(re.findall(r"\d", t)) > 0.2 * letters or len(re.findall(r"\b[A-Z][a-z]+:\s", t)) >= 2


UNPUNCT = (".", ",", ";", ":", "?", "!", ")", '"', "”")


def heading_start(p):
    """The passage is a heading on its own, or starts with one (a short unpunctuated first line
    followed by a new sentence)."""
    t = p["text"].strip()
    if len(t.split()) <= 10 and t[:1].isupper() and not t.endswith(UNPUNCT):
        return True
    first = (p.get("raw") or t).strip().split("\n")[0].strip()
    rest = t[len(first):].lstrip()
    return (len(first.split()) <= 10 and first[:1].isupper() and not first.endswith(UNPUNCT)
            and rest[:1].isupper() and len(rest) > 15 and not CAPTION_ANY.match(first))


def judge(copied, src, tgt, words):
    problems = []
    if CAPTION_ANY.match(src["text"]) or CAPTION_ANY.match(tgt["text"]):
        problems.append("caption")
    if FORMULA.search(copied) or FORMULA.search(tgt["text"][:60]):
        problems.append("formula")
    if table_like(copied) or table_like(tgt["text"][:200]):
        problems.append("table cell")
    if REFERENCES.match(str(tgt.get("heading") or "")):
        problems.append("reference list")
    if FOOTNOTE.match(src["text"]) or FOOTNOTE.match(tgt["text"]):
        problems.append("footnote")
    unfinished = not copied.rstrip().endswith(UNPUNCT)
    if len(copied.split()) < 4 or heading_start(tgt) or NUMBERED_HEADING.match(tgt["text"]) or (unfinished and len(copied.split()) <= 8 and tgt["text"][:1].isupper()):
        problems.append("heading")
    if copied[:1].islower():
        problems.append("fragment")
    f = follows(words, copied, tgt["text"])
    if f is False:
        problems.append("reading order")
    elif unfinished and f is None and "heading" not in problems:
        problems.append("unfinished copy, continuation not found")
    return problems, f
