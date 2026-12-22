"""Upload experiment 1, validation step: real model calls on the selected upload version only.

For each of my eight upload-development questions (U1-U6, #30, #0) this script extracts the PDF
with the selected upload version, retrieves 10 passages with the unchanged v1 BM25Retriever,
builds the unchanged v1 RAG prompt and sends it once to openai/gpt-oss-20b on Groq with the
frozen v1 generation settings (answer_dev.SETTINGS). RAG mode only. This is a validation check
of the selected version, not a comparison with the other versions.

Saved per question (in checks/upload_validation_<time>/): the question, the retrieved passage IDs,
pages and texts, the exact request body (without the API key), the full response, token usage,
finish reason and rate-limit headers. The API key is read from GROQ_API_KEY or ~/french-tutor/.env
and is never printed or saved. One request at a time, with a pause between requests.

Usage (from the repository root, on my Mac):
  python scripts/validate_upload.py "<folder with the four PDFs>" --dry-run   (no API calls)
  python scripts/validate_upload.py "<folder with the four PDFs>"
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
START_DIR = Path.cwd()  # relative paths given on the command line are read from here
sys.path.insert(0, str(APP / "backend"))
sys.path.insert(0, str(APP / "backend" / "pipeline"))
sys.path.insert(0, str(APP / "scripts"))
os.chdir(APP / "backend" / "data")
import answer_dev  # noqa: E402  (unchanged v1 code: settings, request body, Groq call)
import rag_core    # noqa: E402  (unchanged v1 code: retrieval and prompt)
import upload      # noqa: E402
from compare_upload_chunking import PAPERS, QUESTIONS  # noqa: E402

SELECTED = "B"   # set from the decision rule in upload experiment 1
PAUSE_S = 20     # Groq's free plan allows 8,000 tokens per minute for this model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_folder")
    ap.add_argument("--env", default="~/french-tutor/.env")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    assert upload.EXTRACTION_VERSION == SELECTED, "backend/upload.py is not the selected version"
    folder = (START_DIR / Path(args.pdf_folder).expanduser()).resolve()
    out_dir = APP / "checks" / f"upload_validation_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    jobs = []
    cache = {}
    for q in QUESTIONS:
        key = q["paper"]
        if key not in cache:
            cache[key] = upload.extract_paragraphs((folder / PAPERS[key]["file"]).read_bytes())
        title, paras, _ = cache[key]
        retrieved = rag_core.BM25Retriever(paras).retrieve(q["question"], 10)
        prompt = rag_core.build_rag_prompt(title, q["question"], retrieved)
        jobs.append({"id": q["id"], "question": q["question"], "answerable": q["answerable"], "title": title,
                     "retrieved": [{"rank": i + 1, "pid": r["pid"], "pages": paras[r["pid"]].get("pages"),
                                    "score": round(r["score"], 3), "text": r["text"]} for i, r in enumerate(retrieved)],
                     "body": answer_dev.request_body(prompt), "prompt_chars": len(prompt)})
    print(f"Upload version {SELECTED}; {len(jobs)} requests; settings {answer_dev.SETTINGS}")
    for j in jobs:
        print(f"  {j['id']}: {j['prompt_chars']} prompt characters; passages {[r['pid'] for r in j['retrieved']]}")
    if args.dry_run:
        return
    api_key = answer_dev.read_api_key(args.env)
    out_dir.mkdir(parents=True)
    (out_dir / "settings.json").write_text(json.dumps(
        {"experiment": "Upload experiment 1 (validation)", "upload_version": SELECTED,
         "settings": answer_dev.SETTINGS, "prompt_version": rag_core.PROMPT_VERSION}, indent=1))
    with open(out_dir / "responses.jsonl", "w", encoding="utf-8") as f:
        for n, j in enumerate(jobs):
            if n:
                time.sleep(PAUSE_S)
            attempts = answer_dev.call_groq(api_key, j["body"])
            last = attempts[-1].get("response", {}) if attempts else {}
            choice = (last.get("choices") or [{}])[0]
            j.update({"attempts": attempts, "answer": (choice.get("message") or {}).get("content"),
                      "finish_reason": choice.get("finish_reason"), "usage": last.get("usage")})
            supplied = [r["pid"] for r in j["retrieved"]]
            j["citations"] = rag_core.check_citations(j["answer"] or "", supplied)
            f.write(json.dumps(j, ensure_ascii=False) + "\n")
            print(f"  {j['id']}: HTTP {attempts[-1].get('http_status')}, finish {j['finish_reason']}")
    print("Saved:", out_dir.relative_to(APP))


if __name__ == "__main__":
    main()
