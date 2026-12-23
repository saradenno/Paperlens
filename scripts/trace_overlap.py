"""Trace every sentence that version C (add_overlap) copies in one uploaded PDF.

Upload extension, analysis only: no retrieval, no model calls, and the frozen upload.py is
used as it is (its sha256 is checked). For each copy it records the source and target
passages, the copied text, the source pages, simple automatic flags, and the PDF position
(page, column, height) of the copied text and of the target passage where pdfminer has the
text as one block.

The category of each copy is assigned by inspection (CATEGORIES below, written after reading
every copy in d5ra09726f.pdf on 23 December 2026); the automatic flags are only an aid.
The intended rule is: copy one sentence only between suitable prose passages in the same section.

Usage: python3 scripts/trace_overlap.py PATH/TO/d5ra09726f.pdf [--out checks/...json]
"""
import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "backend"))
import upload  # noqa: E402

FROZEN_UPLOAD_SHA = "6b5eb38f41174753dfb41321563ad81221b20f137773f6cce494de7c80d1f967"
PDF_SHA = "66edec3da645b8df7eb1f23b3cca82bc0396d9699ce189a7123005f678b188bf"

# Assigned by inspection for d5ra09726f.pdf (target passage id -> categories).
CATEGORIES = {
    13: ["caption"], 24: ["caption"], 25: ["caption"], 29: ["caption"], 30: ["caption"],
    53: ["caption"], 54: ["caption"],
    32: ["formula"], 33: ["formula"], 34: ["formula"], 35: ["formula"], 39: ["formula"], 40: ["formula"],
    23: ["heading copied as a sentence"], 45: ["heading copied as a sentence"],
    16: ["crosses a section heading"], 18: ["crosses a section heading"], 22: ["crosses a section heading"],
    44: ["crosses a section heading"], 47: ["crosses a section heading", "reading order"],
    61: ["crosses a section heading"], 64: ["crosses a section heading"], 70: ["crosses a section heading"],
    14: ["reading order"], 31: ["reading order"], 36: ["reading order"], 41: ["reading order"],
    52: ["reading order"], 59: ["reading order"], 60: ["reading order"],
    62: ["reading order"],  # added 23 Dec after the stage-1 inspection aid flagged it: passage 61 mixes the
                            # Discussion subheading with Conclusion text, so its last sentence is not the text before 62
    95: ["reference list"],
}
CAUSES = {
    "caption": "block classification: CAPTION needs '.' or ':' after the figure number, but this PDF writes "
               "'Fig. 2 RAG-LLM ...', so captions are treated as prose; add_overlap does not check captions at all",
    "formula": "block classification: _prose counts lower-case words, so formulas written in words pass; "
               "this PDF maps '=', '(' and ')' to '¼', 'ð' and 'Þ'",
    "heading copied as a sentence": "section detection and sentence selection: unnumbered headings are not "
               "detected, stay in the text, and _last_sentence picks them because it does not require final punctuation",
    "crosses a section heading": "section detection: only standard names and numbered headings are detected, so "
               "almost the whole paper has the heading 'Introduction' and the same-section check never blocks a copy",
    "reading order": "reading order: on two-column pages pdfminer puts blocks of the other column (or lines of "
               "both columns) between them; overlap copies whatever comes before, including unfinished sentences",
    "reference list": "eligibility: the reference list is not excluded",
}
CAP = re.compile(r"^(Table|Fig\.?|Figure)\s*\d+")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def block_positions(pdf):
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams, LTTextContainer
    out = []
    for pno, layout in enumerate(extract_pages(io.BytesIO(pdf), laparams=LAParams(all_texts=True)), 1):
        for order, el in enumerate(e for e in layout if isinstance(e, LTTextContainer)):
            out.append({"page": pno, "order": order, "x0": round(el.x0), "y0": round(el.y0),
                        "column": "left" if el.x0 < layout.width / 2 - 20 else "right",
                        "text": re.sub(r"\s+", " ", el.get_text()).strip()})
    return out


def locate(blocks, text):
    s = re.sub(r"\s+", " ", text).strip()[:40]
    for b in blocks:
        if s and s in b["text"]:
            return {k: b[k] for k in ("page", "column", "x0", "y0", "order")}
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out")
    a = ap.parse_args()
    assert sha((APP / "backend" / "upload.py").read_bytes()) == FROZEN_UPLOAD_SHA, "upload.py differs from the frozen code"
    pdf = Path(a.pdf).read_bytes()
    assert sha(pdf) == PDF_SHA, "not the confirmation-check PDF"
    _, B, report = upload.extract_paragraphs(pdf, version="B")
    C = upload.add_overlap(B)
    blocks = block_positions(pdf)
    rows = []
    for pid, q in C.items():
        ov = q.get("overlap")
        if not ov:
            continue
        copied = q["text"][:ov["chars"] - 1]
        src, tgt = B[ov["from_pid"]], B[pid]
        flags = []
        if CAP.match(src["text"]) or CAP.match(tgt["text"]):
            flags.append("caption passage involved")
        if re.search(r"[¼ðÞ=]", copied) or re.search(r"[¼=]", tgt["text"][:60]):
            flags.append("formula signal")
        if not copied.rstrip().endswith((".", "?", "!", ":", ")", '"', "”")):
            flags.append("copied text has no final punctuation")
        if copied[:1].islower() or tgt["text"][:1].islower():
            flags.append("starts mid-sentence")
        cats = CATEGORIES.get(pid, [])
        rows.append({"into_pid": pid, "from_pid": ov["from_pid"], "from_pages": ov["from_pages"],
                     "heading_in_extraction": tgt["heading"], "copied": copied,
                     "target_start": tgt["text"][:160], "source_start": src["text"][:160],
                     "pdf_position_copied": locate(blocks, copied), "pdf_position_target": locate(blocks, tgt["text"]),
                     "auto_flags": flags, "categories": cats, "suitable_under_intended_rule": not cats})
    unsuitable = [r for r in rows if r["categories"]]
    by_cat = {c: sorted(r["into_pid"] for r in rows if c in r["categories"]) for c in CAUSES}
    page4 = [b for b in blocks if b["page"] == 4 and b["order"] <= 13]
    summary = {"pdf_sha256": sha(pdf), "upload_py_sha256": FROZEN_UPLOAD_SHA, "passages_B": len(B),
               "headings_detected": sorted({str(p["heading"]) for p in B.values()}),
               "copies": len(rows), "copies_breaking_intended_rule": len(unsuitable),
               "by_category": by_cat, "causes": CAUSES,
               "page4_block_order": [{k: b[k] for k in ("order", "column", "x0", "y0")} | {"text": b["text"][:70]}
                                     for b in page4],
               "note": "categories assigned by inspection for this PDF; a copy can have more than one category"}
    print(json.dumps({k: summary[k] for k in ("passages_B", "headings_detected", "copies",
                                              "copies_breaking_intended_rule", "by_category")}, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "copies": rows}, ensure_ascii=False, indent=1))
        print("Saved:", a.out)


if __name__ == "__main__":
    main()
