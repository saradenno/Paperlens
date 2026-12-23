"""Upload experiment 3 (step 7): page-break joining (B2) and one sentence of overlap (C) versus B.

Changes one thing at a time and keeps everything else as in app v1.4: unchanged v1 BM25 with
k = 10, the v1 prompt and the frozen generation settings. Separate from the breaking-point
experiment (k and a weaker model).

Step 1, offline (no model calls), any machine:
  python scripts/upload_experiment3.py "<folder with the four PDFs>"
  Writes checks/upload_exp3_offline_<time>.json: for the 17 upload-development questions and each
  version, the retrieved IDs, required-element coverage in the top 10 (and whether each element
  sits in one passage), duplicated text, prompt size and growth against B, and whether the
  prompt differs from B's.

Step 2, real model calls (on my Mac, after step 1):
  python scripts/upload_experiment3.py "<folder>" --call --dry-run
  python scripts/upload_experiment3.py "<folder>" --call
  A3: fresh requests for B, B2 and C with seeds 42-45 (12 requests; temperature unchanged).
  Other questions: fresh requests only for B2 and C prompts that differ from B's; otherwise B's
  historical answer is reused and marked as reused (upload validation run 20261222-191424 for
  U1-U6, #30, #0; upload experiment 2 in the app for A1-N5). Records prompt and completion tokens
  and request failures; every passage is sent in full (no truncation), k = 10.
  One request at a time with a pause. The API key is never printed or saved.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
START_DIR = Path.cwd()
sys.path.insert(0, str(APP / "scripts"))
import compare_upload_chunking as cuc  # noqa: E402  (sets the paths and data folder; v1 code unchanged)
from compare_upload_chunking import PAPERS, QUESTIONS, rag_core, support_options, upload_b as upload  # noqa: E402

VERSIONS = ("B", "B2", "C")
PAUSE_S = 30  # keeps about 2 requests a minute under the free plan's 8,000 tokens per minute

# A1-A4 and N1-N5 (upload experiment 2), "Deep Keyphrase Generation" = the #30 PDF.
EXTRA = [
    {"id": "A1", "paper": "#30", "answerable": True, "question": "What encoder and decoder does the model use?",
     "elements": {"E1 bidirectional GRU encoder": ["A bidirectional gated recurrent unit (GRU) is applied as our encoder"],
                  "E2 forward GRU decoder": ["Another forward GRU is used as the decoder"]}},
    {"id": "A2", "paper": "#30", "answerable": True,
     "question": "How large is the KP20k test dataset and where do its articles come from?",
     "elements": {"E1 20,000 computer-science articles": ["contains the titles, abstracts, and keyphrases of 20,000 scientific articles in computer science"],
                  "E2 randomly selected from 567,830 articles": ["They were randomly selected from our obtained 567,830 articles"]}},
    {"id": "A3", "paper": "#30", "answerable": True,
     "question": "On average, what share of absent keyphrases does CopyRNN recall in its top 10 and top 50 predictions?",
     "elements": {"E1 about 8% at top 10": ["the CopyRNN can, on average, recall around 8%"],
                  "E2 15% at top 50": ["(15%) of keyphrases at top 10 (50) predictions"]},
     "whole": "the CopyRNN can, on average, recall around 8% (15%) of keyphrases at top 10 (50) predictions"},
    {"id": "A4", "paper": "#30", "answerable": True, "question": "What initial learning rate was used with the Adam optimizer?",
     "elements": {"E1 initial learning rate (damaged exponent)": ["initial learning rate = 10"]}},
    {"id": "N1", "paper": "#30", "answerable": False, "question": "How many GPU hours did it take to train CopyRNN?",
     "lookalikes": {"training stopped at convergence": "The training is stopped once convergence is determined on the validation dataset"}},
    {"id": "N2", "paper": "#30", "answerable": False,
     "question": "Which statistical significance test did the authors use to show that CopyRNN significantly outperforms the baselines?",
     "lookalikes": {"'significantly outperforms' claim": "significantly outperforms not only the RNN model but also all baselines"}},
    {"id": "N3", "paper": "#30", "answerable": False,
     "question": "What did the human judges think of the quality of the predicted keyphrases?",
     "lookalikes": {"human judges only future work": "we are interested in comparing the model to human annotators and using human judges to evaluate the quality of predicted phrases"}},
    {"id": "N4", "paper": "#30", "answerable": False, "question": "Why did the authors choose a Transformer encoder instead of an RNN?",
     "lookalikes": {"GRU encoder (corrects the premise)": "A bidirectional gated recurrent unit (GRU) is applied as our encoder"}},
    {"id": "N5", "paper": "#30", "answerable": False,
     "question": "How does CopyRNN compare with later BERT-based keyphrase generation models?",
     "lookalikes": {}},
]
ALL_QUESTIONS = QUESTIONS + EXTRA


def versions_for(data):
    tb, pb, rb = upload.extract_paragraphs(data, version="B")
    tb2, pb2, rb2 = upload.extract_paragraphs(data, version="B2")
    return {"B": (tb, pb), "B2": (tb2, pb2), "C": (tb, upload.add_overlap(pb))}


def measure(q, title, paras):
    retrieved = rag_core.BM25Retriever(paras).retrieve(q["question"], 10)
    ids = [r["pid"] for r in retrieved]
    prompt = rag_core.build_rag_prompt(title, q["question"], retrieved)
    dup = sum(paras[r["pid"]]["overlap"]["chars"] for r in retrieved
              if paras[r["pid"]].get("overlap") and paras[r["pid"]]["overlap"]["from_pid"] in ids)
    out = {"retrieved_ids": ids, "prompt_chars": len(prompt), "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:16],
           "duplicated_chars": dup, "retrieved": retrieved, "prompt": prompt}
    if q["answerable"]:
        if "peerqa_elements" in q:
            _, peer = rag_core.load_paper(PAPERS[q["paper"]]["paper_id"])
            elements = {k: [peer[v]["text"]] for k, v in q["peerqa_elements"].items()}
        else:
            elements = q["elements"]
        res = {}
        for name, sources in elements.items():
            best = {"covered": False, "one_passage": False, "rank": None, "support": []}
            for src in sources:
                singles, pairs = support_options(src, paras)
                for opt in singles + pairs:
                    ok = all(i in ids for i in opt)
                    cand = {"covered": ok, "one_passage": len(opt) == 1,
                            "rank": max(ids.index(i) + 1 for i in opt) if ok else None, "support": opt}
                    if (cand["covered"], cand["one_passage"], -(cand["rank"] or 99)) > \
                       (best["covered"], best["one_passage"], -(best["rank"] or 99)) or not best["support"]:
                        best = cand
            res[name] = best
        out["elements"] = res
        out["covered"] = sum(e["covered"] for e in res.values())
        out["elements_total"] = len(res)
        if q.get("whole"):
            s, _ = support_options(q["whole"], paras, threshold=0.95)
            out["whole_sentence_in_one_retrieved_passage"] = any(o[0] in ids for o in s)
    else:
        look = {}
        for name, src in q["lookalikes"].items():
            singles, pairs = support_options(src, paras)
            hit = [o for o in singles + pairs if all(i in ids for i in o)]
            look[name] = (max(ids.index(i) + 1 for i in hit[0]) if hit else None)
        out["related_passages_rank"] = look
    return out


def offline(folder):
    cache, rows = {}, {}
    for q in ALL_QUESTIONS:
        if q["paper"] not in cache:
            cache[q["paper"]] = versions_for((folder / PAPERS[q["paper"]]["file"]).read_bytes())
        rows[q["id"]] = {"question": q["question"], "answerable": q["answerable"], "paper": q["paper"]}
        for v in VERSIONS:
            title, paras = cache[q["paper"]][v]
            rows[q["id"]][v] = measure(q, title, paras)
        b = rows[q["id"]]["B"]
        for v in ("B2", "C"):
            m = rows[q["id"]][v]
            m["prompt_growth_vs_B"] = round(m["prompt_chars"] / b["prompt_chars"] - 1, 3)
            m["prompt_differs_from_B"] = m["prompt_sha"] != b["prompt_sha"]
    return rows


def summary(rows):
    print(f"{'Q':4} {'version':7} {'covered':8} {'growth':7} {'dup':5} differs  notes")
    for qid, r in rows.items():
        for v in VERSIONS:
            m = r[v]
            cov = f"{m['covered']}/{m['elements_total']}" if r["answerable"] else "-"
            note = ""
            if "whole_sentence_in_one_retrieved_passage" in m:
                note = f"A3 whole sentence in one retrieved passage: {m['whole_sentence_in_one_retrieved_passage']}"
            if not r["answerable"]:
                note = "related: " + ", ".join(f"{k} r{x}" if x else f"{k} no" for k, x in m["related_passages_rank"].items())
            print(f"{qid:4} {v:7} {cov:8} {m.get('prompt_growth_vs_B', 0):+7.1%} {m['duplicated_chars']:5} "
                  f"{str(m.get('prompt_differs_from_B', '-')):7} {note}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_folder")
    ap.add_argument("--call", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--env", default="~/french-tutor/.env")
    a = ap.parse_args()
    folder = (START_DIR / Path(a.pdf_folder).expanduser()).resolve()
    rows = offline(folder)
    summary(rows)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slim = {q: {k: ({kk: vv for kk, vv in v.items() if kk not in ("retrieved", "prompt")} if k in VERSIONS else v)
                for k, v in r.items()} for q, r in rows.items()}
    if not a.call:
        out = APP / "checks" / f"upload_exp3_offline_{stamp}.json"
        out.write_text(json.dumps({"experiment": "Upload experiment 3 (offline)", "run_at": stamp, "questions": slim},
                                  ensure_ascii=False, indent=1))
        print("Report:", out.relative_to(APP))
        return
    import answer_dev  # unchanged v1 code: settings, request body, Groq call
    A3_SEEDS = (42, 43, 44, 45)
    jobs = []  # (question, version, seed, measurement)
    for qid in rows:
        if qid == "A3":
            jobs += [(qid, v, seed, rows[qid][v]) for v in VERSIONS for seed in A3_SEEDS]
        else:
            jobs += [(qid, v, answer_dev.SETTINGS["seed"], rows[qid][v]) for v in ("B2", "C")
                     if rows[qid][v]["prompt_differs_from_B"]]
    reused = [(qid, v) for qid in rows if qid != "A3" for v in ("B2", "C") if not rows[qid][v]["prompt_differs_from_B"]]
    print(f"\n{len(jobs)} fresh requests ({sum(1 for j in jobs if j[0] == 'A3')} for A3 with seeds {A3_SEEDS}); "
          f"{len(reused)} version/question pairs reuse B's historical answer (identical prompt)")
    print(f"settings (seed varies only for A3): {answer_dev.SETTINGS}")
    for qid, v, seed, m in jobs:  # no truncation: every retrieved passage is in the prompt in full
        assert all(r["text"] in m["prompt"] for r in m["retrieved"]) and len(m["retrieved"]) == 10, (qid, v)
    if a.dry_run:
        for qid, v, seed, m in jobs:
            print(f"  {qid} {v} seed {seed}: {m['prompt_chars']} prompt characters")
        return
    key = answer_dev.read_api_key(a.env)
    out_dir = APP / "checks" / f"upload_exp3_calls_{stamp}"
    out_dir.mkdir(parents=True)
    (out_dir / "offline.json").write_text(json.dumps(slim, ensure_ascii=False, indent=1))
    (out_dir / "reused_historical_B.json").write_text(json.dumps(
        [{"id": q, "version": v, "note": "prompt identical to B; B's historical answer applies"} for q, v in reused], indent=1))
    failures = 0
    with open(out_dir / "responses.jsonl", "w", encoding="utf-8") as f:
        for n, (qid, v, seed, m) in enumerate(jobs):
            if n:
                time.sleep(PAUSE_S)
            body = answer_dev.request_body(m["prompt"])
            body["seed"] = seed
            attempts = answer_dev.call_groq(key, body)
            last = attempts[-1].get("response", {}) if attempts else {}
            ok = bool(attempts) and attempts[-1].get("http_status") == 200
            failures += not ok
            choice = (last.get("choices") or [{}])[0]
            answer = (choice.get("message") or {}).get("content")
            f.write(json.dumps({"id": qid, "version": v, "seed": seed, "fresh": True, "question": rows[qid]["question"],
                                "retrieved": [{"rank": i + 1, "pid": r["pid"], "text": r["text"]} for i, r in enumerate(m["retrieved"])],
                                "prompt_chars": m["prompt_chars"], "duplicated_chars": m["duplicated_chars"],
                                "body": body, "attempts": attempts, "answer": answer, "ok": ok,
                                "finish_reason": choice.get("finish_reason"), "usage": last.get("usage"),
                                "citations": rag_core.check_citations(answer or "", m["retrieved_ids"])},
                               ensure_ascii=False) + "\n")
            u = last.get("usage") or {}
            print(f"  {qid} {v} seed {seed}: HTTP {attempts[-1].get('http_status') if attempts else '-'}, "
                  f"finish {choice.get('finish_reason')}, tokens {u.get('prompt_tokens')}+{u.get('completion_tokens')}")
    print(f"Request failures: {failures} of {len(jobs)}")
    print("Saved:", out_dir.relative_to(APP))


if __name__ == "__main__":
    main()
