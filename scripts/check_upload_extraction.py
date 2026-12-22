"""Extraction check for the upload extension (app v1.4), on my #30 and #0 development papers.

No model calls. For each PDF it reports:
  1. what was extracted (pages, paragraphs, sizes, removed header/footer lines);
  2. text fidelity against PeerQA's own extraction of the same paper, used as a comparison,
     not as ground truth: how much of each PeerQA paragraph's wording is found in the upload
     paragraphs, the reading order of the matches, numbers and non-ASCII symbols that differ,
     and sentences cut by a paragraph split;
  3. answer-element coverage: for the question's required answer elements (from my element
     support maps), the upload paragraphs that contain the supporting text, whether those
     paragraphs are among the 10 retrieved by the unchanged v1 BM25 code for the question,
     and the passages themselves, so I can judge by reading, not by paragraph IDs.

Usage (from the repository root):
  python scripts/check_upload_extraction.py <pdf for #30> <pdf for #0>
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / "backend"))
sys.path.insert(0, str(APP / "backend" / "pipeline"))
import os
os.chdir(APP / "backend" / "data")
import rag_core  # noqa: E402  (unchanged v1 code)
import upload    # noqa: E402

CASES = {
    "#30": {"paper_id": "nlpeer/PeerRead-ACL2017/699",
            "question": "What method is used to initialize the word embeddings?",
            "elements": {"E1 random initialisation": [74], "E2 uniform distribution": [74]},
            "keywords": ["uniform", "random", "initializ", "initialis"]},
    "#0": {"paper_id": "nlpeer/COLING2020/679",
           "question": "Were all annotators native English speakers in the pilot evaluation and in the main evaluation?",
           "elements": {"E1 all pilot annotators native English speakers": [33],
                        "E2 not all main-evaluation annotators native English speakers": [39]},
           "keywords": ["native"]},
}

tok = lambda s: re.findall(r"\w+", s.lower())
nums = lambda s: re.findall(r"\d+(?:[.,]\d+)?", s)
symbols = lambda s: [c for c in s if ord(c) > 127]


def _share(src_tokens, text):
    t = tok(text)
    have = set(zip(t, t[1:]))
    pairs = list(zip(src_tokens, src_tokens[1:])) or [(src_tokens[0], src_tokens[0])]
    return sum(p in have for p in pairs) / len(pairs)


def coverage(src, paras):
    """Share of the source paragraph's word pairs found in one upload paragraph, or in two
    neighbouring ones when the text was split across them. Returns (share, [upload ids])."""
    s = tok(src)
    if not s:
        return 0.0, []
    ids = list(paras)
    best = (0.0, [])
    for i, pid in enumerate(ids):
        one = _share(s, paras[pid]["text"])
        if one > best[0] + 1e-9:
            best = (one, [pid])
        if i + 1 < len(ids):
            two = _share(s, paras[pid]["text"] + " " + paras[ids[i + 1]]["text"])
            if two > best[0] + 0.05:  # only credit two paragraphs when both are needed
                best = (two, [pid, ids[i + 1]])
    return best


def check(case_id, pdf_path):
    case = CASES[case_id]
    title, paras, report = upload.extract_paragraphs(Path(pdf_path).read_bytes())
    _, peer = rag_core.load_paper(case["paper_id"])
    body = {pid: p for pid, p in peer.items() if p["type"] not in rag_core.SKIP_TYPES}
    out = {"case": case_id, "pdf": Path(pdf_path).name, "title_found": title, "report": report}
    print(f"\n=== {case_id} {Path(pdf_path).name}\nTitle found: {title}\n{report}")

    # 2. fidelity against PeerQA's extraction
    matched, order, low, num_diff, sym_diff = [], [], [], [], []
    up_text = " ".join(p["text"] for p in paras.values())
    up_nums, up_syms = set(nums(up_text)), set(symbols(up_text))
    for pid, p in body.items():
        share, where = coverage(p["text"], paras)
        matched.append(share)
        if share >= 0.8:
            order.append(where[0])
        else:
            low.append((pid, round(share, 2), p["text"][:90]))
        miss_n = [n for n in nums(p["text"]) if n not in up_nums]
        if miss_n:
            num_diff.append((pid, miss_n[:6]))
        miss_s = sorted(set(symbols(p["text"])) - up_syms)
        if miss_s:
            sym_diff.append((pid, "".join(miss_s)))
    in_order = sum(1 for a, b in zip(order, order[1:]) if b >= a) / max(1, len(order) - 1)
    cut = [pid for pid, p in paras.items() if not p["text"].rstrip().endswith((".", "?", "!", ":", ")", '"', "”", "]"))]
    fid = {"peerqa_body_paragraphs": len(body),
           "found_80pct_or_more": sum(s >= 0.8 for s in matched),
           "found_below_50pct": sum(s < 0.5 for s in matched),
           "reading_order_kept_share": round(in_order, 3),
           "peerqa_paragraphs_with_numbers_not_in_upload": num_diff,
           "peerqa_paragraphs_with_symbols_not_in_upload": sym_diff,
           "upload_paragraphs_not_ending_a_sentence": len(cut),
           "low_matches_first_10": low[:10]}
    out["fidelity"] = fid
    print(json.dumps({k: v for k, v in fid.items() if k != "low_matches_first_10"}, ensure_ascii=False, indent=1))
    print("Low matches (PeerQA paragraph, share, start):")
    for row in low[:10]:
        print("  ", row)

    # 3. answer-element coverage with the unchanged v1 retriever
    retrieved = rag_core.BM25Retriever(paras).retrieve(case["question"], 10)
    ret_ids = [r["pid"] for r in retrieved]
    elems = []
    for label, peer_ids in case["elements"].items():
        for peer_id in peer_ids:
            share, ids = coverage(peer[peer_id]["text"], paras)
            rank = next((ret_ids.index(i) + 1 for i in ids if i in ret_ids), None)
            elems.append({"element": label, "supporting_text_found_share": round(share, 3), "upload_paragraphs": ids,
                          "in_10_retrieved": rank is not None, "rank": rank,
                          "upload_text": " | ".join(paras[i]["text"] for i in ids)})
    kw = {k: [r["pid"] for r in retrieved if k in r["text"].lower()] for k in case["keywords"]}
    out["answer_elements"] = elems
    out["retrieved"] = [{"rank": i + 1, "pid": r["pid"], "score": round(r["score"], 3), "text": r["text"]}
                        for i, r in enumerate(retrieved)]
    out["keyword_hits_in_retrieved"] = kw
    print(f"Question: {case['question']}")
    for e in elems:
        print(f"  {e['element']}: text found {e['supporting_text_found_share']:.0%} in P{e['upload_paragraphs']}, "
              f"retrieved: {e['in_10_retrieved']} (rank {e['rank']})\n     {e['upload_text'][:500]}")
    print("  Keyword hits in the 10 retrieved:", kw)
    return out


if __name__ == "__main__":
    pdf30, pdf0 = sys.argv[1], sys.argv[2]
    results = [check("#30", pdf30), check("#0", pdf0)]
    path = APP / "checks" / f"upload_extraction_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"app": "app v1.4 (upload extension)", "results": results}, ensure_ascii=False, indent=1))
    print("\nReport:", path.relative_to(APP))
