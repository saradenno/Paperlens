"""Step 3: first model calls on my development examples (#30, #0, #1) only.

For each development example this script:
  1. retrieves the top k paragraphs with BM25 (rag_core.py),
  2. builds the RAG prompt and the title-only baseline prompt (prompt version in rag_core.py),
  3. sends them to openai/gpt-oss-20b on Groq, one request at a time, with a pause
     between requests (Groq's free plan allows 8,000 tokens per minute),
  4. saves every request (without the API key), the full response, the measured token
     usage, the finish reason, the rate-limit headers, the settings and the backend.

My main evaluation questions cannot be run with this script.

API key: read from the environment variable GROQ_API_KEY, or from ~/french-tutor/.env
(a line GROQ_API_KEY=...). The key is never printed, logged or saved.

Run from the 02_Skills folder:
  python Code/answer_dev.py --dry-run        (builds and shows what would be sent; no API call)
  python Code/answer_dev.py                  (all three examples, RAG and baseline: 6 requests)
  python Code/answer_dev.py --question 30 --mode rag

Needs: pip install rank-bm25 requests
"""

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from rag_core import (PROMPT_VERSION, BM25Retriever, build_baseline_prompt,  # noqa: E402
                      build_rag_prompt, check_citations, load_paper, paper_title_info)

DEV = ("30", "0", "1")
SCREENING = "Data/Question screening.csv"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Generation settings (draft; frozen before main-evaluation outputs are generated).
# Same sampling settings as my Deep Dive pilot. Groq's own example for gpt-oss-20b uses
# temperature 0.6 and top_p 0.95, so this is a choice I record, not a given.
SETTINGS = {
    "backend": "groq",
    "model": "openai/gpt-oss-20b",
    "retrieval": "BM25 (rank-bm25; lowercase word tokens; title and headings not indexed)",
    "k": 10,
    "prompt_version": PROMPT_VERSION,
    "temperature": 1.0,
    "top_p": 1.0,
    "reasoning_effort": "medium",
    "include_reasoning": True,
    "max_completion_tokens": 4096,  # set explicitly; a finish_reason of "length" means the answer was cut off
    "seed": 42,
}


# Files that determine the development inputs and responses: the prompt and pipeline code
# (prompts, BM25 retrieval and k, paragraph ordering, title cleanup, the filter code), this
# runner (generation settings and request format), the question data, the approved
# article-only filter and the PeerQA papers. Their fingerprints are recorded when a run
# starts and checked again at the end; freeze_v1.py requires all of them to match.
RUN_INPUT_FILES = (
    "Code/rag_core.py",
    "Code/answer_dev.py",
    "Data/Question screening.csv",
    "Data/Article-only filter.csv",
    "peerqa-data-v1.0/papers.jsonl",
)


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprints():
    """SHA-256 of every run input file; stops with an explanation if one is missing."""
    missing = [rel for rel in RUN_INPUT_FILES if not Path(rel).is_file()]
    if missing:
        raise SystemExit("Run from the 02_Skills folder; these input files were not found: " + ", ".join(missing))
    return {rel: sha256_file(rel) for rel in RUN_INPUT_FILES}


def environment():
    """Python and library versions and the input-file fingerprints, recorded at the start of a run."""
    import platform
    from importlib.metadata import PackageNotFoundError, version
    libs = {}
    for pkg in ("rank-bm25", "requests", "numpy"):
        try:
            libs[pkg] = version(pkg)
        except PackageNotFoundError:
            libs[pkg] = "not installed"
    return {"python": platform.python_version(), "libraries": libs, "sha256": fingerprints()}


def read_api_key(env_file):
    key = os.environ.get("GROQ_API_KEY")
    if key:
        return key
    path = Path(env_file).expanduser()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("GROQ_API_KEY") and "=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit(f"No GROQ_API_KEY found in the environment or in {path} (the key itself is never shown).")


def load_question(nr):
    with open(SCREENING, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["candidate_nr"] == nr:
                return row
    raise SystemExit(f"#{nr} not found")


def build_jobs(questions, modes, k):
    jobs = []
    for nr in questions:
        row = load_question(nr)
        question = row["clarified_question"] or row["original_question"]
        title, paras = load_paper(row["paper_id"])
        info = paper_title_info(row["paper_id"])  # raw title and any F1000 status, for the record
        passages = BM25Retriever(paras).retrieve(question, k)
        for mode in modes:
            prompt = build_rag_prompt(title, question, passages) if mode == "rag" else build_baseline_prompt(title, question)
            jobs.append({"question_nr": f"#{nr}", "question": question, "paper_id": row["paper_id"], "title": title,
                         "title_raw": info["raw_title"], "title_status": info["title_status"],
                         "mode": mode, "prompt": prompt,
                         "retrieved": [{"pid": f"P{p['pid']}", "score": p["score"], "text": p["text"]}
                                       for p in passages] if mode == "rag" else []})
    return jobs


def request_body(prompt):
    body = {"model": SETTINGS["model"], "messages": [{"role": "user", "content": prompt}]}
    for key in ("temperature", "top_p", "reasoning_effort", "include_reasoning", "max_completion_tokens", "seed"):
        body[key] = SETTINGS[key]
    return body


def call_groq(api_key, body, max_attempts=3):
    """One request. On HTTP 429 (rate limit), wait as Groq says and try again, recording every attempt."""
    attempts = []
    for attempt in range(1, max_attempts + 1):
        started = datetime.now(timezone.utc).isoformat()
        try:
            r = requests.post(GROQ_URL, json=body, timeout=180,
                              headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
            rate = {h: v for h, v in r.headers.items() if h.lower().startswith(("x-ratelimit", "retry-after"))}
            info = {"attempt": attempt, "started_utc": started, "http_status": r.status_code, "rate_limit_headers": rate}
            try:
                info["response"] = r.json()
            except ValueError:
                info["response_text"] = r.text[:2000]
            attempts.append(info)
            if r.status_code == 429 and attempt < max_attempts:
                wait = float(r.headers.get("retry-after", 60))
                print(f"    rate limited (429); waiting {wait:.0f} s, then trying again")
                time.sleep(wait + 1)
                continue
            return attempts
        except requests.RequestException as e:
            attempts.append({"attempt": attempt, "started_utc": started, "error": f"{type(e).__name__}: {e}"})
            return attempts
    return attempts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--question", choices=DEV, help="one development example (default: all three)")
    ap.add_argument("--mode", choices=["rag", "baseline", "both"], default="both")
    ap.add_argument("--wait", type=int, default=65, help="seconds to wait between requests")
    ap.add_argument("--env-file", default="~/french-tutor/.env")
    ap.add_argument("--dry-run", action="store_true", help="build the requests and show them, without calling Groq")
    a = ap.parse_args()

    questions = [a.question] if a.question else list(DEV)
    modes = ["rag", "baseline"] if a.mode == "both" else [a.mode]
    jobs = build_jobs(questions, modes, SETTINGS["k"])
    print(f"{len(jobs)} request(s): " + ", ".join(f"{j['question_nr']} {j['mode']}" for j in jobs))

    if a.dry_run:
        for j in jobs:
            print(f"\n--- {j['question_nr']} {j['mode']} (first 600 characters) ---\n{j['prompt'][:600]}")
        print("\nDry run: nothing was sent. Settings:", json.dumps(SETTINGS))
        return

    env = environment()  # fingerprints recorded at the start, before any request is sent
    api_key = read_api_key(a.env_file)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    outdir = Path("Outputs/step3_dev_runs") / stamp
    outdir.mkdir(parents=True, exist_ok=False)  # never overwrite a finished run
    (outdir / "settings.json").write_text(json.dumps({"saved": stamp, "settings": SETTINGS,
                                                       "wait_between_requests_s": a.wait,
                                                       "environment": env}, indent=1), encoding="utf-8")
    responses_path = outdir / "responses.jsonl"
    readable = [f"# Development run {stamp}\n", f"Settings: {json.dumps(SETTINGS)}\n"]

    for i, j in enumerate(jobs):
        if i > 0:
            print(f"  waiting {a.wait} s before the next request (tokens per minute limit)")
            time.sleep(a.wait)
        print(f"{j['question_nr']} {j['mode']}: sending")
        body = request_body(j["prompt"])
        attempts = call_groq(api_key, body)
        last = attempts[-1]
        resp = last.get("response") or {}
        choice = (resp.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        record = {**{k: v for k, v in j.items() if k != "prompt"}, "request_body": body,  # no API key in here
                  "attempts": attempts, "http_status": last.get("http_status"),
                  "model_returned": resp.get("model"), "finish_reason": choice.get("finish_reason"),
                  "usage": resp.get("usage"), "answer": msg.get("content"), "reasoning": msg.get("reasoning"),
                  "error": last.get("error") or (resp.get("error") if isinstance(resp.get("error"), dict) else None),
                  "backend": SETTINGS["backend"]}
        if j["mode"] == "rag":  # recognises [P74] and 【P74】; flags cited IDs that were not supplied
            record["citations"] = check_citations(record["answer"], [int(p["pid"][1:]) for p in j["retrieved"]])
        with open(responses_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        usage = record["usage"] or {}
        print(f"  status {record['http_status']}, finish_reason {record['finish_reason']}, "
              f"prompt_tokens {usage.get('prompt_tokens')}, completion_tokens {usage.get('completion_tokens')}")
        readable += [f"\n## {j['question_nr']} — {j['mode']}\n", f"Question: {j['question']}\n",
                     (f"Retrieved: {', '.join(p['pid'] for p in j['retrieved'])}\n" if j["retrieved"] else ""),
                     f"Finish reason: {record['finish_reason']}; usage: {json.dumps(usage)}\n",
                     f"\n{record['answer'] or '(no answer: see responses.jsonl)'}\n"]

    (outdir / "answers_for_reading.md").write_text("".join(readable), encoding="utf-8")
    end = fingerprints()  # check that no input file changed while the run was going on
    changed = [rel for rel in RUN_INPUT_FILES if end[rel] != env["sha256"][rel]]
    (outdir / "fingerprints_at_end.json").write_text(json.dumps(
        {"sha256": end, "changed_during_run": changed}, indent=1), encoding="utf-8")
    if changed:
        print("WARNING: these input files changed during the run, so it cannot be used for freezing: "
              + ", ".join(changed))
    print(f"\nSaved to {outdir}")


if __name__ == "__main__":
    main()
