"""Upload experiment 1: compare upload extraction A (baseline), B (extraction fixes) and
C (B + one sentence of overlap across suitable prose boundaries). No model calls.

A is loaded from git tag `upload-extraction-baseline`; B is backend/upload.py; C is
upload.add_overlap(B). Retrieval is the unchanged v1 BM25Retriever with k = 10, and prompts
are built with the unchanged v1 build_rag_prompt.

Measures, per version:
  - extraction: title, passages, verified PDF excerpts found intact in one passage,
    prose passages that end mid-sentence, leftover page headers/footers, flagged glyph codes;
    for #30 and #0 also fidelity against PeerQA's text (as in check_upload_extraction.py);
  - answerable questions: required-element coverage in the top 10 (an element counts when all
    passages that hold its supporting text are retrieved: one passage, or two neighbouring ones
    when the text is split; same matching rule as check_upload_extraction.py), whether the
    support sits in one passage, and its rank;
  - unanswerable questions: which related passages that do not answer the question are retrieved;
  - duplicated text among the 10 retrieved passages, and prompt size (characters) per question.

Usage (from the repository root):
  python scripts/compare_upload_chunking.py <folder with the four PDFs>
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
START_DIR = Path.cwd()  # relative paths given on the command line are read from here
sys.path.insert(0, str(APP / "backend"))
sys.path.insert(0, str(APP / "backend" / "pipeline"))
os.chdir(APP / "backend" / "data")
import rag_core  # noqa: E402  (unchanged v1 code)
import upload as upload_b  # noqa: E402

BASELINE_TAG = "upload-extraction-baseline"
BASELINE_COMMIT = "f59f5af"  # the same version A, for clones without the local tag

PAPERS = {
    "gong": {"file": "s41598-025-27067-w.pdf",
             "title": "A changepoint approach to automated estimation of soil moisture drydown parameters from time series data",
             "leftovers": [r"Scientific Reports \|", r"doi\.org/10\.1038/s41598-025-27067-w", r"www\.nature\.com/scientificreports"]},
    "soric": {"file": "soric2026benchmarking.pdf",
              "title": "Benchmarking Table Extraction from Heterogeneous Scientific PDF Documents",
              "leftovers": [r"KDD ’26, August 09–13, 2026, Jeju Island", r"\bSoric et al\.$|\bSoric et al\. [a-z]"]},
    "#30": {"file": "P17-1054.pdf", "title": "Deep Keyphrase Generation", "leftovers": [],
            "paper_id": "nlpeer/PeerRead-ACL2017/699"},
    "#0": {"file": "2020.coling-main.420.pdf", "title": "A Human Evaluation of AMR-to-English Generation Systems",
           "leftovers": [], "paper_id": "nlpeer/COLING2020/679"},
}

# Verified PDF excerpts (Upload development questions.md); used for the "intact" extraction check.
EXCERPTS = {
    "gong": {
        "U1 p7-8": "A relationship between α0 and the climate variables (MAT, MAP) can be identified based on the result in Table 4. "
                   "Across the nine sites there is a strong negative correlation between the median and quartiles of α0 and MAT, "
                   "while MAP is weakly correlated to the median of α0.",
        "U2 p4": "ω is the “temporal e-folding decay”, which describes the time it takes for the soil water content to drop to 1 e of its initial level",
        "U3 p1": "Improvements and reductions in the cost of in-situ continuous soil sensing options opens up new opportunities",
    },
    "soric": {
        "U4 p8-9": "the precision of general VLMs falls significantly. These datasets include negative samples, as they comprise real "
                   "scientific documents which do not contain tables on every page (see Table 1). Since VLMs almost always generate a "
                   "prediction for each page, this results in high number of FP, while their recall remains high (Q3). Such behavior "
                   "is not observable on a dataset like PubTables, which consists solely of pages containing tables.",
        "U5 p5": "API inference cost a total of 320 USD for GPT-4.1 and 1 200 USD for Gemini 2.5 Pro.",
        "U6 p3": "We have manually constructed and annotated the dataset “Table-BRGM”, ensuring high annotation quality",
    },
}

QUESTIONS = [
    {"id": "U1", "paper": "gong", "answerable": True,
     "question": "How does the asymptotic soil water content α0 relate to MAT and MAP across the nine sites?",
     "elements": {"E1 strong negative correlation of α0 with MAT": [
                      "Across the nine sites there is a strong negative correlation between the median and quartiles of α0 and MAT",
                      "MAT (deg) -0.6603* -0.6996* -0.8016***"],
                  "E2 MAP weakly correlated with median α0": ["MAT, while MAP is weakly correlated to the median of α0"]}},
    {"id": "U2", "paper": "gong", "answerable": True,
     "question": "What does the parameter ω describe in the drydown model?",
     "elements": {"E1 temporal e-folding decay": ["ω is the “temporal e-folding decay”"],
                  "E2 time to drop to 1/e of initial level": [
                      "which describes the time it takes for the soil water content to drop to 1 e of its initial level"]}},
    {"id": "U3", "paper": "gong", "answerable": False,
     "question": "How much did each soil moisture sensor cost?",
     "lookalikes": {"sensing costs fell (p1)": "Improvements and reductions in the cost of in-situ continuous soil sensing options opens up new opportunities",
                    "cost-effective monitoring (discussion)": "delivering more ubiquitous cost-effective soil monitoring",
                    "probe type (p2)": "time series were obtained from NEON using soil capacitance probes (Sentek TriSCAN)"}},
    {"id": "U4", "paper": "soric", "answerable": True,
     "question": "Why does the precision of general VLMs fall on Table-arXiv and Table-BRGM, but not on PubTables?",
     "elements": {"E1 pages without tables": ["These datasets include negative samples, as they comprise real scientific documents which do not contain tables on every page"],
                  "E2 VLMs predict on almost every page, many FP": ["Since VLMs almost always generate a prediction for each page, this results in high number of FP"],
                  "E3 PubTables only pages with tables": ["Such behavior is not observable on a dataset like PubTables, which consists solely of pages containing tables"]}},
    {"id": "U5", "paper": "soric", "answerable": True,
     "question": "How much did API inference cost for GPT-4.1 and Gemini 2.5 Pro?",
     "elements": {"E1 320 USD GPT-4.1": ["API inference cost a total of 320 USD for GPT-4.1"],
                  "E2 1 200 USD Gemini 2.5 Pro": ["1 200 USD for Gemini 2.5 Pro"]}},
    {"id": "U6", "paper": "soric", "answerable": False,
     "question": "What was the inter-annotator agreement for the Table-BRGM annotations?",
     "lookalikes": {"manually annotated, high quality (p3)": "We have manually constructed and annotated the dataset “Table-BRGM”, ensuring high annotation quality"}},
    {"id": "#30", "paper": "#30", "answerable": True,
     "question": "What method is used to initialize the word embeddings?",
     "peerqa_elements": {"E1 random initialisation": 74, "E2 uniform distribution": 74}},
    {"id": "#0", "paper": "#0", "answerable": True,
     "question": "Were all annotators native English speakers in the pilot evaluation and in the main evaluation?",
     "peerqa_elements": {"E1 all pilot annotators native English speakers": 33,
                         "E2 not all main-evaluation annotators native English speakers": 39}},
]

tok = lambda s: re.findall(r"\w+", s.lower())


def share(src, text):
    s = tok(src)
    t = tok(text)
    have = set(zip(t, t[1:]))
    pairs = list(zip(s, s[1:])) or [(s[0], s[0])]
    return sum(p in have for p in pairs) / len(pairs)


def support_options(src, paras, threshold=0.8):
    """All ways the source text is found: single passages with >= threshold of its word pairs, or two
    neighbouring passages that only reach the threshold together (as in check_upload_extraction.py)."""
    ids = list(paras)
    singles = [[pid] for pid in ids if share(src, paras[pid]["text"]) >= threshold]
    pairs = []
    if not singles:
        for a, b in zip(ids, ids[1:]):
            if share(src, paras[a]["text"] + " " + paras[b]["text"]) >= threshold:
                pairs.append([a, b])
    return singles, pairs


def load_version_a():
    run = lambda ref: subprocess.run(["git", "-C", str(APP), "show", f"{ref}:backend/upload.py"],
                                     capture_output=True, text=True)
    res = run(BASELINE_TAG)
    code = (res if res.returncode == 0 else run(BASELINE_COMMIT)).stdout
    if not code:
        raise SystemExit("Version A not found (git tag upload-extraction-baseline or commit f59f5af).")
    path = Path("/tmp") / "upload_version_a.py"
    path.write_text(code)
    spec = importlib.util.spec_from_file_location("upload_version_a", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def extraction_measures(key, title, paras):
    paper = PAPERS[key]
    texts = [p["text"] for p in paras.values()]
    prose_ids = [pid for pid, p in paras.items() if p.get("prose", True)]
    mid = [pid for pid in prose_ids if not paras[pid]["text"].rstrip().endswith((".", "?", "!", ":", ")", '"', "”", "]"))]
    left = {pat: sum(len(re.findall(pat, t)) for t in texts) for pat in paper["leftovers"]}
    out = {"title_found": title, "title_correct": title.strip() == paper["title"],
           "passages": len(paras), "prose_passages_ending_mid_sentence": len(mid),
           "share_ending_mid_sentence": round(len(mid) / max(1, len(prose_ids)), 3),
           "leftover_header_footer_hits": left,
           "passages_flagged_glyph_codes": sum(bool(p.get("flags")) for p in paras.values()),
           "passages_with_glyph_codes_in_text": sum(bool(re.search(r"\(cid:\d+\)", t)) for t in texts)}
    intact = {}
    for name, ex in EXCERPTS.get(key, {}).items():
        best = max((share(ex, t) for t in texts), default=0)
        intact[name] = {"intact_in_one_passage": best >= 0.95, "best_single_passage_share": round(best, 3)}
    out["verified_excerpts"] = intact
    if "paper_id" in paper:
        _, peer = rag_core.load_paper(paper["paper_id"])
        body = [p["text"] for p in peer.values() if p["type"] not in rag_core.SKIP_TYPES]
        found = 0
        for src in body:
            singles, pairs = support_options(src, paras)
            found += bool(singles or pairs)
        out["peerqa_paragraphs_found_80pct"] = f"{found} of {len(body)}"
    return out


def question_measures(q, title, paras):
    retrieved = rag_core.BM25Retriever(paras).retrieve(q["question"], 10)
    ret_ids = [r["pid"] for r in retrieved]
    prompt = rag_core.build_rag_prompt(title, q["question"], retrieved)
    passage_chars = sum(len(r["text"]) for r in retrieved)
    dup = 0
    for r in retrieved:
        ov = paras[r["pid"]].get("overlap")
        if ov and ov["from_pid"] in ret_ids:
            dup += ov["chars"]
    out = {"retrieved_ids": ret_ids, "prompt_chars": len(prompt), "passage_chars": passage_chars,
           "duplicated_chars": dup, "duplicated_share_of_passages": round(dup / max(1, passage_chars), 3)}
    if q["answerable"]:
        if "peerqa_elements" in q:
            _, peer = rag_core.load_paper(PAPERS[q["paper"]]["paper_id"])
            elements = {k: [peer[v]["text"]] for k, v in q["peerqa_elements"].items()}
        else:
            elements = q["elements"]
        res = {}
        for name, sources in elements.items():
            best = {"covered_in_top10": False, "in_one_passage": False, "rank": None, "support": []}
            for src in sources:
                singles, pairs = support_options(src, paras)
                for opt in singles + pairs:
                    ok = all(i in ret_ids for i in opt)
                    rank = max(ret_ids.index(i) + 1 for i in opt) if ok else None
                    cand = {"covered_in_top10": ok, "in_one_passage": len(opt) == 1, "rank": rank, "support": opt}
                    better = (cand["covered_in_top10"], cand["in_one_passage"], -(rank or 99)) > \
                             (best["covered_in_top10"], best["in_one_passage"], -(best["rank"] or 99))
                    if better or not best["support"]:
                        best = cand
            res[name] = best
        out["elements"] = res
        out["covered"] = sum(e["covered_in_top10"] for e in res.values())
        out["covered_in_one_passage"] = sum(e["covered_in_top10"] and e["in_one_passage"] for e in res.values())
        out["elements_total"] = len(res)
    else:
        look = {}
        for name, src in q["lookalikes"].items():
            singles, pairs = support_options(src, paras)
            opts = singles + pairs
            hit = [o for o in opts if all(i in ret_ids for i in o)]
            look[name] = {"retrieved": bool(hit),
                          "rank": (max(ret_ids.index(i) + 1 for i in hit[0]) if hit else None)}
        out["related_passages"] = look
        out["top3"] = [paras[i]["text"][:160] for i in ret_ids[:3]]
    return out


def main(folder):
    folder = (START_DIR / Path(folder).expanduser()).resolve()
    upload_a = load_version_a()
    versions = {}
    for key, paper in PAPERS.items():
        data = (folder / paper["file"]).read_bytes()
        ta, pa, ra = upload_a.extract_paragraphs(data)
        tb, pb, rb = upload_b.extract_paragraphs(data)
        pc = upload_b.add_overlap(pb)
        versions[key] = {"A": (ta, pa, ra), "B": (tb, pb, rb), "C": (tb, pc, rb)}
    result = {"experiment": "Upload experiment 1", "run_at": datetime.now().isoformat(timespec="seconds"),
              "baseline_tag": BASELINE_TAG, "retrieval": "v1 BM25Retriever, k = 10 (unchanged)",
              "extraction": {}, "questions": {}}
    for key in PAPERS:
        result["extraction"][key] = {}
        for v in "ABC":
            title, paras, report = versions[key][v]
            m = extraction_measures(key, title, paras)
            m["report"] = report
            if v == "C":
                ov = [p for p in paras.values() if p.get("overlap")]
                m["passages_with_overlap"] = len(ov)
                m["overlap_chars_total"] = sum(p["overlap"]["chars"] for p in ov)
            result["extraction"][key][v] = m
    for q in QUESTIONS:
        result["questions"][q["id"]] = {"question": q["question"], "answerable": q["answerable"], "paper": q["paper"]}
        for v in "ABC":
            title, paras, _ = versions[q["paper"]][v]
            result["questions"][q["id"]][v] = question_measures(q, title, paras)
        b, c = result["questions"][q["id"]]["B"], result["questions"][q["id"]]["C"]
        result["questions"][q["id"]]["prompt_growth_C_vs_B"] = round(c["prompt_chars"] / b["prompt_chars"] - 1, 3)
    out = APP / "checks" / f"upload_chunking_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print_summary(result)
    print("\nReport:", out.relative_to(APP))


def print_summary(r):
    print("EXTRACTION")
    for key, vs in r["extraction"].items():
        for v, m in vs.items():
            ex = {k: e["intact_in_one_passage"] for k, e in m["verified_excerpts"].items()}
            print(f"  {key:6} {v}: title ok={m['title_correct']} passages={m['passages']} mid-sentence={m['share_ending_mid_sentence']:.0%} "
                  f"leftovers={sum(m['leftover_header_footer_hits'].values())} glyph-flagged={m['passages_flagged_glyph_codes']} "
                  f"intact={ex} {m.get('peerqa_paragraphs_found_80pct', '')}"
                  + (f" overlap passages={m.get('passages_with_overlap')}" if v == "C" else ""))
    print("QUESTIONS")
    for qid, q in r["questions"].items():
        for v in "ABC":
            m = q[v]
            if q["answerable"]:
                el = "; ".join(f"{k.split()[0]} {'yes' if e['covered_in_top10'] else 'no'}"
                               f"{'(1)' if e['in_one_passage'] else '(2)' if e['support'] else ''} r{e['rank']}"
                               for k, e in m["elements"].items())
                print(f"  {qid:4} {v}: covered {m['covered']}/{m['elements_total']} (one passage {m['covered_in_one_passage']}) | {el} | "
                      f"prompt {m['prompt_chars']} dup {m['duplicated_chars']} ({m['duplicated_share_of_passages']:.0%})")
            else:
                rel = "; ".join(f"{k}: {'r' + str(e['rank']) if e['retrieved'] else 'no'}" for k, e in m["related_passages"].items())
                print(f"  {qid:4} {v}: related retrieved: {rel} | prompt {m['prompt_chars']} dup {m['duplicated_chars']}")
        print(f"       prompt growth C vs B: {q['prompt_growth_C_vs_B']:+.1%}")


if __name__ == "__main__":
    main(sys.argv[1])
