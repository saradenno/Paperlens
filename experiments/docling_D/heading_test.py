"""Upload experiment 6 (development): D versus D-H, section headings in BM25's searchable text.

Offline only: no model calls, the app stays on B, the frozen PeerQA evaluation is untouched.
Both arms use exactly the same passages: D's passages with the D2 heading associations
(analyse_D.build_d(headings="D2")). Passage bodies, IDs, pages and the model-visible text are
identical in both arms; only the text BM25 indexes differs:
  D    BM25 indexes the passage text (as rag_core.BM25Retriever does);
  D-H  BM25 indexes "<section heading> <passage text>"; the retrieved passages and the prompt
       still contain only the passage text.
BM25 (rank-bm25 BM25Okapi, rag_core.tokenize), k = 10 and the v1 prompt are unchanged; for the
D-H arm rag_core.BM25Retriever is replaced in this process only, by HeadingBM25 below.

Decision rule (set before running, Experiment Log "Upload experiment 6"): D-H is a candidate for
answer validation if it recovers both A1 elements without losing any required element D already
retrieves.

Usage: python experiments/docling_D/heading_test.py RUN_DIR "<folder with the PDFs>" --out OUT.json
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse_D as A  # noqa: E402
from analyse_D import e3, uc, upload, rag_core  # noqa: E402

ANSWERABLE = ["U1", "U2", "U4", "U5", "#30", "#0", "A1", "A2", "A3", "A4", "BQ1", "BQ2", "O1", "O2", "O3"]
ORIGINAL = rag_core.BM25Retriever


class HeadingBM25(ORIGINAL):
    """Same BM25 and tokenizer as rag_core.BM25Retriever; indexes heading + text, returns the text."""

    def __init__(self, paragraphs):
        from rank_bm25 import BM25Okapi
        self.paragraphs = paragraphs
        self.ids = [pid for pid, p in paragraphs.items() if p["type"] not in rag_core.SKIP_TYPES]
        self.bm25 = BM25Okapi([rag_core.tokenize(index_text(paragraphs[pid])) for pid in self.ids])


def index_text(p):
    return f"{p['heading']} {p['text']}" if p.get("heading") else p["text"]


def ranks(m, q, paras):
    ids = m["retrieved_ids"]
    out = {}
    if "elements" not in m:
        return out
    for name, e in m["elements"].items():
        if "fragment_passages" in e:            # confirmation-check questions (fragments)
            out[name] = [[ids.index(p) + 1 for p in ps if p in ids] or None for ps in e["fragment_passages"]]
        else:                                   # development questions
            out[name] = e.get("rank")
    return out


def covered_set(m):
    if "elements" not in m:
        return set()
    return {n for n, e in m["elements"].items() if e.get("covered", e.get("retrieved"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("pdf_folder")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    folder = Path(a.pdf_folder)
    passages, rows = {}, {}
    for key, name in A.FILES.items():
        pdf = folder / name
        title, _, _ = upload.extract_paragraphs(pdf.read_bytes(), version="B")
        doc = A.load_doc(Path(a.run_dir) / f"{pdf.stem}.docling.json")
        D, raw, _, _ = A.build_d(doc, headings="D2", title=title)
        D_orig, _, _, _ = A.build_d(doc, headings="D", title=title)
        assert [p["text"] for p in D.values()] == [p["text"] for p in D_orig.values()], "D2 changed passage text"
        changed = {pid: {"D": D_orig[pid]["heading"], "D2": D[pid]["heading"]}
                   for pid in D if D[pid]["heading"] != D_orig[pid]["heading"]}
        passages[name] = {"heading_rules_applied": [r for r in raw if r.get("heading_rule")],
                          "heading_changes_D_to_D2": changed,
                          "passages": {pid: {"heading": p["heading"], "pages": p["pages"], "kind": p["kind"],
                                             "indexed_text_D": p["text"], "indexed_text_DH": index_text(p)}
                                       for pid, p in D.items()}}
        qs = [q for q in e3.ALL_QUESTIONS if q["paper"] == key] if key != "d5ra" else list(uc.QUESTIONS)
        for q in qs:
            if q["id"] not in ANSWERABLE:
                continue
            meas = e3.measure if key != "d5ra" else uc.measure
            row = {"pdf": name}
            for arm in ("D", "D-H"):
                rag_core.BM25Retriever = HeadingBM25 if arm == "D-H" else ORIGINAL
                try:
                    m = meas(q, title, D)
                finally:
                    rag_core.BM25Retriever = ORIGINAL
                longest = max(len(r["text"]) for r in m["retrieved"])
                row[arm] = {"retrieved": m["retrieved_ids"], "covered": sorted(covered_set(m)),
                            "covered_n": f'{len(covered_set(m))}/{len(m["elements"])}', "ranks": ranks(m, q, D),
                            "prompt_chars": m["prompt_chars"], "prompt_tokens_estimate": m["prompt_chars"] // 4,
                            "longest_retrieved_passage_chars": longest,
                            "tables_retrieved": [r["pid"] for r in m["retrieved"] if D[r["pid"]]["kind"] == "table"],
                            "whole_sentence": m.get("whole_sentence_in_one_retrieved_passage")}
                row[arm]["prompt_sha"] = __import__("hashlib").sha256(m["prompt"].encode()).hexdigest()[:12]
            row["lost_in_DH"] = sorted(set(row["D"]["covered"]) - set(row["D-H"]["covered"]))
            row["gained_in_DH"] = sorted(set(row["D-H"]["covered"]) - set(row["D"]["covered"]))
            rows[q["id"]] = row
    a1 = rows["A1"]
    lost_any = {qid: r["lost_in_DH"] for qid, r in rows.items() if r["lost_in_DH"]}
    decision = {"A1_both_elements_D_H": a1["D-H"]["covered_n"] == "2/2", "elements_lost_vs_D": lost_any,
                "candidate_for_answer_validation": a1["D-H"]["covered_n"] == "2/2" and not lost_any}
    Path(a.out).write_text(json.dumps({"rows": rows, "decision": decision}, ensure_ascii=False, indent=1))
    Path(a.out).with_name("heading_test_passages.json").write_text(json.dumps(passages, ensure_ascii=False, indent=1))
    for qid in ANSWERABLE:
        r = rows[qid]
        print(f"{qid:4s} D {r['D']['covered_n']} ranks {r['D']['ranks']} | D-H {r['D-H']['covered_n']} ranks {r['D-H']['ranks']} "
              f"| tokens~ {r['D']['prompt_tokens_estimate']}/{r['D-H']['prompt_tokens_estimate']} "
              f"| longest {r['D']['longest_retrieved_passage_chars']}/{r['D-H']['longest_retrieved_passage_chars']} "
              f"| tables {r['D']['tables_retrieved']}/{r['D-H']['tables_retrieved']} | lost {r['lost_in_DH']} gained {r['gained_in_DH']}")
    print("Decision:", json.dumps(decision))


if __name__ == "__main__":
    main()
