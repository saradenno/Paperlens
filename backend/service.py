"""PaperLens app service: answers questions about selected PeerQA papers with my frozen v1
Python pipeline. No web framework here, so the equivalence check can import it on its own.

The pipeline files in pipeline/ are copies of Config/v1/files/Code/rag_core.py and
answer_dev.py, unchanged. At start-up their SHA-256 fingerprints are compared with the v1
manifest values below; if they differ, PeerQA questions are refused, so the app never
claims to use my evaluated setup when it does not.

What this adds around the pipeline (app v1.x, not part of v1):
  - reading the "What's missing" line for display (explicit "nothing", stated, omitted);
  - per-passage citation flags for display;
  - one retry after a short Groq rate-limit wait;
  - a run record for each answer, returned to the browser, which keeps and exports it.
The raw answer is always kept unchanged.
"""

import hashlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPELINE_DIR = HERE / "pipeline"
DATA_DIR = Path(os.environ.get("PAPERLENS_DATA_DIR", HERE / "data")).resolve()
APP_VERSION = "app v1.1"  # v1.1: interface revision only (passage display); pipeline v1 unchanged

# Fingerprints from Config/v1/manifest.json (frozen on 19 December 2026, run 20261219-104355).
V1_SHA256 = {
    "rag_core.py": "03efab9a27869941a6ee221a7f91853d21165b88b0d43833e7e3be8376fa871b",
    "answer_dev.py": "6be8eac2cf921c4a62480b11fe65bbc607362e55917ea79f7617c3d071fa40ac",
    "Article-only filter.csv": "c447e1ad0fc4a6324fcf0d30790bf3dad3a1bf6c16acd25813dcb8cb14d2fbab",
}

sys.path.insert(0, str(PIPELINE_DIR))
# rag_core reads "peerqa-data-v1.0/papers.jsonl" and "Data/Article-only filter.csv" relative
# to the working directory; the data folder is laid out the same way, so no code is changed.
os.chdir(DATA_DIR)
import rag_core  # noqa: E402
from answer_dev import SETTINGS, call_groq, request_body  # noqa: E402


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_pipeline():
    """Compare the pipeline files and the filter with the v1 fingerprints."""
    files = {"rag_core.py": PIPELINE_DIR / "rag_core.py", "answer_dev.py": PIPELINE_DIR / "answer_dev.py",
             "Article-only filter.csv": DATA_DIR / rag_core.FILTER_FILE}
    checks = {}
    for name, path in files.items():
        actual = _sha256(path) if path.exists() else None
        checks[name] = {"expected": V1_SHA256[name], "actual": actual, "match": actual == V1_SHA256[name]}
    ok = all(c["match"] for c in checks.values()) and rag_core.PROMPT_VERSION == "v1" \
        and SETTINGS["prompt_version"] == "v1"
    data_manifest = DATA_DIR / "data_manifest.json"
    return {"pipeline": "v1", "app": APP_VERSION, "verified": ok, "files": checks,
            "data": json.loads(data_manifest.read_text(encoding="utf-8")) if data_manifest.exists() else None}


VERIFICATION = verify_pipeline()


@lru_cache(maxsize=1)
def paper_list():
    """The selected papers, from the data manifest written by scripts/build_paper_subset.py."""
    return json.loads((DATA_DIR / "papers.json").read_text(encoding="utf-8"))


def _paper_ids():
    return {p["paper_id"] for p in paper_list()}


@lru_cache(maxsize=32)
def _paper(paper_id):
    title, paras = rag_core.load_paper(paper_id)  # applies the approved article-only filter
    return title, paras, rag_core.BM25Retriever(paras)


class AppError(Exception):
    def __init__(self, status, message, detail=None):
        super().__init__(message)
        self.status, self.message, self.detail = status, message, detail or {}


def build_job(paper_id, question, mode):
    """Retrieval and the exact request body, as answer_dev.build_jobs makes them."""
    if not VERIFICATION["verified"]:
        raise AppError(503, "The app's pipeline files do not match my evaluated v1 configuration.")
    if paper_id not in _paper_ids():
        raise AppError(404, "Unknown paper.")
    question = (question or "").strip()
    if not 3 <= len(question) <= 600:
        raise AppError(422, "Please ask a question of 3 to 600 characters.")
    if mode not in ("rag", "baseline"):
        raise AppError(422, "Mode must be 'rag' or 'baseline'.")
    title, paras, retriever = _paper(paper_id)
    if mode == "rag":
        passages = retriever.retrieve(question, SETTINGS["k"])
        prompt = rag_core.build_rag_prompt(title, question, passages)
    else:
        passages = []
        prompt = rag_core.build_baseline_prompt(title, question)
    retrieved = [{"pid": f"P{p['pid']}", "rank": i + 1, "score": p["score"],
                  "heading": paras[p["pid"]].get("heading"), "text": p["text"]} for i, p in enumerate(passages)]
    return {"paper_id": paper_id, "title": title, "question": question, "mode": mode,
            "retrieved": retrieved, "request_body": request_body(prompt)}


_MISSING = re.compile(r"^\s*(?:\*\*)?\s*what[’']s missing\s*:?\s*(?:\*\*)?\s*:?\s*(.*)$", re.IGNORECASE | re.MULTILINE)
_ANSWER = re.compile(r"^\s*(?:\*\*)?\s*answer\s*:?\s*(?:\*\*)?\s*:?\s*", re.IGNORECASE)


def read_rag_answer(raw):
    """Split a RAG answer for display. 'missing_status': 'nothing' (explicitly nothing
    missing), 'stated' (names missing information) or 'omitted' (no line at all)."""
    raw = raw or ""
    m = _MISSING.search(raw)
    if not m:
        return {"answer_text": _ANSWER.sub("", raw.strip(), count=1).strip(), "missing_status": "omitted",
                "missing_text": None}
    answer_part = raw[:m.start()].strip()
    missing = (m.group(1) + raw[m.end():]).strip()
    status = "nothing" if re.match(r"^[\"'‘“]?\s*nothing\b", missing, re.IGNORECASE) else "stated"
    return {"answer_text": _ANSWER.sub("", answer_part, count=1).strip(), "missing_status": status,
            "missing_text": missing}


def _groq_key():
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise AppError(500, "The server has no Groq key configured.")
    return key


def ask(paper_id, question, mode, max_wait_s=20):
    job = build_job(paper_id, question, mode)
    body = job["request_body"]
    attempts = call_groq(_groq_key(), body, max_attempts=1)
    last = attempts[-1]
    if last.get("http_status") == 429:
        headers = last.get("rate_limit_headers") or {}
        wait = float(next((v for k, v in headers.items() if k.lower() == "retry-after"), 60))
        if wait > max_wait_s:
            raise AppError(429, "Groq's free rate limit is reached for the moment. Please try again in a minute.",
                           {"retry_after_s": wait})
        time.sleep(wait + 1)
        attempts += call_groq(_groq_key(), body, max_attempts=1)
        last = attempts[-1]
    resp = last.get("response") or {}
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    raw = msg.get("content")
    if last.get("http_status") != 200 or raw is None:
        raise AppError(502, "The model did not return an answer. Please try again.",
                       {"http_status": last.get("http_status"), "error": last.get("error") or resp.get("error")})
    supplied = [int(p["pid"][1:]) for p in job["retrieved"]]
    cites = rag_core.check_citations(raw, supplied) if mode == "rag" else {"cited": [], "supplied": [], "not_supplied": []}
    for p in job["retrieved"]:
        p["cited"] = int(p["pid"][1:]) in cites["cited"]
    reading = read_rag_answer(raw) if mode == "rag" else {"answer_text": raw.strip(), "missing_status": None,
                                                          "missing_text": None}
    now = datetime.now(timezone.utc)
    record = {
        "run_id": f"PL-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}",
        "saved_utc": now.isoformat(timespec="seconds"), "app": APP_VERSION, "pipeline": "v1",
        "pipeline_verified": VERIFICATION["verified"], "settings": SETTINGS,
        **{k: job[k] for k in ("paper_id", "title", "question", "mode", "retrieved", "request_body")},
        "http_status": last.get("http_status"), "finish_reason": choice.get("finish_reason"),
        "usage": resp.get("usage"), "model_returned": resp.get("model"),
        "attempts": [{k: v for k, v in a.items() if k not in ("response", "response_text")} for a in attempts],
        "answer_raw": raw, "citations": cites, **reading,
    }
    _log({"event": "answer", "run_id": record["run_id"], "paper_id": paper_id, "mode": mode,
          "retrieved_ids": [p["pid"] for p in job["retrieved"]],
          "finish_reason": record["finish_reason"], "usage": record["usage"]})
    return record


def feedback(run_id, rating, category=None, comment=None):
    if rating not in ("helpful", "problem"):
        raise AppError(422, "Rating must be 'helpful' or 'problem'.")
    if category not in (None, "", "wrong", "not_supported", "missed_information", "paragraph_not_found"):
        raise AppError(422, "Unknown feedback category.")
    entry = {"run_id": run_id, "rating": rating, "category": category or None,
             "comment": (comment or "").strip()[:2000] or None,
             "saved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _log({"event": "feedback", **entry})
    return entry


def _log(event):
    """Best effort only: Render's filesystem is temporary, so the browser export is the
    record I keep. This line also goes to the service log."""
    line = json.dumps(event, ensure_ascii=False)
    print(line, flush=True)
    try:
        with open(Path(os.environ.get("PAPERLENS_LOG", "/tmp/paperlens_events.jsonl")), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
