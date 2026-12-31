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

import sys

# service.py changes the working folder to the data folder when it loads, so a relative entry
# on sys.path (as `uvicorn main:app` uses) would stop finding the backend's own modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import jobs  # noqa: E402
import service  # noqa: E402
import upload as upload_extraction  # noqa: E402

app = FastAPI(title="PaperLens", docs_url=None, redoc_url=None)
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

NOTICE = ("When you ask a question, your question and the paper you chose are sent to the PaperLens server. "
          "The server finds 10 paragraphs of that paper and sends your question, the paper's title and those "
          "paragraphs to Groq, which runs the language model. For the no-passages comparison, only your question "
          "and the title are sent. Your question, the answer and any feedback are kept in this browser so the "
          "researcher can export them; the server does not keep them.")

UPLOAD_NOTICE = ("Uploads are meant for scientific papers; PaperLens does not check what you upload. Your PDF is "
                 "processed temporarily on the PaperLens server to extract its text, and is not stored there. The "
                 "extracted text and a copy of the PDF are kept in this browser, so you can see a passage in the "
                 "original PDF. When you ask a question, your question, the paper's title "
                 "and the 10 retrieved passages are sent to Groq to generate the answer. Answers about uploaded "
                 "papers have not been evaluated: check them against the passages and the paper.")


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


class UploadedPassage(BaseModel):
    pid: int
    text: str = Field(max_length=6000)
    page: int | None = None
    pages: list[int] | None = None


class UploadedPaper(BaseModel):
    title: str = Field(max_length=300)
    passages: list[UploadedPassage] = Field(max_length=3000)
    extraction_version: str | None = Field(default=None, max_length=20)


class AskIn(BaseModel):
    paper_id: str = Field(max_length=300)
    question: str = Field(max_length=600)
    mode: str
    upload: UploadedPaper | None = None


class FeedbackIn(BaseModel):
    run_id: str = Field(max_length=64)
    rating: str
    category: str | None = Field(default=None, max_length=200)
    comment: str | None = Field(default=None, max_length=2000)


@app.get("/api/health")
def health():
    v = service.VERIFICATION
    return {"status": "ok", "app": v["app"], "pipeline": v["pipeline"], "verified": v["verified"],
            "files": {k: c["match"] for k, c in v["files"].items()},
            # what testers use: code revision (set by Render at deploy time) and the upload extractor
            "commit": os.environ.get("RENDER_GIT_COMMIT", "local")[:12],
            "upload_extraction": upload_extraction.EXTRACTION_VERSION}


@app.get("/api/info")
def info():
    return {"notice": NOTICE, "upload_notice": UPLOAD_NOTICE,
            "upload_limits": {"max_mb": upload_extraction.MAX_BYTES // (1024 * 1024), "max_pages": upload_extraction.MAX_PAGES},
            "k": service.SETTINGS["k"], "model": service.SETTINGS["model"],
            "app": service.APP_VERSION, "pipeline": "v1", "verified": service.VERIFICATION["verified"]}


@app.get("/api/papers")
def papers(x_access_code: str | None = Header(default=None)):
    _check_code(x_access_code)
    return [{k: p[k] for k in ("paper_id", "title", "article_only", "n_paragraphs")} for p in service.paper_list()]


@app.post("/api/ask", status_code=202)
def ask(body: AskIn, x_access_code: str | None = Header(default=None)):
    """Queues the question; the browser then polls /api/ask/{job_id}."""
    _check_code(x_access_code)
    up = body.upload.model_dump() if body.upload is not None else None
    return jobs.submit(body.paper_id, body.question, body.mode, up)


@app.post("/api/upload")
async def upload_pdf(request: Request, first_page: int | None = None, x_access_code: str | None = Header(default=None)):
    """Extracts one PDF (sent as the raw request body) in memory with upload extraction
    version B and returns the title and numbered passages. The PDF is not written to disk and
    its text is not logged; only counts are logged. first_page (app v1.8): for a PDF longer than
    the page limit, the first of the pages to read (the user chooses them in the browser)."""
    _check_code(x_access_code)
    if first_page is not None and first_page < 1:
        raise service.AppError(422, "The first page to read must be 1 or higher.", {"kind": "other"})
    length = int(request.headers.get("content-length") or 0)
    if length > upload_extraction.MAX_BYTES:
        raise service.AppError(413, f"This PDF is larger than {upload_extraction.MAX_BYTES // (1024 * 1024)} MB.", {"kind": "too_large"})
    data = await request.body()
    try:
        title, paragraphs, report = upload_extraction.extract_paragraphs(data, first_page=first_page)
    except upload_extraction.ExtractionError as e:
        service._log({"event": "upload", "ok": False, "bytes": len(data), "kind": e.kind})
        raise service.AppError(422, str(e), {"kind": e.kind})
    except Exception:
        service._log({"event": "upload", "ok": False, "bytes": len(data), "kind": "unexpected"})
        raise service.AppError(422, "PaperLens could not read this PDF. Please try another file.", {"kind": "other"})
    finally:
        del data
    service._log({"event": "upload", "ok": True, "pages": report["pages"], "passages": report["paragraphs"],
                  "extraction_version": report["extraction_version"], "first_page": first_page})
    return {"title": title, "extraction_version": report["extraction_version"], "pages": report["pages"],
            "first_page": first_page or 1,
            "passages": [{"pid": pid, "page": p["page"], "pages": p["pages"], "text": p["text"]}
                         for pid, p in paragraphs.items()]}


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
