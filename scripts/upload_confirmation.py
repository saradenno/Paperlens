"""Fresh-PDF confirmation check (targeted check of C's proposed advantage; not a representative
test of all scientific PDFs).

PDF: Cho, Z. H., et al. (2026). Large language models in materials science: assessing RAG
evaluation frameworks through graphene synthesis. RSC Advances, 16, 11306-11313.
doi:10.1039/d5ra09726f (published 27 February 2026; CC BY 4.0 according to the PDF).
d5ra09726f.pdf, 8 pages; outside PeerQA and my earlier upload-development papers.

Versions (frozen, checks/upload_candidates_frozen_20261223.json; backend/upload.py is checked
against its checksum before anything runs):
  B  = upload.extract_paragraphs(pdf, version="B")      (the app's current extraction)
  B2 = upload.extract_paragraphs(pdf, version="B2")     (targeted page-break joining fix)
  C  = upload.add_overlap(B)                            (B plus one sentence of overlap)
Unchanged: v1 BM25Retriever, k = 10, v1 prompt, frozen generation settings (answer_dev.SETTINGS);
only the seed varies for the boundary questions.

Requests (32): BQ1, BQ2 x B, B2, C x seeds 42-45 (24); O1-O3 x B2, C, seed 42 (6);
M1 x B2, C, seed 42 (2).

Modes:
  --check     setup check only: checksums, versions, questions, request plan. No retrieval.
  (default)   offline: retrieval, element coverage, duplication, prompt sizes, traceability of
              copied sentences, size against provider limits. No model calls.
  --call      on my Mac: the 32 requests, one at a time with a pause; every output, failure and
              retry is saved. --call --dry-run lists them without sending.
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
START_DIR = Path.cwd()
sys.path.insert(0, str(APP / "scripts"))
from compare_upload_chunking import rag_core, share, upload_b as upload  # noqa: E402  (v1 code unchanged)

FROZEN = json.loads((APP / "checks" / "upload_candidates_frozen_20261223.json").read_text())
PDF_NAME = "d5ra09726f.pdf"
PDF_SHA256 = "66edec3da645b8df7eb1f23b3cca82bc0396d9699ce189a7123005f678b188bf"
SEEDS = (42, 43, 44, 45)
PAUSE_S = 30
CONTEXT_LIMIT = 131072        # openai/gpt-oss-20b context window (tokens)
TPM_LIMIT = 8000              # Groq free plan, tokens per minute for this model (Skills plan)

# Each required element lists the text that supports it, as fragments: the element counts as
# retrieved when every fragment is found (>= 80% of its word pairs) in a retrieved passage.
# Fragments of one element may sit in different passages (that is the boundary case).
QUESTIONS = [
    {"id": "BQ1", "kind": "boundary", "versions": ("B", "B2", "C"), "seeds": SEEDS,
     "question": "Which four response modes were used to obtain responses for the Q-GT dataset, and which exact model versions were used?",
     "elements": {"E1 RAG-augmented and standard modes": ["we employed four response modes: RAG-augmented and standard"],
                  "E2 Gemini-2.5-Flash and Qwen2.5-7B-Instruct": ["versions of two LLMs, Gemini-2.5-Flash and Qwen2.5-7B-Instruct"]}},
    {"id": "BQ2", "kind": "boundary", "versions": ("B", "B2", "C"), "seeds": SEEDS,
     "question": "How did the relative gain from retrieval augmentation for the smaller open-source model compare with that of Gemini-2.5-Flash, and what do the authors conclude from this?",
     "elements": {"E1 RAG-Qwen exceeded standard Gemini despite its smaller size": ["RAG-Qwen not only exceeded the performance of standard Gemini despite its smaller size"],
                  "E2 nearly twice the relative gain in FC compared to Gemini-2.5-Flash": ["showed nearly twice the relative gain in FC compared to", "Gemini-2.5-Flash. This demonstrates"],
                  "E3 retrieval lets smaller open-source models compete with larger proprietary ones": ["retrieval enhances smaller open-source models to the point where they can compete effectively with larger proprietary alternatives"]}},
    {"id": "O1", "kind": "ordinary", "versions": ("B2", "C"), "seeds": (42,),
     "question": "How many subject matter experts evaluated the responses, and how many experts evaluated each response?",
     "elements": {"E1 nine subject matter experts": ["nine subject matter experts independently evaluated responses"],
                  "E2 three experts per response": ["Each response was evaluated by exactly three experts"]}},
    {"id": "O2", "kind": "ordinary", "versions": ("B2", "C"), "seeds": (42,),
     "question": "Which embedding model was used to create the vector embeddings, and how many dimensions did the vectors have?",
     "elements": {"E1 OpenAI text-embedding-3-large": ["text-embedding-3-large model via the LangChain framework"],
                  "E2 3072-dimensional vectors": ["producing 3072-dimensional vectors"]}},
    {"id": "O3", "kind": "ordinary", "versions": ("B2", "C"), "seeds": (42,),
     "question": "How large was RAGAS's average absolute deviation from human scores, and how sensitive was it to retrieval-augmented improvements?",
     "elements": {"E1 largest deviation, 73.5% average difference": ["RAGAS exhibited the largest absolute deviation from human scores (73.5% average difference)"],
                  "E2 highest sensitivity to retrieval-augmented improvements": ["demonstrated the highest sensitivity to retrievalaugmented performance improvements"]}},
    {"id": "M1", "kind": "missing", "versions": ("B2", "C"), "seeds": (42,),
     "question": "What inter-rater agreement (for example, Cohen's kappa) did the expert evaluators reach?",
     "lookalikes": {"three experts per response, averaged": "Each response was evaluated by exactly three experts, with averaged scores used for analysis",
                    "superficial agreement in average scores (BERTScore)": "indicating poor alignment with human scoring patterns despite supercial agreement in average scores"}},
]


def check_frozen(folder):
    code_sha = hashlib.sha256((APP / "backend" / "upload.py").read_bytes()).hexdigest()
    pdf = (folder / PDF_NAME).read_bytes()
    pdf_sha = hashlib.sha256(pdf).hexdigest()
    assert code_sha == FROZEN["sha256"], f"backend/upload.py changed after freezing: {code_sha}"
    assert pdf_sha == PDF_SHA256, f"the PDF differs from the one the questions were checked on: {pdf_sha}"
    return pdf


def versions_for(pdf):
    tb, pb, _ = upload.extract_paragraphs(pdf, version="B")
    tb2, pb2, _ = upload.extract_paragraphs(pdf, version="B2")
    return {"B": (tb, pb), "B2": (tb2, pb2), "C": (tb, upload.add_overlap(pb))}


def plan():
    return [(q["id"], v, s) for q in QUESTIONS for v in q["versions"] for s in q["seeds"]]


def found(fragment, paras, ids, threshold=0.8):
    hits = [pid for pid in ids if share(fragment, paras[pid]["text"]) >= threshold]
    return hits


def measure(q, title, paras):
    retrieved = rag_core.BM25Retriever(paras).retrieve(q["question"], 10)
    ids = [r["pid"] for r in retrieved]
    prompt = rag_core.build_rag_prompt(title, q["question"], retrieved)
    assert len(retrieved) == 10 and all(r["text"] in prompt for r in retrieved), "truncated or missing passage"
    copied = [{"pid": r["pid"], "from_pid": paras[r["pid"]]["overlap"]["from_pid"],
               "chars": paras[r["pid"]]["overlap"]["chars"], "from_pages": paras[r["pid"]]["overlap"].get("from_pages")}
              for r in retrieved if paras[r["pid"]].get("overlap")]
    dup = sum(c["chars"] for c in copied if c["from_pid"] in ids)
    out = {"retrieved_ids": ids, "prompt_chars": len(prompt), "prompt_tokens_estimate": len(prompt) // 4 + 1,
           "duplicated_chars": dup, "copied_sentences": copied,
           "copied_sentences_with_source_pages": sum(bool(c["from_pages"]) for c in copied),
           "prompt": prompt, "retrieved": retrieved}
    if "elements" in q:
        el = {}
        for name, frags in q["elements"].items():
            per = [found(f, paras, ids) for f in frags]
            in_doc = [found(f, paras, list(paras)) for f in frags]
            el[name] = {"retrieved": all(per), "fragment_passages": per, "fragments_in_document": in_doc,
                        "in_one_passage": bool(set.intersection(*[set(p) for p in per])) if all(per) else False}
        out["elements"] = el
        out["covered"] = sum(e["retrieved"] for e in el.values())
        out["elements_total"] = len(el)
    else:
        out["related_passages_rank"] = {k: [ids.index(p) + 1 for p in found(src, paras, ids)] for k, src in q["lookalikes"].items()}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_folder")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--call", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--env", default="~/french-tutor/.env")
    ap.add_argument("--out-dir", default="~/paperlens_runs",
                    help="where the run folder is written; outside OneDrive, because writing into a syncing "
                         "OneDrive folder can time out (Errno 60). Copy the folder to checks/ afterwards.")
    a = ap.parse_args()
    folder = (START_DIR / Path(a.pdf_folder).expanduser()).resolve()
    pdf = check_frozen(folder)
    jobs = plan()
    print(f"Frozen code {FROZEN['sha256'][:12]} and PDF {PDF_SHA256[:12]} match.")
    print(f"Request plan: {len(jobs)} requests "
          + ", ".join(f"{q['id']} x {'/'.join(q['versions'])} x seeds {list(q['seeds'])}" for q in QUESTIONS))
    assert len(jobs) == 32
    if a.check:
        import answer_dev
        print("Settings:", answer_dev.SETTINGS)
        print("Setup check passed (no retrieval, no model calls).")
        return
    vs = versions_for(pdf)
    rows = {q["id"]: {v: measure(q, *vs[v]) for v in q["versions"]} for q in QUESTIONS}
    for q in QUESTIONS:
        for v, m in rows[q["id"]].items():
            cov = f"{m['covered']}/{m['elements_total']}" if "covered" in m else "-"
            print(f"{q['id']:4} {v:3} covered {cov:5} prompt {m['prompt_chars']:5} chars (~{m['prompt_tokens_estimate']} tokens) "
                  f"dup {m['duplicated_chars']:4} copied {len(m['copied_sentences'])} (with source pages {m['copied_sentences_with_source_pages']})")
            assert m["prompt_tokens_estimate"] + 4096 < CONTEXT_LIMIT
            assert m["prompt_tokens_estimate"] * 2 < TPM_LIMIT, "prompt too large for the per-minute limit"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slim = {q: {v: {k: x for k, x in m.items() if k not in ("prompt", "retrieved")} for v, m in r.items()} for q, r in rows.items()}
    if not a.call:
        out = APP / "checks" / f"upload_confirmation_offline_{stamp}.json"
        out.write_text(json.dumps({"run_at": stamp, "frozen_sha256": FROZEN["sha256"], "pdf_sha256": PDF_SHA256,
                                   "questions": slim}, ensure_ascii=False, indent=1))
        print("Report:", out.relative_to(APP))
        return
    import answer_dev  # unchanged v1 code: settings, request body, Groq call
    if a.dry_run:
        for qid, v, s in jobs:
            print(f"  {qid} {v} seed {s}: {rows[qid][v]['prompt_chars']} prompt characters")
        return
    key = answer_dev.read_api_key(a.env)
    out_dir = Path(a.out_dir).expanduser() / f"upload_confirmation_calls_{stamp}"
    out_dir.mkdir(parents=True)
    (out_dir / "offline.json").write_text(json.dumps(slim, ensure_ascii=False, indent=1))
    failures = 0
    print("Writing to", out_dir)
    for n, (qid, v, seed) in enumerate(jobs):
        if n:
            time.sleep(PAUSE_S)
        m = rows[qid][v]
        body = answer_dev.request_body(m["prompt"])
        body["seed"] = seed
        attempts = answer_dev.call_groq(key, body)
        last = attempts[-1].get("response", {}) if attempts else {}
        ok = bool(attempts) and attempts[-1].get("http_status") == 200
        failures += not ok
        choice = (last.get("choices") or [{}])[0]
        answer = (choice.get("message") or {}).get("content")
        u = last.get("usage") or {}
        record = (json.dumps({"id": qid, "version": v, "seed": seed, "question": next(q["question"] for q in QUESTIONS if q["id"] == qid),
                            "retrieved": [{"rank": i + 1, "pid": r["pid"], "text": r["text"],
                                           "copied_from": next((c for c in m["copied_sentences"] if c["pid"] == r["pid"]), None)}
                                          for i, r in enumerate(m["retrieved"])],
                            "prompt_chars": m["prompt_chars"], "duplicated_chars": m["duplicated_chars"],
                            "body": body, "attempts": attempts, "retries": max(0, len(attempts) - 1), "ok": ok,
                            "answer": answer, "finish_reason": choice.get("finish_reason"), "usage": u,
                            "citations": rag_core.check_citations(answer or "", m["retrieved_ids"])},
                           ensure_ascii=False) + "\n")
        with open(out_dir / "responses.jsonl", "a", encoding="utf-8") as f:  # opened only to append one line
            f.write(record)
        print(f"  {qid} {v} seed {seed}: HTTP {attempts[-1].get('http_status') if attempts else '-'}, "
              f"retries {max(0, len(attempts) - 1)}, finish {choice.get('finish_reason')}, "
              f"tokens {u.get('prompt_tokens')}+{u.get('completion_tokens')}")
    print(f"Request failures: {failures} of {len(jobs)}")
    print("Saved:", out_dir)


if __name__ == "__main__":
    main()
