"""Candidate D (Docling): passages from Docling's structured output, compared with B.

Upload extension, development experiment; no model calls. Needs docling-core, rank-bm25 and
pdfminer.six (the app's versions) and the paperlens scripts; does not need Docling itself, so
it runs on the saved *.docling.json files from convert_docling.py.

Passage construction for D (documented differences from B):
  - Docling's reading order and labels are used as they are; nothing is flattened into one string.
  - page headers and footers (Docling's furniture layer) are left out, as B removes running
    heads and footers; they are counted.
  - section headers set the running heading (like B's heading), titles are skipped;
  - each text, paragraph or list item becomes a passage;
  - a table becomes ONE passage: its own caption followed by the table as Markdown, kept
    separate from prose; a figure caption becomes its own passage; footnotes, formulas and
    references are their own passages; all of them stay retrievable;
  - the same continuation rule as B joins a prose item to the unfinished prose passage before
    it (it starts in lower case, or that passage ends in a hyphen, an open word or a number),
    skipping captions, tables, figures, footnotes and formulas between, within one page;
  - long passages are split at the same length as B (SPLIT_AT); no overlap.
  - the prompt title is B's title, so the prompts differ only in their passages.

Checks, separately for extraction quality and for retrieval:
  extraction  key sentences and values (BQ1, BQ2, A3, the learning-rate exponent, U2's 1/e)
              in one passage, with the right page; headings; labels; text missing compared
              with pdftotext; decoding damage; sentence joins inside passages that do not
              follow each other in the PDF's text order (pdftotext; a proxy, checked by hand);
              page of every required-element fragment.
  retrieval   required-element coverage in the top 10 (unchanged BM25, k = 10, v1 prompt).

Usage: python experiments/docling_D/analyse_D.py RUN_DIR "<folder with the PDFs>" [--out report.json]
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP / "scripts"))
import compare_upload_chunking as cuc  # noqa: E402
import overlap_judge as J  # noqa: E402
import upload_confirmation as uc  # noqa: E402
import upload_experiment3 as e3  # noqa: E402
from compare_upload_chunking import rag_core, share, upload_b as upload  # noqa: E402
from docling_core.types.doc import (ContentLayer, DocItemLabel, DoclingDocument, PictureItem,  # noqa: E402
                                    SectionHeaderItem, TableItem, TitleItem)

FILES = {"gong": "s41598-025-27067-w.pdf", "soric": "soric2026benchmarking.pdf", "#30": "P17-1054.pdf",
         "#0": "2020.coling-main.420.pdf", "d5ra": "d5ra09726f.pdf"}
PROSE = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM}
FINISHED = (".", "?", "!", ":", '"', "”", ")")
OPEN_END = re.compile(r"\b(and|or|of|the|a|an|to|in|for|with|between|by|on|that|which|whereas|while|is|are|was|"
                      r"were|as|from|at|than|its|their|our|this|these|we)$")
NUMBER_END = re.compile(r"\d[\d.,]*\s*%?$")

# Key sentences and values, checked against the PDFs (page = PDF page).
KEYS = {
    "d5ra": [
        {"id": "BQ1 sentence", "page": [2, 3],
         "text": "we employed four response modes: RAG-augmented and standard versions of two LLMs, Gemini-2.5-Flash and Qwen2.5-7B-Instruct"},
        {"id": "BQ2 sentence", "page": [4],
         "text": "RAG-Qwen not only exceeded the performance of standard Gemini despite its smaller size (7B vs. Gemini's larger scale) "
                 "but also showed nearly twice the relative gain in FC compared to Gemini-2.5-Flash"},
        {"id": "BQ2 conclusion follows", "page": [4],
         "text": "compared to Gemini-2.5-Flash. This demonstrates that retrieval enhances smaller open-source models"},
        {"id": "BQ2 human gains (different metric)", "page": [4],
         "text": "0.55 points for Gemini and 1.00 points for Qwen, representing 9% and 17% relative improvements respectively"},
    ],
    "#30": [
        {"id": "A3 sentence", "page": [7, 8],
         "text": "the CopyRNN can, on average, recall around 8% (15%) of keyphrases at top 10 (50) predictions",
         "values": ["8%", "(15%)", "10 (50)"]},
        {"id": "A4 learning rate", "page": [6], "text": "initial learning rate = 10",
         "values_any": ["10−4", "10-4", "10^-4", "10^{-4}", "10 −4", "10 -4", "10− 4"]},
    ],
    "gong": [
        {"id": "U2 e-folding (1/e)", "page": [4],
         "text": "which describes the time it takes for the soil water content to drop to",
         "values_any": ["1/e", "1 / e", "1⁄e"]},
    ],
}
# Section headings of d5ra09726f as printed in the PDF (checked by hand).
D5RA_HEADINGS = ["Introduction", "Experimental procedures", "Database preparation and RAG pipeline",
                 "Question and ground truth establishment", "Obtaining responses from modes of questioning",
                 "Comprehensive evaluation framework", "Results", "Performance patterns across evaluation methods",
                 "Retrieval augmentation impact analysis", "Automated evaluator alignment analysis", "Discussion",
                 "Methodological implications for scientific RAG evaluation",
                 "Framework selection guidelines for scientific applications", "Limitations and future directions",
                 "Conclusion", "Author contributions", "Conflicts of interest", "Data availability", "Notes and references"]
BROKEN = re.compile(r"\b(scientic|veried|signicant(ly)?|conguration|denition|dened|specic|identied|modied|eld|elds|gure|gures|rst|ows?|uctuations?|reecting|efcien\w*)\b")  # lost fi/fl ligatures


# ---------- D passages ----------

def load_doc(path):
    return DoclingDocument.model_validate(json.loads(Path(path).read_text()))


def pages_of(item):
    return sorted({p.page_no for p in (getattr(item, "prov", None) or [])})


def walk(doc):
    yield from doc.iterate_items(included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE},
                                 traverse_pictures=False)


def unfinished(t):
    return not t.rstrip().endswith(FINISHED)


def continues(prev, text):
    p = prev.rstrip()
    return bool(text[:1].islower() or text[:1] == "(" or p.endswith("-") or OPEN_END.search(p) or NUMBER_END.search(p))


def _norm_h(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def build_d(doc, headings="D", title=None):
    """headings="D": Docling's section headers as they are (D).
    headings="D2" (heading-association fix, versioned separately on 23 December; passages,
    IDs, pages and text are identical to D, only the heading field changes):
      R1  a section header that matches the document title (B's title, >= 80% of its word
          pairs) or a Docling title item resets the heading to none, instead of becoming the
          heading of the abstract and Introduction;
      R2  a section header whose text also appears as a page header or footer (for example
          "RSC Advances", "Paper") is ignored."""
    raw, passages, furniture, consumed = [], [], [], set()
    heading = None
    furn_texts = {_norm_h(getattr(it, "text", "")) for it, _ in walk(doc)
                  if getattr(it, "content_layer", None) == ContentLayer.FURNITURE}
    for item, _ in walk(doc):
        ref = item.self_ref
        lab = item.label
        layer = getattr(item, "content_layer", ContentLayer.BODY)
        text = (getattr(item, "text", "") or "").strip()
        if not text and lab == DocItemLabel.FORMULA:
            text = (getattr(item, "orig", "") or "").strip()   # formula enrichment is off: keep the PDF's own text
        rec = {"ref": ref, "label": lab.value, "layer": str(layer.value if hasattr(layer, "value") else layer),
               "pages": pages_of(item), "text": text[:300]}
        raw.append(rec)
        if layer == ContentLayer.FURNITURE:
            furniture.append(rec)
            continue
        if isinstance(item, TitleItem):
            if headings == "D2":
                heading = None
            continue
        if isinstance(item, SectionHeaderItem) or lab == DocItemLabel.SECTION_HEADER:
            if headings == "D2":
                if title and share(title, text) >= 0.8:
                    rec["heading_rule"] = "R1 title"
                    heading = None
                    continue
                if _norm_h(text) in furn_texts:
                    rec["heading_rule"] = "R2 page header"
                    continue
            heading = text
            continue
        if isinstance(item, TableItem):
            for c in item.captions:
                consumed.add(c.cref)
            cap = item.caption_text(doc).strip()
            md = item.export_to_markdown(doc).strip()          # Docling puts the table's own caption first
            ttext = md if (not cap or cap in md) else (cap + "\n" + md)
            rec["text"] = ttext[:300]
            passages.append({"kind": "table", "heading": heading, "text": ttext,
                             "pages": pages_of(item), "prose": False, "refs": [ref]})
            continue
        if isinstance(item, PictureItem):
            for c in item.captions:
                consumed.add(c.cref)
            cap = item.caption_text(doc).strip()
            if cap:
                passages.append({"kind": "caption", "heading": heading, "text": cap, "pages": pages_of(item),
                                 "prose": False, "refs": [ref]})
            continue
        if ref in consumed or not text:
            continue
        if lab in PROSE:
            # same continuation rule as B; skip non-prose passages (captions, tables, footnotes, formulas)
            target = next((p for p in reversed(passages[-30:]) if p["prose"] and unfinished(p["text"])), None)
            between_ok = target is not None and all(not q["prose"] for q in passages[passages.index(target) + 1:])
            if (target is not None and between_ok and continues(target["text"], text)
                    and (pages_of(item) or [0])[0] - target["pages"][-1] <= 1):
                sep = "" if target["text"].endswith("-") and text[:1].islower() else " "
                target["text"] = (target["text"][:-1] if sep == "" else target["text"]) + sep + text
                target["pages"] = sorted(set(target["pages"]) | set(pages_of(item)))
                target["refs"].append(ref)
                target["joined"] = True
                continue
            passages.append({"kind": lab.value, "heading": heading, "text": text, "pages": pages_of(item),
                             "prose": True, "refs": [ref]})
        else:
            passages.append({"kind": lab.value, "heading": heading, "text": text, "pages": pages_of(item),
                             "prose": False, "refs": [ref]})
    paras = {}
    for p in passages:
        parts = upload._split_long(p["text"]) if p["prose"] else [p["text"]]
        for part in parts:
            paras[len(paras) + 1] = {"type": "paragraph", "heading": p["heading"], "text": part,
                                     "page": (p["pages"] or [None])[0], "pages": p["pages"], "prose": p["prose"],
                                     "kind": p["kind"], "joined": p.get("joined", False), "refs": p["refs"]}
    headings = [r["text"] for r in raw if r["label"] == "section_header"]
    return paras, raw, furniture, headings


# ---------- checks ----------

def page_words(pdf):
    out = []
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout).group(1))
    for i in range(1, n + 1):
        t = subprocess.run(["pdftotext", "-f", str(i), "-l", str(i), str(pdf), "-"], capture_output=True, text=True).stdout
        out.append(re.sub(r"-\n(?=[a-z])", "", t))
    return out


def true_pages(fragment, ptexts):
    hits = [i + 1 for i, t in enumerate(ptexts) if share(fragment, t) >= 0.8]
    if not hits:
        hits = [i + 1 for i in range(len(ptexts) - 1) if share(fragment, ptexts[i] + " " + ptexts[i + 1]) >= 0.8]
    return hits


def key_checks(key, paras):
    rows = []
    for k in KEYS.get(key, []):
        best = max(paras, key=lambda pid: share(k["text"], paras[pid]["text"]))
        s = share(k["text"], paras[best]["text"])
        t = paras[best]["text"]
        row = {"id": k["id"], "in_one_passage": s >= 0.95, "best_share": round(s, 2), "pid": best,
               "passage_pages": paras[best]["pages"], "true_pages": k["page"],
               "page_ok": bool(set(paras[best]["pages"] or []) & set(k["page"]))}
        if "values" in k:
            row["values_present"] = {v: v in t for v in k["values"]}
        if "values_any" in k:
            row["value_found"] = next((v for v in k["values_any"] if v in t), None)
        i = max(0, t.find(k["text"][:25]) - 40)
        row["excerpt"] = t[i:i + 260]
        rows.append(row)
    return rows


def text_coverage(paras, ptexts):
    words = J.WORD.findall(" ".join(ptexts).lower())
    have = set(zip(*[J.WORD.findall(" ".join(p["text"] for p in paras.values()).lower())[i:] for i in range(2)]))
    pairs = list(zip(words, words[1:]))
    return round(sum(p in have for p in pairs) / max(1, len(pairs)), 3)


SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")


def join_breaks(paras, words):
    """Sentence boundaries inside prose passages where the next sentence does not follow the previous one
    in the PDF's text order (pdftotext, within 150 words). A proxy only: read by hand before concluding."""
    breaks, checked = [], 0
    for pid, p in paras.items():
        if not p.get("prose", True):
            continue
        sents = SENT.split(p["text"])
        for a, b in zip(sents, sents[1:]):
            f = J.follows(words, a, b)
            if f is None:
                continue
            checked += 1
            if f is False:
                breaks.append({"pid": pid, "end": a[-60:], "next": b[:60]})
    return checked, breaks


def element_pages(qs, paras, ptexts):
    rows = []
    for q in qs:
        for name, frags in (q.get("elements") or {}).items():
            for frag in frags:
                hits = [pid for pid in paras if share(frag, paras[pid]["text"]) >= 0.8]
                tp = true_pages(frag, ptexts)
                rows.append({"q": q["id"], "element": name, "fragment": frag[:60], "true_pages": tp,
                             "passages": hits, "passage_pages": [paras[h]["pages"] for h in hits],
                             "found": bool(hits),
                             "page_ok": bool(hits) and all(set(paras[h]["pages"] or []) & set(tp) for h in hits) if tp else None})
    return rows


def stats(paras):
    lens = sorted(len(p["text"]) for p in paras.values())
    return {"passages": len(paras), "median_chars": lens[len(lens) // 2] if lens else 0, "max_chars": lens[-1] if lens else 0,
            "kinds": Counter(p.get("kind", "B") for p in paras.values())}


def analyse_pdf(key, run_dir, folder):
    pdf = Path(folder) / FILES[key]
    title, B, _ = upload.extract_paragraphs(pdf.read_bytes(), version="B")
    doc = load_doc(Path(run_dir) / f"{pdf.stem}.docling.json")
    D, raw, furniture, d_headings = build_d(doc)
    ptexts = page_words(pdf)
    words = J.pdf_words(pdf)
    rep = {"pdf": pdf.name, "title_used": title}
    for name, paras in (("B", B), ("D", D)):
        checked, breaks = join_breaks(paras, words)
        text = " ".join(p["text"] for p in paras.values())
        rep[name] = {"stats": stats(paras), "keys": key_checks(key, paras),
                     "text_bigrams_found_vs_pdftotext": text_coverage(paras, ptexts),
                     "decoding_damage": Counter(m.group(0) for m in BROKEN.finditer(text)),
                     "private_use_chars": len(re.findall(r"[\ue000-\uf8ff]", text)), "cid_codes": text.count("(cid:"),
                     "sentence_joins_checked": checked, "sentence_joins_not_following": len(breaks),
                     "join_examples": breaks[:12]}
    rep["B"]["headings"] = sorted({str(p["heading"]) for p in B.values()})
    rep["D"]["headings"] = d_headings
    rep["D"]["furniture_left_out"] = [f["text"][:60] for f in furniture]
    rep["D"]["labels_raw"] = Counter(r["label"] for r in raw)
    rep["D"]["captions"] = [p["text"][:80] for p in D.values() if p["kind"] in ("caption", "table")]
    if key == "d5ra":
        norm = lambda s: re.sub(r"\W+", " ", s.lower().replace("ﬁ", "fi")).strip()
        dn = [norm(h) for h in d_headings]
        rep["D"]["expected_headings_found"] = {h: any(norm(h) in x or x in norm(h) for x in dn if x) for h in D5RA_HEADINGS}
        bn = [norm(h) for h in rep["B"]["headings"]]
        rep["B"]["expected_headings_found"] = {h: any(norm(h) == x for x in bn) for h in D5RA_HEADINGS}
    return rep, title, B, D, ptexts


def retrieval(key, title, B, D, ptexts):
    qs = [q for q in e3.ALL_QUESTIONS if q["paper"] == key] if key != "d5ra" else list(uc.QUESTIONS)
    out = {}
    for q in qs:
        row = {}
        for name, paras in (("B", B), ("D", D)):
            m = e3.measure(q, title, paras) if key != "d5ra" else uc.measure(q, title, paras)
            r = {"prompt_chars": m["prompt_chars"], "retrieved": m["retrieved_ids"]}
            if "covered" in m:
                r["covered"] = f'{m["covered"]}/{m["elements_total"]}'
            if "whole_sentence_in_one_retrieved_passage" in m:
                r["whole_sentence_in_one_retrieved_passage"] = m["whole_sentence_in_one_retrieved_passage"]
            row[name] = r
        out[q["id"]] = row
    ep = {name: element_pages(qs if key == "d5ra" else [], paras, ptexts) for name, paras in (("B", B), ("D", D))} \
        if key == "d5ra" else None
    return out, ep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("pdf_folder")
    ap.add_argument("--only", nargs="*", default=None, help="keys: d5ra gong soric #30 #0")
    ap.add_argument("--out")
    a = ap.parse_args()
    keys = a.only or [k for k in FILES if (Path(a.run_dir) / f"{Path(FILES[k]).stem}.docling.json").exists()]
    report = {"run_dir": str(a.run_dir), "pdfs": {}}
    for key in keys:
        rep, title, B, D, ptexts = analyse_pdf(key, a.run_dir, a.pdf_folder)
        rep["retrieval"], rep["element_pages"] = retrieval(key, title, B, D, ptexts)
        report["pdfs"][key] = rep
        Path(a.run_dir, f"{Path(FILES[key]).stem}.D_passages.json").write_text(json.dumps(D, ensure_ascii=False, indent=1))
        print(f"== {FILES[key]}")
        for v in ("B", "D"):
            r = rep[v]
            print(f" {v}: {r['stats']['passages']} passages, median {r['stats']['median_chars']}, max {r['stats']['max_chars']}; "
                  f"text found {r['text_bigrams_found_vs_pdftotext']}; joins not following {r['sentence_joins_not_following']}"
                  f"/{r['sentence_joins_checked']}; damage {r['decoding_damage']}")
            for k in r["keys"]:
                print(f"   {k['id']}: one passage {k['in_one_passage']} ({k['best_share']}), pages {k['passage_pages']} "
                      f"(true {k['true_pages']}) {k.get('values_present') or ''} {k.get('value_found') or ''}")
        for qid, row in rep["retrieval"].items():
            print(f"   {qid}: B {row['B'].get('covered')} D {row['D'].get('covered')} "
                  f"whole B {row['B'].get('whole_sentence_in_one_retrieved_passage')} D {row['D'].get('whole_sentence_in_one_retrieved_passage')}")
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=list))
        print("Saved:", a.out)


if __name__ == "__main__":
    main()
