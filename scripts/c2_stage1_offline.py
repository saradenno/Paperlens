"""Stage 1 of the C repair (upload extension, further development): offline only.

No retrieval changes, no model calls, no app change (the app stays on B). Compares B, the frozen
C (backend/upload.py add_overlap, unchanged) and C2 (scripts/overlap_c2.py) on the five upload PDFs:

  - every copied sentence in C and C2, judged with the inspection aid (scripts/overlap_judge.py);
  - unsuitable copies removed, suitable copies lost, copies added or changed, remaining violations;
  - the effect of each C2 heuristic (C2 with that one rule switched off);
  - required-element coverage in the top 10 (unchanged v1 BM25, k = 10) for the 17
    upload-development questions and the 6 confirmation-check questions, for B, C and C2;
  - A3: whether its whole sentence sits in one retrieved passage;
  - prompt size against B.

Usage: python3 scripts/c2_stage1_offline.py "<folder with the five PDFs>" [--out checks/...json]
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / "scripts"))
import upload_experiment3 as e3  # noqa: E402  (17 development questions; v1 code unchanged)
import upload_confirmation as uc  # noqa: E402  (6 confirmation questions)
import overlap_c2  # noqa: E402
import overlap_judge as J  # noqa: E402
from compare_upload_chunking import PAPERS, rag_core, upload_b as upload  # noqa: E402

FROZEN_UPLOAD_SHA = "6b5eb38f41174753dfb41321563ad81221b20f137773f6cce494de7c80d1f967"
FILES = {"gong": "s41598-025-27067-w.pdf", "soric": "soric2026benchmarking.pdf", "#30": "P17-1054.pdf",
         "#0": "2020.coling-main.420.pdf", "d5ra": "d5ra09726f.pdf"}


def copies(B, V, words):
    out = {}
    for pid, q in V.items():
        ov = q.get("overlap")
        if not ov:
            continue
        copied = q["text"][:ov["chars"] - 1]
        problems, follows = J.judge(copied, B[ov["from_pid"]], B[pid], words)
        out[pid] = {"from_pid": ov["from_pid"], "kind": ov.get("kind", "C"), "copied": copied,
                    "target_start": B[pid]["text"][:140], "problems": problems, "follows_in_pdf_text": follows}
    return out


def compare(c, c2):
    kept = [p for p in c if p in c2 and c[p]["copied"] == c2[p]["copied"]]
    removed = [p for p in c if p not in kept]
    added = [p for p in c2 if p not in kept]
    bad = lambda d, ps: [p for p in ps if d[p]["problems"]]
    good = lambda d, ps: [p for p in ps if not d[p]["problems"]]
    return {"C_copies": len(c), "C_unsuitable": len(bad(c, c)), "C2_copies": len(c2), "C2_unsuitable": len(bad(c2, c2)),
            "kept": len(kept), "removed_unsuitable": bad(c, removed), "removed_suitable": good(c, removed),
            "added_or_changed_suitable": good(c2, added), "added_or_changed_unsuitable": bad(c2, added),
            "remaining_violations": bad(c2, c2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out")
    a = ap.parse_args()
    assert hashlib.sha256((APP / "backend" / "upload.py").read_bytes()).hexdigest() == FROZEN_UPLOAD_SHA
    folder = Path(a.folder)
    report = {"pdfs": {}, "rules": {}, "coverage": {}}
    versions = {}
    for key, name in FILES.items():
        path = folder / name
        pdf = path.read_bytes()
        title, B, _ = upload.extract_paragraphs(pdf, version="B")
        C, C2 = upload.add_overlap(B), overlap_c2.add_overlap_c2(B)
        versions[key] = (title, B, C, C2)
        words = J.pdf_words(path)
        c, c2 = copies(B, C, words), copies(B, C2, words)
        cmp = compare(c, c2)
        report["pdfs"][name] = {"passages": len(B), "summary": cmp,
                                "C_problem_counts": Counter(x for v in c.values() for x in v["problems"]),
                                "C2_problem_counts": Counter(x for v in c2.values() for x in v["problems"]),
                                "C2_split_copies": [p for p, v in c2.items() if v["kind"] == "split"],
                                "copies_C": c, "copies_C2": c2}
        for rule in overlap_c2.ALL_RULES:
            Vr = overlap_c2.add_overlap_c2(B, rules=[r for r in overlap_c2.ALL_RULES if r != rule])
            cr = copies(B, Vr, words)
            extra = [p for p in cr if p not in c2 or cr[p]["copied"] != c2[p]["copied"]]
            d = report["rules"].setdefault(rule, {"copies_blocked": 0, "blocked_unsuitable": 0, "blocked_suitable": []})
            d["copies_blocked"] += len(extra)
            d["blocked_unsuitable"] += sum(bool(cr[p]["problems"]) for p in extra)
            d["blocked_suitable"] += [f"{name}:{p}" for p in extra if not cr[p]["problems"]]
    # required-element coverage, top 10, unchanged BM25
    qs = [("dev", q, q["paper"]) for q in e3.ALL_QUESTIONS] + [("confirmation", q, "d5ra") for q in uc.QUESTIONS]
    for group, q, paper in qs:
        title, B, C, C2 = versions[paper]
        row = {"group": group, "paper": FILES[paper]}
        for vname, paras in (("B", B), ("C", C), ("C2", C2)):
            m = e3.measure(q, title, paras) if group == "dev" else uc.measure(q, title, paras)
            r = {"prompt_chars": m["prompt_chars"]}
            if "covered" in m:
                r["covered"] = f'{m["covered"]}/{m["elements_total"]}'
                if group == "dev":
                    r["in_one_passage"] = sum(e["one_passage"] for e in m["elements"].values() if e["covered"])
                else:
                    r["in_one_passage"] = sum(e["in_one_passage"] for e in m["elements"].values())
            if "whole_sentence_in_one_retrieved_passage" in m:
                r["whole_sentence_in_one_retrieved_passage"] = m["whole_sentence_in_one_retrieved_passage"]
            if "related_passages_rank" in m:
                r["related_passages_rank"] = m["related_passages_rank"]
            row[vname] = r
        for vname in ("C", "C2"):
            row[vname]["prompt_growth_vs_B"] = round(row[vname]["prompt_chars"] / row["B"]["prompt_chars"] - 1, 3)
        report["coverage"][q["id"]] = row
    tot = {k: sum(v["summary"][k] if isinstance(v["summary"][k], int) else len(v["summary"][k])
                  for v in report["pdfs"].values())
           for k in ("C_copies", "C_unsuitable", "C2_copies", "C2_unsuitable", "kept", "removed_unsuitable",
                     "removed_suitable", "added_or_changed_suitable", "added_or_changed_unsuitable")}
    report["totals"] = tot
    print(json.dumps(tot, indent=1))
    for rule, d in report["rules"].items():
        print(f"rule {rule:12s} blocks {d['copies_blocked']:3d}: unsuitable {d['blocked_unsuitable']:3d}, suitable {len(d['blocked_suitable'])}")
    for qid, row in report["coverage"].items():
        print(qid, {v: (row[v].get("covered"), row[v].get("in_one_passage"), row[v].get("whole_sentence_in_one_retrieved_passage"),
                        row[v].get("prompt_growth_vs_B")) for v in ("B", "C", "C2")})
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=list))
        print("Saved:", a.out)


if __name__ == "__main__":
    main()
