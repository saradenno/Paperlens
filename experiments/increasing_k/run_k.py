"""Increasing-k experiment (k = 10, 20, 30): the model calls, split over two days.

Design and prediction: PREDICTION.md (recorded before the offline check). Feasibility: offline_check.py.
Unchanged: PeerQA's extracted paragraphs with my approved article-only filter, BM25 (rag_core), the v1
prompt, the model and the frozen generation settings including seed 42 (answer_dev.SETTINGS). Only k
changes. My frozen evaluation files are not written to; everything is saved in a new run folder.

Requests: 19 questions x k = 10, 20, 30 = 57, all fresh (k = 10 is a fresh arm, not the frozen run).
For each question the three k values are sent one after the other, so a stop never leaves a question
with only some of its k values. The two days are mixed and balanced by estimated tokens, so each day has
answerable and unanswerable questions: day A = 6 answerable + 4 unanswerable (30 requests), day B =
6 answerable + 3 unanswerable (27 requests); each day stays well under Groq's daily limits.

Modes:
  --check                fingerprints and the plan; no retrieval, no model calls
  --day A|B --dry-run    builds every prompt, checks that k = 10 equals my frozen run's prompts, shows
                         the order, sizes and pacing; nothing is sent
  --day A|B --call       on my Mac: sends that day's requests, at least 65 s apart, paced by Groq's
                         rate-limit headers; every attempt, failure and retry is saved
  --resume <folder>      with --call: continue an interrupted run in the same folder (skips the
                         question/k pairs that already have an HTTP 200 answer)

Run from the 02_Skills folder:
  python3 App/paperlens/experiments/increasing_k/run_k.py --check
  python3 App/paperlens/experiments/increasing_k/run_k.py --day A --dry-run
  python3 App/paperlens/experiments/increasing_k/run_k.py --day A --call
"""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path("Code").resolve()))
import answer_dev  # noqa: E402
import rag_core  # noqa: E402
from answer_dev import SETTINGS, build_jobs  # noqa: E402

KS = (10, 20, 30)
MIN_GAP_S = 65
MAX_COMPLETION_SEEN = 821      # largest completion in my frozen main run; used to wait for room per minute
DAILY_TOKEN_STOP = 190_000     # stop before Groq's 200,000 tokens per day, counting this run's measured usage
FROZEN_RUN = Path("Outputs/evaluation_runs/20261219-121844_main/responses.jsonl")
USED = ["Code/rag_core.py", "Code/answer_dev.py", "Data/Article-only filter.csv", "Data/Question screening.csv",
        "Data/Element support maps (structured).json", "peerqa-data-v1.0/papers.jsonl"]
# fixed before any call; chosen by estimated prompt tokens so both days need about the same budget
DAY_A = ["20", "47", "73", "75", "115", "31", "58", "13", "18", "B-ecbcef29"]
RESET = re.compile(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?$")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def reset_seconds(text):
    m = RESET.match(str(text or "").strip())
    if not m or not any(m.groups()):
        return None
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0) + float(ms or 0) / 1000


def fingerprints():
    manifest = json.loads(Path("Config/v1/manifest.json").read_text(encoding="utf-8"))
    bad = [p for p in USED if sha(p) != manifest["sha256"][p]]
    if bad:
        raise SystemExit(f"Frozen files differ from Config/v1/manifest.json: {bad}. Nothing was sent.")
    return {p: manifest["sha256"][p] for p in USED}


def questions():
    maps = json.loads(Path("Data/Element support maps (structured).json").read_text(encoding="utf-8"))["maps"]
    qs = [nr for nr, m in maps.items() if m["group"] == "main"]
    assert len(qs) == 19 and sum(maps[n]["answerability"] == "answerable" for n in qs) == 12
    return qs, maps


def day_questions(day, qs):
    assert set(DAY_A) <= set(qs)
    return [q for q in qs if (q in DAY_A) == (day == "A")]


def plan_for(day, qs):
    chosen = day_questions(day, qs)
    return [(nr, k) for nr in chosen for k in KS]


def build(plan, maps):
    frozen = {}
    for line in FROZEN_RUN.open(encoding="utf-8"):
        r = json.loads(line)
        if r["mode"] == "rag":
            frozen[r["question_nr"].lstrip("#")] = r["request_body"]["messages"][0]["content"]
    rows = {}
    for nr, k in plan:
        job = build_jobs([nr], ["rag"], k)[0]
        ids = [int(p["pid"][1:]) for p in job["retrieved"]]
        rows[(nr, k)] = {"question_nr": f"#{nr}", "question": job["question"], "paper_id": job["paper_id"],
                         "answerability": maps[nr]["answerability"], "k": k, "supplied": len(ids),
                         "retrieved": job["retrieved"], "retrieved_ids": ids, "prompt": job["prompt"],
                         "prompt_sha256": hashlib.sha256(job["prompt"].encode()).hexdigest(),
                         "prompt_tokens_estimate": round(0.2095 * len(job["prompt"]) + 103.7)}
        if k == 10 and job["prompt"] != frozen[nr]:
            raise SystemExit(f"#{nr}: the fresh k = 10 prompt differs from my frozen run. Nothing was sent.")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--day", choices=["A", "B"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--call", action="store_true")
    ap.add_argument("--resume")
    ap.add_argument("--env", default="~/french-tutor/.env")
    ap.add_argument("--out-dir", default="Outputs/increasing_k_runs")
    a = ap.parse_args()

    fp = fingerprints()
    qs, maps = questions()
    print("Frozen files match Config/v1/manifest.json. Settings:", json.dumps(SETTINGS))
    for d in ("A", "B"):
        chosen = day_questions(d, qs)
        n_ans = sum(maps[q]["answerability"] == "answerable" for q in chosen)
        print(f"Day {d}: {len(chosen) * 3} requests ({n_ans} answerable, {len(chosen) - n_ans} unanswerable questions) — "
              + ", ".join(f"#{n}" for n in chosen))
    if a.check or not a.day:
        print("Check passed (no retrieval, no model calls).")
        return
    plan = plan_for(a.day, qs)
    rows = build(plan, maps)
    print(f"Day {a.day}: {len(plan)} prompts built; k = 10 prompts identical to my frozen run.")
    total_est = sum(r["prompt_tokens_estimate"] for r in rows.values())
    print(f"Estimated input {total_est} tokens; with up to {MAX_COMPLETION_SEEN} completion tokens each, "
          f"at most {total_est + len(plan) * MAX_COMPLETION_SEEN}.")
    if a.dry_run or not a.call:
        for n, (nr, k) in enumerate(plan, 1):
            r = rows[(nr, k)]
            print(f"  {n:2d}. #{nr} k={k} ({r['answerability']}): {r['supplied']} passages, "
                  f"~{r['prompt_tokens_estimate']} prompt tokens")
        print(f"Pacing: at least {MIN_GAP_S} s between requests (about {len(plan) * MIN_GAP_S // 60 + 5} minutes); "
              "waits when Groq's per-minute token header is too low; stops if Groq reports fewer requests left "
              f"today than planned, or if this run's measured usage would pass {DAILY_TOKEN_STOP} tokens.")
        print("Dry run: nothing sent.")
        return

    if a.resume:
        out = Path(a.resume)
        done = {(json.loads(l)["question_nr"].lstrip("#"), json.loads(l)["k"])
                for l in (out / "responses.jsonl").open(encoding="utf-8") if json.loads(l)["ok"]}
        used = sum((json.loads(l).get("usage") or {}).get("total_tokens", 0) for l in (out / "responses.jsonl").open(encoding="utf-8"))
    else:
        out = Path(a.out_dir) / f"increasing_k_day{a.day}_{datetime.now():%Y%m%d-%H%M%S}"
        out.mkdir(parents=True)
        (out / "protocol.json").write_text(json.dumps({
            "experiment": "increasing k (10, 20, 30), fresh runs", "design": "PREDICTION.md", "day": a.day,
            "plan": [f"#{nr} k={k}" for nr, k in plan], "settings": SETTINGS, "fingerprints": fp,
            "min_gap_s": MIN_GAP_S, "frozen_k10_prompts_identical": True,
            "scoring": "manual scoring with my scoring rules v2 is primary; any regex check is diagnostic only"},
            ensure_ascii=False, indent=1))
        done, used = set(), 0
    todo = [p for p in plan if p not in done]
    key = answer_dev.read_api_key(a.env)
    print(f"Writing to {out}; {len(todo)} requests to send.")
    last_headers, last_time, failures = {}, 0.0, 0
    for n, (nr, k) in enumerate(todo):
        r = rows[(nr, k)]
        need = r["prompt_tokens_estimate"] + MAX_COMPLETION_SEEN
        if used + need > DAILY_TOKEN_STOP:
            print(f"Stopping: this run has used {used} tokens; the next request could pass {DAILY_TOKEN_STOP}. "
                  f"Resume another day with --resume \"{out}\".")
            break
        rem_req = last_headers.get("x-ratelimit-remaining-requests")
        if rem_req is not None and int(float(rem_req)) < len(todo) - n:
            print(f"Stopping: Groq reports {rem_req} requests left today, {len(todo) - n} still planned. "
                  f"Resume another day with --resume \"{out}\".")
            break
        wait = max(0.0, MIN_GAP_S - (time.time() - last_time)) if last_time else 0.0
        rem_tok = last_headers.get("x-ratelimit-remaining-tokens")
        if rem_tok is not None and float(rem_tok) < need:
            wait = max(wait, (reset_seconds(last_headers.get("x-ratelimit-reset-tokens")) or 60) + 1)
        if wait:
            time.sleep(wait)
        body = answer_dev.request_body(r["prompt"])
        attempts = answer_dev.call_groq(key, body)
        last_time = time.time()
        if attempts and attempts[-1].get("rate_limit_headers"):
            last_headers = {h.lower(): v for h, v in attempts[-1]["rate_limit_headers"].items()}
        resp = attempts[-1].get("response", {}) if attempts else {}
        ok = bool(attempts) and attempts[-1].get("http_status") == 200
        failures += not ok
        choice = (resp.get("choices") or [{}])[0]
        answer = (choice.get("message") or {}).get("content")
        u = resp.get("usage") or {}
        used += u.get("total_tokens", 0)
        rec = {"question_nr": r["question_nr"], "question": r["question"], "paper_id": r["paper_id"],
               "answerability": r["answerability"], "k": k, "supplied": r["supplied"],
               "retrieved": r["retrieved"], "prompt_sha256": r["prompt_sha256"], "request_body": body,
               "attempts": attempts, "retries": max(0, len(attempts) - 1), "ok": ok, "answer": answer,
               "finish_reason": choice.get("finish_reason"), "usage": u,
               "citations": rag_core.check_citations(answer or "", r["retrieved_ids"]),
               "saved_local": datetime.now().isoformat(timespec="seconds")}
        with open(out / "responses.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"  {n + 1:2d}/{len(todo)} #{nr} k={k}: HTTP {attempts[-1].get('http_status') if attempts else '-'}, "
              f"retries {rec['retries']}, finish {choice.get('finish_reason')}, "
              f"tokens {u.get('prompt_tokens')}+{u.get('completion_tokens')} (run total {used}), "
              f"Groq: {last_headers.get('x-ratelimit-remaining-requests')} requests left today")
    print(f"Request failures: {failures}. Saved: {out}")


if __name__ == "__main__":
    main()
