"""Local UI test server for app v1.1: the real backend and the frozen v1 pipeline, with the Groq call
replaced by canned replies, so no model request is made and no API key is needed.
Every replaced call adds one line to /tmp/pl_calls.txt, so a test can count model requests.
Run:  python scripts/ui_test_server.py   (then  python scripts/check_passage_display.py)"""
import json, os, sys, time
os.environ.setdefault("PAPERLENS_ACCESS_CODE", "test123"); os.environ.setdefault("GROQ_API_KEY", "fake")
os.environ["PAPERLENS_LOG"] = "/tmp/pl_events.jsonl"
from pathlib import Path
BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND)); os.chdir(BACKEND)
import service, main, uvicorn
CALLS = []
def fake(key, body, max_attempts=3):
    time.sleep(0.6)
    content = body["messages"][-1]["content"] if body["messages"] else ""
    allc = " ".join(m["content"] for m in body["messages"])
    CALLS.append(time.time())
    open("/tmp/pl_calls.txt", "a").write("call\n")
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
    elif "OMITTEST" in allc:
        txt = "Answer: A test answer citing [P2] with no missing line."
    else:
        txt = "Answer: Test answer citing [P2].\nWhat's missing: Nothing."
    return [{"attempt": 1, "http_status": 200, "rate_limit_headers": {}, "response": {"model": "fake", "choices": [{"finish_reason": "stop", "message": {"content": txt}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}}]
service.call_groq = fake
uvicorn.run(main.app, host="127.0.0.1", port=8000, log_level="warning")
