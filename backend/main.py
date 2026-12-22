"""PaperLens web server: a small FastAPI layer around service.py that also serves the
built React interface (frontend/dist). One free Render web service runs both.

Run locally from the backend folder:
  PAPERLENS_DEV=1 GROQ_API_KEY=... uvicorn main:app --port 8000
On Render: set GROQ_API_KEY and PAPERLENS_ACCESS_CODE as environment variables.
"""

import hmac
import os
from pathlib import Path

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import jobs
import service

app = FastAPI(title="PaperLens", docs_url=None, redoc_url=None)
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

NOTICE = ("When you ask a question, your question and the paper you chose are sent to the PaperLens server. "
          "The server finds 10 paragraphs of that paper and sends your question, the paper's title and those "
          "paragraphs to Groq, which runs the language model. For the no-passages comparison, only your question "
          "and the title are sent. Your question, the answer and any feedback are kept in this browser so the "
          "researcher can export them; the server does not keep them.")


def _check_code(code):
    expected = os.environ.get("PAPERLENS_ACCESS_CODE", "")
    if not expected:
        if os.environ.get("PAPERLENS_DEV") == "1":
            return
        raise service.AppError(503, "The app has no access code configured.")
    if not hmac.compare_digest((code or "").encode(), expected.encode()):
        raise service.AppError(401, "The access code is not correct.")


@app.exception_handler(service.AppError)
async def _app_error(_request: Request, exc: service.AppError):
    return JSONResponse(status_code=exc.status, content={"error": exc.message, **exc.detail})


class AskIn(BaseModel):
    paper_id: str
    question: str = Field(max_length=600)
    mode: str


class FeedbackIn(BaseModel):
    run_id: str = Field(max_length=64)
    rating: str
    category: str | None = None
    comment: str | None = Field(default=None, max_length=2000)


@app.get("/api/health")
def health():
    v = service.VERIFICATION
    return {"status": "ok", "app": v["app"], "pipeline": v["pipeline"], "verified": v["verified"],
            "files": {k: c["match"] for k, c in v["files"].items()}}


@app.get("/api/info")
def info():
    return {"notice": NOTICE, "k": service.SETTINGS["k"], "model": service.SETTINGS["model"],
            "app": service.APP_VERSION, "pipeline": "v1", "verified": service.VERIFICATION["verified"]}


@app.get("/api/papers")
def papers(x_access_code: str | None = Header(default=None)):
    _check_code(x_access_code)
    return [{k: p[k] for k in ("paper_id", "title", "article_only", "n_paragraphs")} for p in service.paper_list()]


@app.post("/api/ask", status_code=202)
def ask(body: AskIn, x_access_code: str | None = Header(default=None)):
    """Queues the question; the browser then polls /api/ask/{job_id}."""
    _check_code(x_access_code)
    return jobs.submit(body.paper_id, body.question, body.mode)


@app.get("/api/ask/{job_id}")
def ask_status(job_id: str, x_access_code: str | None = Header(default=None)):
    _check_code(x_access_code)
    return jobs.status(job_id)


@app.post("/api/feedback")
def feedback(body: FeedbackIn, x_access_code: str | None = Header(default=None)):
    _check_code(x_access_code)
    return service.feedback(body.run_id, body.rating, body.category, body.comment)


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        file = (DIST / path).resolve()
        inside = file.is_relative_to(DIST.resolve())
        return FileResponse(file if path and inside and file.is_file() else DIST / "index.html")
