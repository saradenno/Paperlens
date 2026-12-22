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


class ExtractionError(Exception):
    pass


def _clean(text):
    text = text.replace("\u00ad", "").replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\ufb00", "ff") \
        .replace("\ufb03", "ffi").replace("\ufb04", "ffl")
    text = re.sub(r"(\w)-\n(\w)", lambda m: m.group(1) + ("" if m.group(2).islower() else "-") + m.group(2), text)
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def _page_blocks(pdf_bytes):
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
        for i, layout in enumerate(extract_pages(io.BytesIO(pdf_bytes), laparams=LAParams(all_texts=True))):
            if i >= MAX_PAGES:
                raise ExtractionError(f"PaperLens reads PDFs of at most {MAX_PAGES} pages.")
            blocks = [{"text": el.get_text(), "y0": el.y0, "y1": el.y1, "bold": _bold_share(el)}
                      for el in text_boxes(layout)]
            pages.append([b for b in blocks if b["text"].strip()])
        return pages
    except ExtractionError:
        raise
    except Exception as e:  # pdfminer raises many kinds of errors on damaged files
        raise ExtractionError("This file could not be read as a PDF.") from e


def _bold_share(box):
    """Share of the box's characters in a bold font (headings in most paper templates)."""
    from pdfminer.layout import LTChar
    chars = [c for line in box for c in getattr(line, "_objs", []) if isinstance(c, LTChar) and c.get_text().strip()]
    if not chars:
        return 0.0
    return sum(bool(re.search(r"bold|black|heavy|semibold|medi|\.b\b|-b\b", c.fontname, re.I)) for c in chars) / len(chars)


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


def extract_paragraphs(pdf_bytes):
    """Returns (title, paragraphs, report). paragraphs: OrderedDict int -> {type, heading, text},
    the same shape as rag_core.load_paper, so the unchanged BM25Retriever and prompts apply."""
    if not pdf_bytes or len(pdf_bytes) > MAX_BYTES:
        raise ExtractionError(f"Please upload a PDF of at most {MAX_BYTES // (1024 * 1024)} MB.")
    if not pdf_bytes[:1024].lstrip().startswith(b"%PDF"):
        raise ExtractionError("This file is not a PDF.")
    pages = _page_blocks(pdf_bytes)
    repeated = _repeated_edges(pages)
    removed = Counter()
    blocks = []
    for page_no, page in enumerate(pages, 1):
        edges = _edges(page)
        for i, b in enumerate(page):
            lines = [ln for ln in b["text"].splitlines() if ln.strip()]
            kept = []
            for ln in lines:
                # only the top-most and bottom-most blocks of a page can hold a header, footer or page number
                if i in edges and len(lines) <= 2:
                    if re.fullmatch(r"\s*\d{1,5}\s*", ln):
                        removed["page number"] += 1; continue
                    if _norm(ln) in repeated:
                        removed["repeated header or footer"] += 1; continue
                kept.append(ln)
            if kept:
                blocks.append((page_no, "\n".join(kept), b["bold"]))
    if sum(len(t) for _, t, _ in blocks) < MIN_TEXT_CHARS:
        raise ExtractionError("PaperLens found almost no text in this PDF. It reads text-based PDFs only; "
                              "scanned pages are not supported.")
    # title: the first heading-like block on page 1 (fallback: the first block)
    title = next((_clean(t) for p, t, _ in blocks if p == 1 and 10 <= len(_clean(t)) <= 200 and not re.search(r"proceedings|doi\.org|https?://", t, re.I)), _clean(blocks[0][1]))[:200]
    merged, heading = [], None
    for page_no, raw, bold in blocks:
        text = _clean(raw)
        if not text or text == title:
            continue
        if _is_heading(text, bold):
            heading = text
            continue
        prev = merged[-1] if merged else None
        ends_sentence = prev and prev["text"].endswith((".", "?", "!", ":", '"', "”", ")"))
        # very short pieces (equation parts, table cells) and text that continues an unfinished
        # sentence join the paragraph before them instead of becoming paragraphs of their own
        if prev and (len(text) < SHORT or (not ends_sentence and (text[:1].islower() or prev["text"].endswith("-")))):
            prev["text"] += " " + text
            continue
        merged.append({"heading": heading, "text": text, "page": page_no})
    paragraphs = OrderedDict()
    for m in merged:
        for part in _split_long(m["text"]):
            paragraphs[len(paragraphs) + 1] = {"type": "paragraph", "heading": m["heading"], "text": part,
                                               "page": m["page"]}
    lengths = [len(p["text"]) for p in paragraphs.values()]
    report = {"pages": len(pages), "paragraphs": len(paragraphs), "removed": dict(removed),
              "median_chars": statistics.median(lengths) if lengths else 0, "max_chars": max(lengths, default=0)}
    return title, paragraphs, report
