"""Upload experiment 8 (development): D2 versus D-M, grouping neighbouring prose paragraphs.

Offline only: no model calls, the app stays on B, the frozen PeerQA evaluation is untouched.
Prediction, merge conditions and decision rule: PREDICTION_DM.md (recorded before running).

Control   D2 passages without merging (analyse_D.build_d(headings="D2")).
Candidate D-M: eligible neighbouring prose passages grouped, joined with one line break.
Both arms: same D2 headings; headings neither indexed nor shown; BM25 (rag_core), k = 10,
v1 prompt unchanged.

Usage: python experiments/docling_D/dm_test.py RUN_DIR "<folder with the PDFs>" --out OUT.json
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse_D as A  # noqa: E402
from analyse_D import e3, uc, upload  # noqa: E402
from heading_test import ANSWERABLE, covered_set, ranks  # noqa: E402

LIMIT = 1000
SEP = "\n"
MERGEABLE_KINDS = {"text", "paragraph"}


def eligible(p):
    return p["prose"] and p["kind"] in MERGEABLE_KINDS and bool((p.get("heading") or "").strip())


def blockers(a_refs, b_refs, raw, pos):
    """Docling items strictly between the last item of A and the first item of B (reading order)."""
    lo, hi = max(pos[r] for r in a_refs), min(pos[r] for r in b_refs)
    if hi <= lo:
        return [{"label": "order", "text": "B starts before A ends"}]
    own = set(a_refs) | set(b_refs)
    out = []
    for rec in raw[lo + 1:hi]:
        if rec["layer"] == "furniture" or rec["ref"] in own:
            continue
        out.append({"ref": rec["ref"], "label": rec["label"], "text": rec["text"][:80],
                    "heading_rule": rec.get("heading_rule")})
    return out


def build_dm(ctrl, raw):
    pos = {rec["ref"]: i for i, rec in enumerate(raw)}
    ids = list(ctrl)
    groups, decisions = [], []
    cur = [ids[0]]
    for nxt in ids[1:]:
        a, b = ctrl[cur[-1]], ctrl[nxt]
        reason = None
        if not (eligible(a) and eligible(b)):
            reason = "not both eligible prose with a heading"
        elif a["heading"] != b["heading"]:
            reason = "different sections"
        else:
            blk = blockers(a["refs"], b["refs"], raw, pos)
            if blk:
                reason = "intervening item: " + ", ".join(sorted({x["label"] for x in blk}))
            else:
                length = sum(len(ctrl[i]["text"]) for i in cur) + len(SEP) * len(cur) + len(b["text"])
                if length > LIMIT:
                    reason = f"limit: would be {length} characters"
        if reason is None:
            cur.append(nxt)
        else:
            if eligible(a) and eligible(b) and a["heading"] == b["heading"]:
                decisions.append({"pair": [cur[-1], nxt], "heading": a["heading"], "not_merged": reason})
            groups.append(cur)
            cur = [nxt]
    groups.append(cur)

    dm, audit = {}, []
    for g in groups:
        first = ctrl[g[0]]
        text = SEP.join(ctrl[i]["text"] for i in g)
        pages = sorted({pg for i in g for pg in (ctrl[i]["pages"] or [])})
        new_id = len(dm) + 1
        dm[new_id] = {**first, "text": text, "pages": pages, "page": pages[0] if pages else first["page"],
                      "refs": [r for i in g for r in ctrl[i]["refs"]], "constituents": g, "merged": len(g) > 1}
        if len(g) > 1:
            split_fragment = len({tuple(ctrl[i]["refs"]) for i in g}) < len(g) or any(
                sum(tuple(ctrl[j]["refs"]) == tuple(ctrl[i]["refs"]) for j in ctrl) > 1 for i in g)
            audit.append({"dm_id": new_id, "constituents": g, "heading": first["heading"], "chars": len(text),
                          "pages": pages, "docling_refs": [ctrl[i]["refs"] for i in g],
                          "includes_split_fragment": split_fragment,
                          "why": "consecutive in reading order; same D2 heading; no intervening body item; "
                                 f"{len(text)} <= {LIMIT} characters",
                          "starts": [ctrl[i]["text"][:70] for i in g]})
    return dm, audit, decisions


def nonprose(paras):
    return sorted((p["kind"], p["text"]) for p in paras.values() if not (p["prose"] and p["kind"] in MERGEABLE_KINDS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("pdf_folder")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    folder = Path(a.pdf_folder)
    rows, per_pdf, audits, prompts = {}, {}, {}, {}
    for key, name in A.FILES.items():
        pdf = folder / name
        title, _, _ = upload.extract_paragraphs(pdf.read_bytes(), version="B")
        doc = A.load_doc(Path(a.run_dir) / f"{pdf.stem}.docling.json")
        ctrl, raw, _, _ = A.build_d(doc, headings="D2", title=title)
        dm, audit, near = build_dm(ctrl, raw)
        # source text preserved: each control passage appears once, unchanged and in order, in exactly one D-M passage
        assert [i for p in dm.values() for i in p["constituents"]] == list(ctrl), "constituents not a partition"
        assert all(p["text"] == SEP.join(ctrl[i]["text"] for i in p["constituents"]) for p in dm.values())
        assert all(set(p["pages"]) == {pg for i in p["constituents"] for pg in (ctrl[i]["pages"] or [])}
                   for p in dm.values()), "pages lost"
        np_same = nonprose(ctrl) == nonprose(dm)
        over = [x for x in audit if x["chars"] > LIMIT]
        per_pdf[name] = {"passages_control": len(ctrl), "passages_dm": len(dm), "merges": len(audit),
                         "passages_absorbed": sum(len(x["constituents"]) for x in audit) - len(audit),
                         "nonprose_unchanged": np_same, "merged_over_limit": over,
                         "longest_control": max(len(p["text"]) for p in ctrl.values()),
                         "longest_dm": max(len(p["text"]) for p in dm.values()),
                         "longest_dm_merged": max((x["chars"] for x in audit), default=0),
                         "key_checks": {"control": A.key_checks(key, ctrl), "dm": A.key_checks(key, dm)}}
        audits[name] = {"merged": audit, "eligible_pairs_not_merged": near}
        qs = [q for q in e3.ALL_QUESTIONS if q["paper"] == key] if key != "d5ra" else list(uc.QUESTIONS)
        meas = e3.measure if key != "d5ra" else uc.measure
        for q in qs:
            if q["id"] not in ANSWERABLE:
                continue
            row = {"pdf": name}
            for arm, paras in (("D2", ctrl), ("D-M", dm)):
                m = meas(q, title, paras)
                sup = {}
                for el, e in (m.get("elements") or {}).items():
                    opts = e.get("support") or []
                    sup[el] = [{"pid": i, "constituents": paras[i].get("constituents", [i])} for i in opts] \
                        if opts and not isinstance(opts[0], list) else opts
                row[arm] = {"retrieved": m["retrieved_ids"], "covered": sorted(covered_set(m)),
                            "covered_n": f'{len(covered_set(m))}/{len(m["elements"])}', "ranks": ranks(m, q, paras),
                            "support": sup, "prompt_chars": m["prompt_chars"],
                            "longest_retrieved_passage_chars": max(len(r["text"]) for r in m["retrieved"]),
                            "merged_retrieved": [r["pid"] for r in m["retrieved"] if paras[r["pid"]].get("merged")],
                            "prompt_sha": hashlib.sha256(m["prompt"].encode()).hexdigest()[:12]}
                prompts[f"{q['id']}|{arm}"] = m["prompt"]
            row["lost_in_DM"] = sorted(set(row["D2"]["covered"]) - set(row["D-M"]["covered"]))
            row["gained_in_DM"] = sorted(set(row["D-M"]["covered"]) - set(row["D2"]["covered"]))
            rows[q["id"]] = row
    whole = {}
    for name, pp in per_pdf.items():
        for arm in ("control", "dm"):
            for k in pp["key_checks"][arm]:
                if k["id"] in ("A3 sentence", "BQ1 sentence", "BQ2 sentence"):
                    whole.setdefault(k["id"], {})[arm] = k["in_one_passage"]
    a1 = rows["A1"]["D-M"]
    decision = {
        "1_A1_both_elements_top10": a1["covered_n"] == "2/2",
        "2_no_element_lost": {q: r["lost_in_DM"] for q, r in rows.items() if r["lost_in_DM"]} or True,
        "3_complete_sentence_checks": whole,
        "4_nonprose_unchanged_and_limit": all(p["nonprose_unchanged"] and not p["merged_over_limit"]
                                              for p in per_pdf.values()),
    }
    decision["passes"] = (decision["1_A1_both_elements_top10"] and decision["2_no_element_lost"] is True
                          and all(v.get("dm") for v in whole.values()) and decision["4_nonprose_unchanged_and_limit"])
    out = Path(a.out)
    out.write_text(json.dumps({"rows": rows, "per_pdf": per_pdf, "decision": decision}, ensure_ascii=False, indent=1))
    out.with_name("dm_merge_audit.json").write_text(json.dumps(audits, ensure_ascii=False, indent=1))
    out.with_name("dm_prompts.json").write_text(json.dumps(prompts, ensure_ascii=False, indent=1))
    for qid in ANSWERABLE:
        r = rows[qid]
        print(f"{qid:4s} D2 {r['D2']['covered_n']} {r['D2']['ranks']} | D-M {r['D-M']['covered_n']} {r['D-M']['ranks']} "
              f"| chars {r['D2']['prompt_chars']}/{r['D-M']['prompt_chars']} | merged in top10 {r['D-M']['merged_retrieved']} "
              f"| lost {r['lost_in_DM']} gained {r['gained_in_DM']}")
    for name, p in per_pdf.items():
        print(name, {k: v for k, v in p.items() if k != "key_checks"})
    print("Decision:", json.dumps(decision, ensure_ascii=False))


if __name__ == "__main__":
    main()
