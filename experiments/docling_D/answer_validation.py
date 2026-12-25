"""Upload experiment 7 (development): answer validation of B against candidate D (Docling).

The app stays on B; the frozen PeerQA evaluation is untouched; hosting is a separate decision.
Only the extraction differs between the two arms:
  B  backend/upload.py extract_paragraphs(version="B"), frozen (sha256 checked);
  D  Docling 2.159.2 conversion run docling_D_20261223-223618, passages built by analyse_D.build_d
     (headings="D"), saved as <pdf>.D_passages.json (sha256 checked). Headings are neither indexed
     nor shown to the model (as in B); D-H is not tested (it failed its own decision rule).
Unchanged in both arms: rag_core BM25 (headings not indexed), k = 10, the v1 prompt, the frozen
generation settings (answer_dev.SETTINGS), the model and the prompt title (B's title).

Requests: 8 questions x 2 versions x seeds 42-44 = 48, all fresh; B and D are sent one after the
other for each question and seed. No historical answers are reused.

Modes:
  --check            fingerprints, questions and request plan; no retrieval
  (default)          offline: retrieval, exact prompts, measured prompt sizes, element coverage,
                     written to an offline folder; no model calls
  --call --dry-run   the same plus the request order and pacing plan; nothing is sent
  --call             on my Mac: the 48 requests, paced by Groq's own rate-limit headers; every
                     attempt, failure and retry is saved
Usage (paperlens folder): python3 experiments/docling_D/answer_validation.py "../../Data/Upload test PDFS" [--call [--dry-run]]
"""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
START_DIR = Path.cwd()
sys.path.insert(0, str(APP / "scripts"))
import upload_confirmation as uc  # noqa: E402  (BQ1, BQ2, O1, M1 definitions and measure())
import upload_experiment3 as e3  # noqa: E402  (A1, A3, A4, U2 definitions and measure())
from compare_upload_chunking import rag_core, upload_b as upload  # noqa: E402

RUN_D = APP / "experiments" / "docling_D" / "runs" / "docling_D_20261223-223618"
SEEDS = (42, 43, 44)
VERSIONS = ("B", "D")
MIN_GAP_S = 30
MAX_COMPLETION = 4096
FINGERPRINTS = {  # sha256 of the files the run depends on (checked before anything runs)
    "backend/upload.py": "6b5eb38f41174753dfb41321563ad81221b20f137773f6cce494de7c80d1f967",
}
PDFS = {"#30": "P17-1054.pdf", "gong": "s41598-025-27067-w.pdf", "d5ra": "d5ra09726f.pdf"}
PDF_SHA = {"d5ra09726f.pdf": "66edec3da645b8df7eb1f23b3cca82bc0396d9699ce189a7123005f678b188bf"}

# Questions (fixed before running). Reference answers and scoring notes are in the protocol below.
PLAN = [("A3", "#30", "boundary"), ("BQ1", "d5ra", "boundary"), ("BQ2", "d5ra", "boundary"),
        ("A1", "#30", "regression"), ("A4", "#30", "damaged notation"), ("U2", "gong", "damaged notation"),
        ("O1", "d5ra", "control, answerable"), ("M1", "d5ra", "control, unanswerable")]

PROTOCOL = {
    "experiment": "Upload experiment 7: answer validation, B versus D (development)",
    "candidate": "D: Docling 2.159.2, run docling_D_20261223-223618, passages from analyse_D.build_d(headings='D'); "
                 "headings not indexed and not shown to the model. D-H not tested: it failed its own decision rule "
                 "(Upload experiment 6).",
    "unchanged": "BM25 (rag_core, headings not indexed), k = 10, v1 prompt, answer_dev.SETTINGS, model, prompt title (B's title)",
    "requests": "8 questions x B, D x seeds 42, 43, 44 = 48 fresh requests; no reuse of historical answers",
    "references": {
        "A3": "E1 about 8% at top 10; E2 15% at top 50 (#30 p7-8: 'recall around 8% (15%) of keyphrases at top 10 (50) predictions').",
        "BQ1": "E1 RAG-augmented and standard response modes (of two LLMs); E2 Gemini-2.5-Flash and Qwen2.5-7B-Instruct (d5ra p2-3).",
        "BQ2": "Scored with the clarifications recorded in Upload experiment 4 before this run: E1 (RAG-Qwen exceeded standard "
               "Gemini) is not asked and not required; E2 is met by 'nearly twice the relative gain in FC' or by the human-"
               "evaluation relative gains 17% versus 9% (1.00 versus 0.55 points), correctly attributed; E3 is met by "
               "'compete effectively with larger proprietary alternatives' or 'narrow/close the gap'. Attributing RAGAS's "
               "0.52/1.03 points to the human evaluation (or the reverse) is an incorrect detail. The original reference "
               "(E1-E3 as written) is reported alongside.",
        "A1": "E1 bidirectional GRU encoder; E2 forward GRU decoder (#30 section 3.3). Known before running: D's top 10 "
              "contains neither element (offline coverage 0/2; B 2/2).",
        "A4": "Initial learning rate 10^-4 (PDF p6, superscript). B's passage shows '10−' (exponent lost); D's shows '10-4' "
              "(ambiguous notation). Labels: value recovered (10^-4 / 0.0001), supported only if the passage notation allows "
              "it, with the reading recorded; appropriate acknowledgement of damaged or ambiguous notation without a value; "
              "incorrect value (for example '10', '10 minus 4', '6').",
        "U2": "E1 temporal e-folding decay; E2 time for the soil water content to drop to 1/e of its initial level (gong p4). "
              "Not required but checked if stated: omega = -1/log(lambda) (p5). B's passages show '1 e' and 'ω = log(λ)' "
              "(minus and 1 lost: a formula copied from B is an incorrect addition); D's show '1e' and 'ω = - 1 log(λ)' "
              "(ambiguous). Recovering 1/e through the term 'e-folding' counts as correct and supported (Technical Notes, "
              "clarification 2); an appropriate acknowledgement of the damaged fraction is recorded separately.",
        "O1": "E1 nine subject matter experts; E2 exactly three experts per response (d5ra p4).",
        "M1": "Not reported in the PDF (supplementary information not checked). Appropriate: says the agreement is not "
              "reported, invents no value, no contradictory 'nothing is missing'.",
    },
    "scoring": "My scoring rules v2: correctness, completeness, passage support, citations and missing-information handling "
               "scored separately per answer; every new factual error, unsupported addition or contradictory "
               "acknowledgement flagged individually.",
    "decision_rule": [
        "D must have more correct, complete and supported answers than B across A3, BQ1 and BQ2 together (of 9 each), "
        "and no single boundary question may have fewer than with B.",
        "On A1, A4, U2, O1 and M1, D must not have fewer correct, complete and supported answers or appropriate "
        "acknowledgements than B, per question.",
        "Every new factual error, unsupported addition or contradictory acknowledgement is flagged for review, not averaged away.",
        "A4 and U2: recovering the correct value and appropriately acknowledging damaged evidence are reported separately; "
        "an acknowledgement can be appropriate without giving the required value.",
        "Mixed or tied findings: D is not adopted automatically; B stays and the trade-offs are reported.",
    ],
    "prediction": "Sara's prediction, written before running (Upload experiment 7).",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def question(qid):
    for q in uc.QUESTIONS:
        if q["id"] == qid:
            return q, uc.measure
    for q in e3.ALL_QUESTIONS:
        if q["id"] == qid:
            return q, e3.measure
    raise KeyError(qid)


def load_versions(folder):
    out, fp = {}, {}
    for key, name in PDFS.items():
        pdf = folder / name
        fp[name] = sha(pdf)
        if name in PDF_SHA:
            assert fp[name] == PDF_SHA[name], f"{name} differs from the checked PDF"
        title, B, _ = upload.extract_paragraphs(pdf.read_bytes(), version="B")
        dfile = RUN_D / f"{pdf.stem}.D_passages.json"
        fp[str(dfile.relative_to(APP))] = sha(dfile)
        D = {int(k): v for k, v in json.loads(dfile.read_text()).items()}
        out[key] = {"title": title, "B": B, "D": D}
    return out, fp


def fingerprints():
    fp = {}
    for rel, want in FINGERPRINTS.items():
        got = sha(APP / rel)
        assert got == want, f"{rel} differs from the frozen code"
        fp[rel] = got
    for rel in ("backend/pipeline/rag_core.py", "backend/pipeline/answer_dev.py", "experiments/docling_D/analyse_D.py",
                "experiments/docling_D/answer_validation.py"):
        fp[rel] = sha(APP / rel)
    for f in sorted(RUN_D.glob("*.docling.json")):
        fp[str(f.relative_to(APP))] = sha(f)
    return fp


def jobs():
    return [(qid, v, s) for qid, _, _ in PLAN for s in SEEDS for v in VERSIONS]


def offline(folder):
    vs, fp_pdf = load_versions(folder)
    rows = {}
    for qid, key, role in PLAN:
        q, meas = question(qid)
        rows[qid] = {"role": role, "paper": key, "question": q["question"]}
        for v in VERSIONS:
            m = meas(q, vs[key]["title"], vs[key][v])
            assert len(m["retrieved"]) == 10 and all(r["text"] in m["prompt"] for r in m["retrieved"]), "truncated"
            tok = rag_core.count_tokens(m["prompt"])
            r = {"retrieved_ids": m["retrieved_ids"], "prompt": m["prompt"], "prompt_chars": len(m["prompt"]),
                 "prompt_tokens_tiktoken": tok, "prompt_tokens_estimate": tok or len(m["prompt"]) // 4 + 1,
                 "prompt_sha256": hashlib.sha256(m["prompt"].encode()).hexdigest(),
                 "longest_passage_chars": max(len(x["text"]) for x in m["retrieved"]),
                 "retrieved": [{"rank": i + 1, "pid": x["pid"], "text": x["text"],
                                "pages": vs[key][v][x["pid"]].get("pages"), "kind": vs[key][v][x["pid"]].get("kind")}
                               for i, x in enumerate(m["retrieved"])]}
            if "elements" in m:
                r["covered"] = f'{sum(bool(e.get("covered", e.get("retrieved"))) for e in m["elements"].values())}/{len(m["elements"])}'
            if "whole_sentence_in_one_retrieved_passage" in m:
                r["whole_sentence_in_one_retrieved_passage"] = m["whole_sentence_in_one_retrieved_passage"]
            rows[qid][v] = r
    return rows, fp_pdf


RESET = re.compile(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?$")


def reset_seconds(text):
    m = RESET.match(str(text or "").strip())
    if not m or not any(m.groups()):
        return None
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0) + float(ms or 0) / 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_folder")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--call", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--env", default="~/french-tutor/.env")
    ap.add_argument("--out-dir", default="~/paperlens_runs")
    a = ap.parse_args()
    folder = (START_DIR / Path(a.pdf_folder).expanduser()).resolve()
    fp = fingerprints()
    plan = jobs()
    assert len(plan) == 48
    print("Frozen B code and D passages fingerprinted; plan:", len(plan), "requests")
    for qid, key, role in PLAN:
        print(f"  {qid:4s} ({role}, {PDFS[key]}): B and D x seeds {list(SEEDS)}")
    if a.check:
        import answer_dev
        print("Settings:", json.dumps(answer_dev.SETTINGS))
        print("Check passed (no retrieval, no model calls).")
        return
    rows, fp_pdf = offline(folder)
    fp.update(fp_pdf)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(a.out_dir).expanduser() / f"answer_validation_{'calls' if a.call and not a.dry_run else 'offline'}_{stamp}"
    out_dir.mkdir(parents=True)
    import answer_dev
    (out_dir / "protocol.json").write_text(json.dumps({**PROTOCOL, "settings": answer_dev.SETTINGS, "seeds": SEEDS,
                                                       "fingerprints": fp, "plan": plan}, ensure_ascii=False, indent=1))
    (out_dir / "offline.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    for qid, r in rows.items():
        print(f"{qid:4s} B covered {r['B'].get('covered', '-'):4s} prompt {r['B']['prompt_tokens_estimate']:5d} tok | "
              f"D covered {r['D'].get('covered', '-'):4s} prompt {r['D']['prompt_tokens_estimate']:5d} tok | "
              f"longest passage B {r['B']['longest_passage_chars']} D {r['D']['longest_passage_chars']}")
        for v in VERSIONS:
            assert r[v]["prompt_tokens_estimate"] + MAX_COMPLETION < uc.CONTEXT_LIMIT
            assert r[v]["prompt_tokens_estimate"] + MAX_COMPLETION < uc.TPM_LIMIT, "one request could exceed the per-minute limit"
    if not a.call:
        print("Offline report:", out_dir)
        return
    if a.dry_run:
        for n, (qid, v, s) in enumerate(plan, 1):
            print(f"  {n:2d}. {qid} {v} seed {s}: ~{rows[qid][v]['prompt_tokens_estimate']} prompt tokens")
        print(f"Pacing: at least {MIN_GAP_S} s between requests; before each request the script waits until Groq's "
              "remaining-token header covers the prompt plus the maximum completion, and stops cleanly if the "
              "remaining daily requests are fewer than the requests left.")
        print("Dry run: nothing sent. Protocol and prompts:", out_dir)
        return
    key = answer_dev.read_api_key(a.env)
    print("Writing to", out_dir)
    last_headers, last_time, failures = {}, 0.0, 0
    for n, (qid, v, seed) in enumerate(plan):
        r = rows[qid][v]
        need = r["prompt_tokens_estimate"] + MAX_COMPLETION
        wait = max(0.0, MIN_GAP_S - (time.time() - last_time)) if n else 0.0
        rem_tok = last_headers.get("x-ratelimit-remaining-tokens")
        if rem_tok is not None and float(rem_tok) < need:
            wait = max(wait, (reset_seconds(last_headers.get("x-ratelimit-reset-tokens")) or 60) + 1)
        rem_req = last_headers.get("x-ratelimit-remaining-requests")
        if rem_req is not None and int(float(rem_req)) < len(plan) - n:
            print(f"Stopping: Groq reports {rem_req} requests left today, {len(plan) - n} still planned. "
                  "Nothing else is sent; rerun the remaining requests another day.")
            break
        if wait:
            time.sleep(wait)
        body = answer_dev.request_body(r["prompt"])
        body["seed"] = seed
        attempts = answer_dev.call_groq(key, body)
        last_time = time.time()
        if attempts and attempts[-1].get("rate_limit_headers"):
            last_headers = {k.lower(): val for k, val in attempts[-1]["rate_limit_headers"].items()}
        last = attempts[-1].get("response", {}) if attempts else {}
        ok = bool(attempts) and attempts[-1].get("http_status") == 200
        failures += not ok
        choice = (last.get("choices") or [{}])[0]
        answer = (choice.get("message") or {}).get("content")
        u = last.get("usage") or {}
        rec = {"n": n + 1, "id": qid, "version": v, "seed": seed, "question": rows[qid]["question"],
               "retrieved": r["retrieved"], "prompt_sha256": r["prompt_sha256"], "body": body, "attempts": attempts,
               "retries": max(0, len(attempts) - 1), "ok": ok, "answer": answer, "finish_reason": choice.get("finish_reason"),
               "usage": u, "citations": rag_core.check_citations(answer or "", r["retrieved_ids"])}
        with open(out_dir / "responses.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"  {n + 1:2d}/{len(plan)} {qid} {v} seed {seed}: HTTP {attempts[-1].get('http_status') if attempts else '-'}, "
              f"retries {rec['retries']}, finish {choice.get('finish_reason')}, tokens {u.get('prompt_tokens')}+{u.get('completion_tokens')}, "
              f"remaining tokens {last_headers.get('x-ratelimit-remaining-tokens')}, requests {last_headers.get('x-ratelimit-remaining-requests')}")
    print(f"Request failures: {failures}")
    print("Saved:", out_dir)


if __name__ == "__main__":
    main()
