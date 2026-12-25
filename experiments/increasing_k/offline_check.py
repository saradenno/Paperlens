"""Increasing-k experiment: offline feasibility check (no model calls).

For the 19 frozen main-evaluation questions and k = 10, 20, 30 this records, per question and k:
  - retrieved paragraph IDs and the actual number of passages supplied (a paper can have fewer than k);
  - required-element coverage with my checked element maps (Code/retrieval_metrics.py, unchanged);
  - each passage added beyond the previous k, classified against my existing maps as
      confirmed answer evidence (in the element map; "new" if it changes an element's coverage),
      related context (listed as contextual or related_not_evidence when I screened the question),
      needs review (in neither list; NOT automatically a distractor);
  - prompt size in characters and an estimated token count (method stated in the output);
  - room for generation against the model's context window and Groq's per-minute token limit.
It also checks that the fresh k = 10 prompts are identical to the prompts of my frozen main run.

Uses my frozen Code/ files unchanged (fingerprints checked against Config/v1/manifest.json) and
PeerQA's extracted paragraphs with my approved article-only filter. Writes only to --out.

Run from the 02_Skills folder:
  python <path>/offline_check.py --out <new folder>
"""
import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path("Code").resolve()))
from answer_dev import SETTINGS, build_jobs  # noqa: E402
from retrieval_metrics import element_coverage, evidence_set, paragraph_metrics  # noqa: E402

KS = (10, 20, 30)
FROZEN_RUN = Path("Outputs/evaluation_runs/20261219-121844_main/responses.jsonl")
USED = ["Code/rag_core.py", "Code/answer_dev.py", "Code/retrieval_metrics.py", "Data/Article-only filter.csv",
        "Data/Question screening.csv", "Data/Element support maps (structured).json", "peerqa-data-v1.0/papers.jsonl"]
CONTEXT_WINDOW = 131_072
TPM = 8_000          # Groq tokens per minute (my organisation's limit page, 13 December 2026)
TPD = 200_000        # Groq tokens per day
RPD = 100            # Groq requests per day


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)

    manifest = json.loads(Path("Config/v1/manifest.json").read_text(encoding="utf-8"))
    bad = [p for p in USED if sha(p) != manifest["sha256"][p]]
    if bad:
        raise SystemExit(f"Frozen files differ from Config/v1/manifest.json: {bad}")
    maps = json.loads(Path("Data/Element support maps (structured).json").read_text(encoding="utf-8"))["maps"]
    questions = [nr for nr, m in maps.items() if m["group"] == "main"]
    assert len(questions) == 19 and sum(maps[n]["answerability"] == "answerable" for n in questions) == 12

    frozen = {}
    for line in FROZEN_RUN.open(encoding="utf-8"):
        r = json.loads(line)
        if r["mode"] == "rag":
            frozen[r["question_nr"].lstrip("#")] = {"prompt": r["request_body"]["messages"][0]["content"],
                                                    "prompt_tokens": r["usage"]["prompt_tokens"],
                                                    "completion_tokens": r["usage"]["completion_tokens"]}

    # Token estimate: a linear fit of Groq's measured prompt_tokens on prompt characters for the 19
    # identical k = 10 prompts of my frozen run (the exact tokenizer file is not reachable offline here).
    xs = [len(f["prompt"]) for f in frozen.values()]
    ys = [f["prompt_tokens"] for f in frozen.values()]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    icpt = my - slope * mx
    fit_err = max(abs(y - (slope * x + icpt)) for x, y in zip(xs, ys))
    est = lambda chars: round(slope * chars + icpt)  # noqa: E731
    comp = [f["completion_tokens"] for f in frozen.values()]
    comp_med, comp_max = statistics.median(comp), max(comp)

    rows, prompts = [], {}
    for nr in questions:
        m = maps[nr]
        G = evidence_set(m)
        ctx = set(m.get("contextual", [])) | set(m.get("related", []))
        prev_ids, prev_cov = [], {}
        for k in KS:
            job = build_jobs([nr], ["rag"], k)[0]
            ids = [int(p["pid"][1:]) for p in job["retrieved"]]
            cov = element_coverage(ids, m, k) if m["answerability"] == "answerable" else {}
            pm = paragraph_metrics(ids, m, k)
            added = []
            for rank, pid in enumerate(ids, 1):
                if rank <= len(prev_ids):
                    continue
                if pid in G:
                    els = [e["id"] for e in m["elements"] if any(pid in o for o in e["options"]) or pid in e["partial"]]
                    new = [e for e in els if prev_cov.get(e) != "covered" and cov.get(e) in ("covered", "partly covered")
                           and cov.get(e) != prev_cov.get(e)]
                    cls = "confirmed answer evidence" + (" (new for " + ", ".join(new) + ")" if new else " (element already covered)")
                elif pid in ctx:
                    cls = "related context (listed when screening)"
                else:
                    cls = "needs review"
                added.append({"rank": rank, "pid": f"P{pid}", "class": cls})
            chars = len(job["prompt"])
            row = {"question": f"#{nr}", "answerability": m["answerability"], "k": k, "supplied": len(ids),
                   "retrieved": [f"P{p}" for p in ids],
                   "element_coverage": cov,
                   "covered": f"{sum(v == 'covered' for v in cov.values() if v != 'unavailable')}/"
                              f"{sum(v != 'unavailable' for v in cov.values())}" if cov else "n/a",
                   "recall": f"{pm['recall'][0]}/{pm['recall'][1]}" if pm else "n/a",
                   "added_beyond_previous_k": added,
                   "added_counts": {c: sum(x["class"].startswith(c) for x in added)
                                    for c in ("confirmed answer evidence", "related context", "needs review")},
                   "prompt_chars": chars, "prompt_tokens_estimate": est(chars),
                   "prompt_sha": hashlib.sha256(job["prompt"].encode()).hexdigest()[:12]}
            if k == 10:
                row["identical_to_frozen_prompt"] = job["prompt"] == frozen[nr]["prompt"]
                row["frozen_prompt_tokens_measured"] = frozen[nr]["prompt_tokens"]
            row["room"] = {"context_window_left_after_max_completion":
                           CONTEXT_WINDOW - est(chars) - SETTINGS["max_completion_tokens"],
                           "prompt_share_of_tpm": round(est(chars) / TPM, 2)}
            rows.append(row)
            prompts[f"#{nr}|k{k}"] = job["prompt"]
            prev_ids, prev_cov = ids, cov

    # Budget: input estimate + completion allowance (median and maximum of my frozen run's completions).
    per_k = {}
    for k in KS:
        rk = [r for r in rows if r["k"] == k]
        tin = sum(r["prompt_tokens_estimate"] for r in rk)
        per_k[k] = {"requests": len(rk), "input_tokens_est": tin,
                    "total_with_median_completion": tin + len(rk) * comp_med,
                    "total_with_max_completion": tin + len(rk) * comp_max,
                    "largest_prompt_est": max(r["prompt_tokens_estimate"] for r in rk)}
    total_med = sum(v["total_with_median_completion"] for v in per_k.values())
    total_max = sum(v["total_with_max_completion"] for v in per_k.values())
    summary = {
        "token_method": (f"estimate = {slope:.4f} x prompt characters + {icpt:.1f}, fitted to Groq's measured prompt_tokens "
                         f"for the 19 k = 10 prompts of my frozen run (largest fit error {fit_err:.0f} tokens); "
                         "exact o200k_base counts can be made on my Mac with count_tokens.py"),
        "completion_allowance": {"median_frozen_run": comp_med, "max_frozen_run": comp_max,
                                 "max_completion_tokens_setting": SETTINGS["max_completion_tokens"]},
        "per_k": per_k, "total_57_with_median_completion": total_med, "total_57_with_max_completion": total_max,
        "limits": {"tokens_per_minute": TPM, "tokens_per_day": TPD, "requests_per_day": RPD,
                   "context_window": CONTEXT_WINDOW},
        "k10_identical_to_frozen": all(r.get("identical_to_frozen_prompt") for r in rows if r["k"] == 10),
        "fingerprints_checked": USED}
    (out / "offline_check.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1))
    (out / "prompts.json").write_text(json.dumps(prompts, ensure_ascii=False, indent=1))
    print(json.dumps(summary, indent=1))
    for r in rows:
        print(f"{r['question']:12s} {r['answerability'][:4]} k{r['k']:2d} supplied {r['supplied']:2d} covered {r['covered']:4s} "
              f"recall {r['recall']:4s} added {r['added_counts']} tokens~{r['prompt_tokens_estimate']}"
              + (f" identical_k10={r['identical_to_frozen_prompt']}" if r['k'] == 10 else ""))


if __name__ == "__main__":
    main()
