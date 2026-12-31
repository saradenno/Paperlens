"""Upload extension (app v1.4): turn one text-based scientific-paper PDF into numbered paragraphs.

This is a new step in front of the unchanged v1 retrieval and answering code. My frozen v1
files are not edited, and my PeerQA evaluation does not validate this step: PeerQA's own
paragraphs came from its extraction, not from this code.

Rules (provisional settings, checked on my #30 and #0 development papers):
  - text-based PDFs only (no OCR); at most MAX_BYTES and MAX_PAGES;
  - text blocks are read with pdfminer.six in its layout order (columns left to right),
    including text inside figure objects (some publishers wrap whole pages in one);
  - references and figure/table captions are KEPT;
  - only clearly repeated page headers and footers are removed, and only from the top-most
    and bottom-most block of a page: a short line that recurs there (digits ignored) on at
    least half of the pages, or a line that is only a page number;
  - my two paper-specific F1000 filters are NOT applied to uploads;
  - short bold lines without final punctuation, and standard section names, become the heading
    of the paragraphs after them (formulas and table cells never do);
  - pieces shorter than SHORT characters (equation parts, table cells) join the paragraph before;
  - a block that ends without final punctuation continues into the next block when that
    one starts in lower case (paragraphs split by a column or page break);
  - paragraphs longer than SPLIT_AT characters are split at a sentence boundary;
  - paragraph IDs are P1, P2, ... in reading order.
The PDF bytes are processed in memory and not written to disk or logged.

Extraction version B (upload experiment 1; version A is git tag upload-extraction-baseline):
  - repeated page headers and footers are looked for in a band at the top and bottom of every
    page (not only in the single top-most and bottom-most block), recurring on at least a third
    of the pages (alternating odd/even running heads), compared without digits and punctuation;
  - the title is the PDF's metadata title only when that text is on page 1, otherwise the
    largest text on page 1;
  - invisible zero-width characters are removed; undecoded glyph codes such as "(cid:98)" are
    KEPT in the text and flagged, never deleted; every passage keeps its raw extracted text;
  - table rows and formula fragments ("non-prose") are grouped with each other, not joined to
    the prose before them unless that prose introduces them with a colon; prose that continues a sentence interrupted by a table or figure joins
    the unfinished prose paragraph it belongs to;
  - only standard section names and numbered section headings become the running heading;
    other short bold lines (table headers, figure labels) stay searchable text;
  - each passage records all the pages its text comes from.
add_overlap() builds version C from B (one copied sentence across suitable prose boundaries).
extract_paragraphs(..., version="B2") adds one rule for upload experiment 3 only: a sentence ending
in a number at the end of a page is joined with its continuation on the next page. The app uses B.
"""

import io
import re
import statistics
from collections import Counter, OrderedDict

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 40
SPLIT_AT = 1000          # provisional: about the 90th percentile of my 23 PeerQA papers' paragraphs
MIN_TEXT_CHARS = 1500    # less than this in total suggests a scanned or empty PDF
HEADING_MAX = 90
SHORT = 40               # provisional: shorter pieces join the previous paragraph
EXTRACTION_VERSION = "B"
BAND = 0.1               # top and bottom 10% of a page are searched for running heads and footers
ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
GLYPH_CODE = re.compile(r"\(cid:\d+\)")


class ExtractionError(Exception):
    """kind (app v1.8) lets the interface explain the problem: "type", "broken", "scan", "too_long",
    "too_large" or "other". The message is unchanged."""
    def __init__(self, message, kind="other"):
        super().__init__(message)
        self.kind = kind


def _clean(text):
    text = ZERO_WIDTH.sub("", text)
    text = text.replace("\u00ad", "").replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff") \
        .replace("\ufb03", "ffi").replace("\ufb04", "ffl")
    text = re.sub(r"(\w)-\n(\w)", lambda m: m.group(1) + ("" if m.group(2).islower() else "-") + m.group(2), text)
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def _page_blocks(pdf_bytes, first_page=None, count=MAX_PAGES):
    """first_page (app v1.8): read only pages first_page .. first_page + MAX_PAGES - 1 of a longer
    PDF. None (the default) keeps the original behaviour: a PDF of more than MAX_PAGES is refused."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams, LTFigure, LTTextContainer

    def text_boxes(container):
        # Some publishers (ACL Anthology among them) wrap a whole page in a figure object;
        # all_texts=True lets pdfminer group the text inside it, and this walk collects it.
        for el in container:
            if isinstance(el, LTTextContainer):
                yield el
            elif isinstance(el, LTFigure):
                yield from text_boxes(el)

    try:
        pages = []
        window = None if first_page is None else range(first_page - 1, first_page - 1 + count)
        for i, layout in enumerate(extract_pages(io.BytesIO(pdf_bytes), laparams=LAParams(all_texts=True),
                                                 page_numbers=window)):
            if i >= MAX_PAGES:
                raise ExtractionError(f"PaperLens reads PDFs of at most {MAX_PAGES} pages.", "too_long")
            blocks = [{"text": el.get_text(), "y0": el.y0, "y1": el.y1, "bold": _bold_share(el),
                       "size": _font_size(el), "height": layout.height}
                      for el in text_boxes(layout)]
            pages.append([b for b in blocks if b["text"].strip()])
        return pages
    except ExtractionError:
        raise
    except Exception as e:  # pdfminer raises many kinds of errors on damaged files
        raise ExtractionError("This file could not be read as a PDF.", "broken") from e


def _bold_share(box):
    """Share of the box's characters in a bold font (headings in most paper templates)."""
    from pdfminer.layout import LTChar
    chars = [c for line in box for c in getattr(line, "_objs", []) if isinstance(c, LTChar) and c.get_text().strip()]
    if not chars:
        return 0.0
    return sum(bool(re.search(r"bold|black|heavy|semibold|medi|\.b\b|-b\b", c.fontname, re.I)) for c in chars) / len(chars)


def _font_size(box):
    from pdfminer.layout import LTChar
    sizes = [c.size for line in box for c in getattr(line, "_objs", []) if isinstance(c, LTChar) and c.get_text().strip()]
    return statistics.median(sizes) if sizes else 0.0


def _metadata_title(pdf_bytes):
    try:
        from pdfminer.pdfdocument import PDFDocument
        from pdfminer.pdfparser import PDFParser
        from pdfminer.utils import decode_text
        for info in PDFDocument(PDFParser(io.BytesIO(pdf_bytes))).info:
            t = info.get("Title")
            if isinstance(t, bytes):
                t = decode_text(t)
            if isinstance(t, str) and t.strip():
                return t.strip()
    except Exception:
        pass
    return None


def _in_band(b):
    h = b.get("height") or 0
    return h and (b["y1"] >= h * (1 - BAND) or b["y0"] <= h * BAND)


def _norm_b(line):
    """Header/footer comparison key: lower case, digits as #, no spaces or punctuation."""
    return re.sub(r"[^a-z#]", "", re.sub(r"\d+", "#", ZERO_WIDTH.sub("", line).lower()))


def _repeated_band_lines(pages):
    """Lines in the top/bottom band of a page that recur on at least a third of the pages (and at least 3)."""
    if len(pages) < 3:
        return set()
    seen = Counter()
    for page in pages:
        keys = set()
        for b in page:
            if _in_band(b):
                for line in b["text"].splitlines():
                    k = _norm_b(line)
                    if 3 <= len(k) and len(line.strip()) <= 120:
                        keys.add(k)
        seen.update(keys)
    return {k for k, n in seen.items() if n >= max(3, len(pages) / 3)}


def _prose(text):
    """True for running text; False for table rows, formula fragments and lists of numbers."""
    toks = text.split()
    if not toks:
        return False
    lower = [t for t in toks if re.fullmatch(r"\(?[a-z][a-z’'-]+[,.;:)]?", t)]
    # running text has ordinary lower-case words, also when it is full of citations and years;
    # a row of names or numbers, or a formula, has few or none
    return len(lower) >= 3 and len(lower) >= 0.25 * len(toks)


NUMBER_END = re.compile(r"\d[\d.,]*\s*%?$")   # ends in a number, e.g. "around 8%" or "of 0.5"
OPEN_END = re.compile(r"\b(and|or|of|the|a|an|to|in|for|with|between|by|on|that|which|whereas|while|is|are|was|"
                      r"were|as|from|at|than|its|their|our|this|these|we)$")
SPACED = re.compile(r"(?:(?<=\s)|^)((?:\S ){9,}\S)(?=\s|$)")


def _unspace(text):
    """Re-join letter-spaced runs such as "h t t p s : / / w w w" (only runs of 10+ single characters
    that contain / or : , as in URLs); counted in the report."""
    def fix(m):
        run = m.group(1)
        return run.replace(" ", "") if re.search(r"[/:]", run) else run
    return SPACED.sub(fix, text)


FOOTNOTE = re.compile(r"^\d{1,2}[A-Z]")   # "10For instance, ..." (footnote number joined to its text)
CAPTION = re.compile(r"^(Table|Fig\.?|Figure)\s*\d+[.:]")
SECTION_HEADING = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z]")


def _edges(page):
    """Indexes of the top-most and bottom-most blocks of a page, by position."""
    if not page:
        return set()
    top = max(range(len(page)), key=lambda i: page[i]["y1"])
    bottom = min(range(len(page)), key=lambda i: page[i]["y0"])
    return {top, bottom}


def _norm(line):
    return re.sub(r"\d+", "#", line.strip().lower())


def _repeated_edges(pages):
    """Short first/last lines of the top-most and bottom-most blocks that recur on at least half of the pages."""
    if len(pages) < 3:
        return set()
    seen = Counter()
    for page in pages:
        lines = set()
        for i in _edges(page):
            text = page[i]["text"].strip().splitlines()
            for line in (text[0], text[-1]) if text else ():
                if 0 < len(line.strip()) <= 120:
                    lines.add(_norm(line))
        seen.update(lines)
    return {line for line, n in seen.items() if n >= max(3, len(pages) / 2)}


KNOWN_HEADINGS = re.compile(r"^(abstract|introduction|related work|background|method(s|ology)?|experiments?|results?|"
                            r"discussion|conclusions?( and future work)?|limitations|acknowledge?ments?|references|"
                            r"appendix\b.*)$", re.I)


def _is_heading(text, bold):
    """A short block without final punctuation that is set in bold, or a standard section name.
    Formulas and table cells (=, +, (1), percentages, decimals) are never headings, except a
    leading section number such as "2.1"."""
    t = text.strip()
    if not t or len(t) > HEADING_MAX or t.endswith((".", ":", ";", ",", "?", "!")):
        return False
    body = re.sub(r"^\d+(\.\d+)*\.?\s+", "", t)
    if re.search(r"[=+<>|^_∑∈×±≤≥↑↓]|\(\d+\)$|\d\s*%|\d+\.\d+", body):
        return False
    if KNOWN_HEADINGS.match(body):
        return True
    words = re.findall(r"[A-Za-z]+", body)
    if not words or max(len(w) for w in words) < 4:
        return False
    return bold >= 0.6


def _split_long(text):
    if len(text) <= SPLIT_AT:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", text)
    parts, cur = [], ""
    for s in sentences:
        if cur and len(cur) + 1 + len(s) > SPLIT_AT:
            parts.append(cur); cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    return parts


def extract_paragraphs(pdf_bytes, version=EXTRACTION_VERSION, first_page=None):
    """Returns (title, paragraphs, report). paragraphs: OrderedDict int -> {type, heading, text},
    the same shape as rag_core.load_paper, so the unchanged BM25Retriever and prompts apply.
    first_page (app v1.8): for a PDF longer than MAX_PAGES, the first of the MAX_PAGES pages to read;
    page numbers stay those of the original PDF. None reads the whole PDF exactly as before."""
    if not pdf_bytes or len(pdf_bytes) > MAX_BYTES:
        raise ExtractionError(f"Please upload a PDF of at most {MAX_BYTES // (1024 * 1024)} MB.", "too_large")
    if not pdf_bytes[:1024].lstrip().startswith(b"%PDF"):
        raise ExtractionError("This file is not a PDF.", "type")
    start = 1 if first_page is None else first_page
    pages = _page_blocks(pdf_bytes, first_page)
    repeated = _repeated_band_lines(pages)
    removed = Counter()
    blocks = []
    for page_no, page in enumerate(pages, start):
        for b in page:
            lines = [ln for ln in b["text"].splitlines() if ln.strip()]
            kept = []
            for ln in lines:
                # only text in the top and bottom band of a page can be a running head, footer or page number
                if _in_band(b):
                    if re.fullmatch(r"\s*\d{1,5}\s*", ln) and len(lines) <= 2:
                        removed["page number"] += 1; continue
                    if _norm_b(ln) in repeated:
                        removed["repeated header or footer"] += 1; continue
                kept.append(ln)
            if kept:
                blocks.append({"page": page_no, "raw": "\n".join(kept), "bold": b["bold"], "size": b["size"]})
    if sum(len(b["raw"]) for b in blocks) < MIN_TEXT_CHARS:
        raise ExtractionError("PaperLens found almost no text in this PDF. It reads text-based PDFs only; "
                              "scanned pages are not supported.", "scan")
    if start > 1:
        # a page window that leaves out page 1: the title is still taken from page 1 (read on its own)
        page1 = [{"page": 1, "raw": b["text"].strip(), "size": b["size"]} for b in _page_blocks(pdf_bytes, 1, count=1)[0]]
        title = _title(pdf_bytes, page1 or blocks, 1 if page1 else start)
    else:
        title = _title(pdf_bytes, blocks, start)
    merged, heading = [], None
    for b in blocks:
        text = _clean(b["raw"])
        unspaced = _unspace(text)
        if unspaced != text:
            removed["letter-spaced URL re-joined"] += 1
            text = unspaced
        if not text or text == title:
            continue
        if _is_heading(text, b["bold"]) and (KNOWN_HEADINGS.match(re.sub(r"^\d+(\.\d+)*\.?\s+", "", text))
                                            or SECTION_HEADING.match(text)):
            heading = text
            continue
        cur = {"heading": heading, "text": text, "raw": b["raw"], "pages": [b["page"]], "prose": _prose(text)}
        prev = merged[-1] if merged else None
        if prev is not None:
            ends = prev["text"].endswith((".", "?", "!", ":", '"', "”", ")"))
            # Version B2 (upload experiment 3 only): a sentence that ends in a number at the end of a page,
            # such as "recall around 8%", continues on the next page.
            number_break = (version == "B2" and b["page"] == prev["pages"][-1] + 1
                            and bool(NUMBER_END.search(prev["text"])))
            continues = (text[:1].islower() or prev["text"].endswith("-") or bool(OPEN_END.search(prev["text"]))
                         or number_break) \
                and not FOOTNOTE.match(text)
            aside = lambda m: CAPTION.match(m["text"]) or FOOTNOTE.match(m["text"])  # captions and footnotes
            if continues and cur["prose"] and not ends and prev["prose"] and not aside(prev):
                _join(prev, cur); continue
            if continues and cur["prose"] and (not prev["prose"] or aside(prev)):
                # a sentence interrupted by a table or figure: join the unfinished prose paragraph
                target = next((m for m in reversed(merged[-30:]) if m["prose"] and not aside(m)
                               and not m["text"].endswith((".", "?", "!", ":", '"', "”", ")"))), None)
                if target is None and prev["prose"] and not aside(prev):
                    target = prev
                if target is not None and b["page"] - target["pages"][-1] <= 1:
                    _join(target, cur); continue
            if not cur["prose"] and prev["prose"] and prev["text"].endswith(":") and b["page"] - prev["pages"][-1] <= 1:
                _join(prev, cur); continue  # an example or formula introduced by "...:" stays with its sentence
            if not cur["prose"] and not prev["prose"] and b["page"] == prev["pages"][-1]:
                _join(prev, cur); continue  # table rows and formula pieces are grouped together
            if len(text) < SHORT and cur["prose"] == prev["prose"]:
                _join(prev, cur); continue
            if len(text) < SHORT and cur["prose"] and not prev["prose"]:
                _join(prev, cur); continue  # a short label after a table belongs with it
        merged.append(cur)
    paragraphs = OrderedDict()
    for m in merged:
        for part in _split_long(m["text"]):
            flags = []
            if GLYPH_CODE.search(part):
                flags.append("undecoded glyph codes")
            paragraphs[len(paragraphs) + 1] = {"type": "paragraph", "heading": m["heading"], "text": part,
                                               "page": m["pages"][0], "pages": sorted(set(m["pages"])),
                                               "prose": m["prose"], "raw": m["raw"], "flags": flags}
    lengths = [len(p["text"]) for p in paragraphs.values()]
    report = {"extraction_version": version, "pages": len(pages), "paragraphs": len(paragraphs),
              "removed": dict(removed),
              "passages_with_undecoded_glyph_codes": sum(bool(p["flags"]) for p in paragraphs.values()),
              "median_chars": statistics.median(lengths) if lengths else 0, "max_chars": max(lengths, default=0)}
    if first_page is not None:
        report["first_page"] = first_page
    return title, paragraphs, report


def _join(target, cur):
    target["text"] += " " + cur["text"]
    target["raw"] += "\n" + cur["raw"]
    target["pages"] += [p for p in cur["pages"] if p not in target["pages"]]


def _title(pdf_bytes, blocks, first_page=1):
    """The metadata title if its words are on page 1; otherwise the largest text on page 1.
    For a page window (app v1.8), the first page read takes the place of page 1."""
    first = [b for b in blocks if b["page"] == first_page]
    page1 = _norm_b(" ".join(b["raw"] for b in first))
    meta = _metadata_title(pdf_bytes)
    if (meta and 10 <= len(meta) <= 300 and _norm_b(meta) in page1
            and not re.search(r"proceedings|annual meeting|conference|journal|volume", meta, re.I)):
        return _clean(meta)[:200]
    cands = [b for b in first if 10 <= len(_clean(b["raw"])) <= 300]
    if not cands:
        return _clean(blocks[0]["raw"])[:200]
    return _clean(max(cands, key=lambda b: b["size"])["raw"])[:200]


def _last_sentence(text):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", text.strip())
    return parts[-1] if parts else text


def add_overlap(paragraphs):
    """Version C: each passage also starts with the last sentence of the passage before it,
    only when both are prose in the same section. IDs, pages and the number of passages stay
    the same; the copied sentence keeps its own source pages."""
    out, prev = OrderedDict(), None
    for pid, p in paragraphs.items():
        q = dict(p)
        if prev is not None and p.get("prose") and prev[1].get("prose") and p.get("heading") == prev[1].get("heading"):
            copied = _last_sentence(prev[1]["text"])
            q["text"] = copied + " " + p["text"]
            q["overlap"] = {"from_pid": prev[0], "chars": len(copied) + 1, "from_pages": prev[1].get("pages", [prev[1].get("page")])}
        prev = (pid, p)
        out[pid] = q
    return out
