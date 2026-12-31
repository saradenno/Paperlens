"""Local UI test server for app v1.1: the real backend and the frozen v1 pipeline, with the Groq call
replaced by canned replies, so no model request is made and no API key is needed.
Every replaced call adds one line to /tmp/pl_calls.txt (tag, start, end), so a test can count model
requests and see whether they overlap. Questions containing RATELIMITTEST, DAILYTEST, BUSYTEST or
LONGWAITTEST get simulated 429 replies; SLOWTEST takes 4 seconds.
HIGHLIGHTTEST (app v1.8) answers with words of the first passage. Run:  python scripts/ui_test_server.py   (then  python scripts/check_passage_display.py)"""
import json, os, sys, time
os.environ.setdefault("PAPERLENS_ACCESS_CODE", "test123"); os.environ.setdefault("GROQ_API_KEY", "fake")
os.environ["PAPERLENS_LOG"] = "/tmp/pl_events.jsonl"
from pathlib import Path
BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND)); os.chdir(BACKEND)
import service, main, uvicorn
CALLS = []
SEEN = {}
def fake(key, body, max_attempts=3):
    allc = " ".join(m["content"] for m in body["messages"])
    tag = next((t for t in ("RATELIMITTEST", "DAILYTEST", "BUSYTEST", "LONGWAITTEST", "SLOWTEST") if t in allc), "")
    start = time.time()
    time.sleep(4 if tag == "SLOWTEST" else 0.6)
    n = SEEN[allc] = SEEN.get(allc, 0) + 1
    open("/tmp/pl_calls.txt", "a").write(f"call {tag} {start:.3f} {time.time():.3f}\n")
    def limited(retry_after, rem_req="50", rem_tok="0", reset_req="1m26s"):
        return [{"attempt": 1, "http_status": 429, "rate_limit_headers": {
            "retry-after": str(retry_after), "x-ratelimit-limit-requests": "100", "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-requests": rem_req, "x-ratelimit-remaining-tokens": rem_tok,
            "x-ratelimit-reset-requests": reset_req, "x-ratelimit-reset-tokens": "7.66s"},
            "response": {"error": {"message": "Rate limit reached (test)"}}}]
    if tag == "RATELIMITTEST" and n == 1:
        return limited(2)
    if tag == "DAILYTEST":
        return limited(30, rem_req="0", rem_tok="7000", reset_req="2h13m5s")
    if tag == "BUSYTEST":
        return limited(2, rem_req="40", rem_tok="5000")
    if tag == "LONGWAITTEST":
        return limited(90)
    if "FAILTEST" in allc:
        return [{"attempt": 1, "http_status": 500, "rate_limit_headers": {}, "response": {"error": "test failure"}}]
    if "Passages:" not in allc:
        txt = "No-passages test answer."
    elif "mother" in allc:
        txt = "Answer: The passages do not address this question.\nWhat's missing: The retrieved passages do not contain any information about this question."
    elif "PARTLYTEST" in allc:
        import re as _re
        pids = _re.findall(r"^\[P(\d+)\]", allc, _re.M)
        txt = f"Answer: Part of this is answered [P{pids[2]}].\nWhat's missing: The retrieved passages do not give the exact numbers."
    elif "HIGHLIGHTTEST" in allc:
        # app v1.8 check: a claim that repeats words of the first passage, for the sentence highlight
        import re as _re
        m = _re.search(r"^\[P(\d+)\] (.+)$", allc, _re.M)
        words = " ".join(m.group(2).split()[:12]).rstrip(".,;:")
        txt = f"Answer: {words} [P{m.group(1)}].\nWhat's missing: Nothing - the passages answer the question."
    elif "CONTRATEST" in allc:
        txt = "Answer: A test answer citing [P2].\nWhat's missing: Nothing, but the exact value is not given."
    elif "OMITTEST" in allc:
        txt = "Answer: A test answer citing [P2] with no missing line."
    else:
        txt = "Answer: Test answer citing [P2].\nWhat's missing: Nothing - the passages answer the question."
    return [{"attempt": 1, "http_status": 200, "rate_limit_headers": {"x-ratelimit-remaining-requests": "60", "x-ratelimit-remaining-tokens": "6000"},
             "response": {"model": "fake", "choices": [{"finish_reason": "stop", "message": {"content": txt}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}}]
service.call_groq = fake
uvicorn.run(main.app, host="127.0.0.1", port=8000, log_level="warning")
