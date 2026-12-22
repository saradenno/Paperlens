"""Shared request queue for PaperLens (app v1.2).

Groq's limits apply to my whole account, not per tester, so the server sends one model
request at a time, in arrival order, for everyone. Each question becomes a job that the
browser polls: queued (with its place in line), running, waiting_rate_limit (Groq asked
to wait), done or error. Jobs live in memory only and are removed 15 minutes after they
finish; the browser keeps the run record. An uploaded paper's passages are dropped from the
job as soon as it is answered. Render's free service runs one instance, so one
in-process queue covers all testers.
"""

import threading
import time
import uuid
from collections import deque

import service

MAX_QUEUED = 20
KEEP_FINISHED_S = 15 * 60

_lock = threading.Condition()
_pending = deque()
_jobs = {}
_worker = None


def _public(job):
    view = {"job_id": job["id"], "state": job["state"], "mode": job["mode"]}
    if job["state"] == "queued":
        view["position"] = 1 + list(_pending).index(job["id"]) + (1 if _running() else 0)
    if job["state"] == "waiting_rate_limit":
        view.update({k: job["info"].get(k) for k in ("wait_s", "retry_number", "max_retries", "limit")})
        view["wait_until"] = job["info"].get("wait_until")
    if job["state"] == "done":
        view["result"] = job["result"]
    if job["state"] == "error":
        view["error"] = job["error"]
    return view


def _running():
    return any(j["state"] in ("running", "waiting_rate_limit") for j in _jobs.values())


def _cleanup():
    now = time.time()
    for jid in [j for j, job in _jobs.items() if job.get("finished") and now - job["finished"] > KEEP_FINISHED_S]:
        del _jobs[jid]


def _set_state(job, state, info):
    with _lock:
        job["state"] = state
        job["info"] = {**info, "wait_until": time.time() + info["wait_s"]} if "wait_s" in info else info


def _work():
    while True:
        with _lock:
            while not _pending:
                _lock.wait()
            job = _jobs[_pending.popleft()]
            job["state"] = "running"
        try:
            result = service.ask(job["paper_id"], job["question"], job["mode"],
                                 on_status=lambda state, info: _set_state(job, state, info), run_ref=job["id"],
                                 upload=job.get("upload"))
            with _lock:
                job.update(state="done", result=result, finished=time.time(), upload=None)
        except service.AppError as e:
            with _lock:
                job.update(state="error", error={"status": e.status, "message": e.message, **e.detail},
                           finished=time.time(), upload=None)
        except Exception:  # never let one question stop the queue
            service._log({"event": "error", "ref": job["id"], "kind": "unexpected"})
            with _lock:
                job.update(state="error", error={"status": 500, "message": "Something went wrong on the server. Please try again."},
                           finished=time.time(), upload=None)


def submit(paper_id, question, mode, upload=None):
    global _worker
    service.build_job(paper_id, question, mode, upload)  # validate before queueing (paper, mode, verification)
    with _lock:
        _cleanup()
        if len(_pending) >= MAX_QUEUED:
            raise service.AppError(503, "PaperLens is very busy right now. Please try again in a few minutes.")
        job = {"id": uuid.uuid4().hex, "state": "queued", "paper_id": paper_id, "question": question,
               "mode": mode, "upload": upload, "info": {}, "created": time.time()}
        _jobs[job["id"]] = job
        _pending.append(job["id"])
        if _worker is None:
            _worker = threading.Thread(target=_work, daemon=True, name="groq-queue")
            _worker.start()
        _lock.notify()
        return _public(job)


def status(job_id):
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            raise service.AppError(404, "This question is no longer on the server. Please ask it again.")
        return _public(job)
