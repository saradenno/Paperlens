"""PaperLens app service: answers questions about selected PeerQA papers with my frozen v1
Python pipeline. No web framework here, so the equivalence check can import it on its own.

The pipeline files in pipeline/ are copies of Config/v1/files/Code/rag_core.py and
answer_dev.py, unchanged. At start-up their SHA-256 fingerprints are compared with the v1
manifest values below; if they differ, PeerQA questions are refused, so the app never
claims to use my evaluated setup when it does not.

What this adds around the pipeline (app v1.x, not part of v1):
  - reading the "What's missing" line for display (explicit "nothing", stated, omitted);
  - per-passage citation flags for display;
  - Groq rate-limit handling: follow retry-after up to 2 retries and 60 s of waiting in total,
    a separate message when the daily request allowance is used up, and a log line naming the limit;
    the shared queue that sends one request at a time is in jobs.py;
  - a run record for each answer, returned to the browser, which keeps and exports it.
The raw answer is always kept unchanged.
"""

import hashlib
import json
import os
import re
from collections import OrderedDict
import sys
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPELINE_DIR = HERE / "pipeline"
DATA_DIR = Path(os.environ.get("PAPERLENS_DATA_DIR", HERE / "data")).resolve()
APP_VERSION = "app v1.8"  # v1.1: passage display; v1.2: shared queue and rate-limit handling; v1.3: subject spaces (interface only); v1.4: one-PDF upload (extraction B); v1.5: larger, more readable text (interface only); v1.6: original-PDF reader for uploaded papers (interface only); v1.7: PDF view only when the answer clearly says nothing is missing (interface only); v1.8: usability changes from the user tests and notes per paper (interface, upload page window and feedback categories; retrieval, prompt and extraction B rules unchanged). Pipeline v1 unchanged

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


UPLOAD_LIMITS = {"title": 300, "passages": 3000, "passage_chars": 6000}


def uploaded_paper(upload):
    """An uploaded paper as the browser sends it with each question: the title and the passages
    that upload.py (extraction version B) returned. Nothing is stored on the server. The passages
    are turned into the same paragraph structure that the unchanged v1 BM25Retriever uses."""
    title = str(upload.get("title") or "").strip()[:UPLOAD_LIMITS["title"]]
    passages = upload.get("passages") or []
    if not title or not passages or len(passages) > UPLOAD_LIMITS["passages"]:
        raise AppError(422, "The uploaded paper is missing or too large. Please upload it again.")
    paras = OrderedDict()
    for p in passages:
        try:
            pid, text = int(p["pid"]), str(p["text"])
        except (KeyError, TypeError, ValueError):
            raise AppError(422, "The uploaded paper could not be read. Please upload it again.")
        if pid in paras or not 0 < pid <= UPLOAD_LIMITS["passages"] or len(text) > UPLOAD_LIMITS["passage_chars"]:
            raise AppError(422, "The uploaded paper could not be read. Please upload it again.")
        pages = p.get("pages") or ([p["page"]] if p.get("page") else [])
        paras[pid] = {"type": "paragraph", "heading": None, "text": text,
                      "pages": [int(x) for x in pages][:20]}
    return title, paras


def build_job(paper_id, question, mode, upload=None):
    """Retrieval and the exact request body, as answer_dev.build_jobs makes them. For an
    uploaded paper (upload given) the same BM25Retriever, k, prompt and settings are used."""
    if not VERIFICATION["verified"]:
        raise AppError(503, "The app's pipeline files do not match my evaluated v1 configuration.")
    if upload is None and paper_id not in _paper_ids():
        raise AppError(404, "Unknown paper.")
    question = (question or "").strip()
    if not 3 <= len(question) <= 600:
        raise AppError(422, "Please ask a question of 3 to 600 characters.")
    if mode not in ("rag", "baseline"):
        raise AppError(422, "Mode must be 'rag' or 'baseline'.")
    if upload is None:
        title, paras, retriever = _paper(paper_id)
    else:
        title, paras = uploaded_paper(upload)
        retriever = rag_core.BM25Retriever(paras)
    if mode == "rag":
        passages = retriever.retrieve(question, SETTINGS["k"])
        prompt = rag_core.build_rag_prompt(title, question, passages)
    else:
        passages = []
        prompt = rag_core.build_baseline_prompt(title, question)
    retrieved = [{"pid": f"P{p['pid']}", "rank": i + 1, "score": p["score"],
                  "heading": paras[p["pid"]].get("heading"), "text": p["text"],
                  **({"pages": paras[p["pid"]]["pages"]} if upload is not None else {})}
                 for i, p in enumerate(passages)]
    return {"paper_id": paper_id, "title": title, "question": question, "mode": mode,
            "source": "upload" if upload is not None else "peerqa",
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


MAX_RETRIES = 2          # retries after a 429, per question
MAX_TOTAL_WAIT_S = 60    # waiting in total, per question


def _header(headers, name):
    return next((v for k, v in (headers or {}).items() if k.lower() == name), None)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_duration(text):
    """Groq reset headers look like '7.66s', '2m59.56s' or '1h2m3s'. Returns seconds or None."""
    if not text:
        return None
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", str(text))
    if not parts:
        return _num(text)
    factor = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * factor[u] for n, u in parts)


def classify_rate_limit(headers):
    """Which limit a 429 points to, from Groq's headers. Groq reports requests per day and
    tokens per minute in its headers; requests per minute and tokens per day have no header,
    so a 429 with both remaining counts above zero is reported as 'other'."""
    remaining_requests = _num(_header(headers, "x-ratelimit-remaining-requests"))
    remaining_tokens = _num(_header(headers, "x-ratelimit-remaining-tokens"))
    if remaining_requests is not None and remaining_requests <= 0:
        limit = "requests_per_day"
    elif remaining_tokens is not None and remaining_tokens <= 0:
        limit = "tokens_per_minute"
    else:
        limit = "other"
    return {"limit": limit, "retry_after_s": _num(_header(headers, "retry-after")),
            "remaining_requests_per_day": remaining_requests, "remaining_tokens_per_minute": remaining_tokens,
            "reset_requests": _header(headers, "x-ratelimit-reset-requests"),
            "reset_tokens": _header(headers, "x-ratelimit-reset-tokens")}


def _readable_wait(seconds):
    if seconds is None:
        return "a while"
    seconds = int(round(seconds))
    if seconds < 90:
        return f"about {max(seconds, 1)} seconds"
    if seconds < 5400:
        return f"about {round(seconds / 60)} minutes"
    return f"about {round(seconds / 3600)} hours"


def ask(paper_id, question, mode, on_status=None, run_ref=None, upload=None):
    """Answer one question with the frozen request. on_status(state, info) reports waiting.
    upload: an uploaded paper sent by the browser (see uploaded_paper); its answers are
    labelled as not evaluated."""
    job = build_job(paper_id, question, mode, upload)
    body = job["request_body"]
    attempts, rate_events, waited = [], [], 0.0
    while True:
        attempts += call_groq(_groq_key(), body, max_attempts=1)
        last = attempts[-1]
        if last.get("http_status") != 429:
            break
        rl = classify_rate_limit(last.get("rate_limit_headers"))
        retries_done = sum(1 for a in attempts if a.get("http_status") == 429) - 1
        wait = rl["retry_after_s"] if rl["retry_after_s"] is not None else 60.0
        event = {"event": "rate_limit", "ref": run_ref, "paper_id": paper_id, "mode": mode, **rl}
        if rl["limit"] == "requests_per_day":
            reset = parse_duration(rl["reset_requests"])
            _log({**event, "action": "gave_up_daily"})
            raise AppError(429, "Today's free Groq allowance for PaperLens is used up, so a short wait will not help. "
                                f"It resets in {_readable_wait(reset)}. Please try again then.",
                           {"limit": rl["limit"], "reset_s": reset})
        if retries_done >= MAX_RETRIES or waited + wait > MAX_TOTAL_WAIT_S:
            _log({**event, "action": "gave_up", "retries_done": retries_done, "waited_s": waited})
            raise AppError(429, "Groq's free limit is reached for the moment. "
                                f"Please try again in {_readable_wait(wait)}.",
                           {"limit": rl["limit"], "retry_after_s": wait})
        _log({**event, "action": "retry", "retry_number": retries_done + 1, "wait_s": wait})
        rate_events.append({**{k: v for k, v in rl.items()}, "retry_number": retries_done + 1})
        if on_status:
            on_status("waiting_rate_limit", {"wait_s": wait, "retry_number": retries_done + 1,
                                             "max_retries": MAX_RETRIES, "limit": rl["limit"]})
        time.sleep(wait + 1)
        waited += wait + 1
        if on_status:
            on_status("running", {})
    resp = last.get("response") or {}
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    raw = msg.get("content")
    if last.get("http_status") != 200 or raw is None:
        _log({"event": "error", "ref": run_ref, "paper_id": paper_id, "mode": mode,
              "http_status": last.get("http_status")})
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
        "source": job["source"],
        "evaluated": job["source"] == "peerqa",
        **({"upload": {"extraction_version": str(upload.get("extraction_version") or ""),
                       "n_passages": len(upload.get("passages") or [])}} if upload is not None else {}),
        "http_status": last.get("http_status"), "finish_reason": choice.get("finish_reason"),
        "usage": resp.get("usage"), "model_returned": resp.get("model"),
        "attempts": [{k: v for k, v in a.items() if k not in ("response", "response_text")} for a in attempts],
        "rate_limit_events": rate_events,
        "answer_raw": raw, "citations": cites, **reading,
    }
    _log({"event": "answer", "run_id": record["run_id"], "paper_id": paper_id, "source": job["source"], "mode": mode,
          "retrieved_ids": [p["pid"] for p in job["retrieved"]], "retries": len(rate_events),
          "finish_reason": record["finish_reason"], "usage": record["usage"]})
    return record


FEEDBACK_CATEGORIES = ("wrong", "not_supported", "missed_information", "paragraph_not_found",
                       "missing_condition", "wrong_source", "overstated", "no_citation")


def feedback(run_id, rating, category=None, comment=None):
    if rating not in ("helpful", "problem"):
        raise AppError(422, "Rating must be 'helpful' or 'problem'.")
    # app v1.8: more than one category can be chosen (sent comma-separated), and four were added
    # after the user tests: missing condition or context, wrong source, overstated, no citation
    parts = [c.strip() for c in (category or "").split(",") if c.strip()]
    if any(c not in FEEDBACK_CATEGORIES for c in parts) or len(parts) != len(set(parts)):
        raise AppError(422, "Unknown feedback category.")
    category = ",".join(parts)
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
