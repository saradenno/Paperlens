# PaperLens

A paper Q&A assistant built for my Skills project in the Understanding AI minor (Inholland, 2026–2027). It answers questions about selected PeerQA papers only from paragraphs it retrieves itself, shows those paragraphs with their real IDs, says what the retrieved passages do not contain, and can show a no-passages answer from the same model for comparison.

Status: research prototype. Backend and interface built and tested locally; deployment in progress.

## How it works

- **Backend (Python, FastAPI):** runs my evaluated pipeline unchanged (`backend/pipeline/`, copied from my frozen v1 configuration and checked by SHA-256 fingerprint at start-up): article-only filtering for two F1000 papers, BM25 retrieval with k = 10, my v1 prompts and generation settings, and openai/gpt-oss-20b on Groq.
- **Interface (React + Vite, `frontend/`):** my own design, made with Lovable and moved into a plain React app without Lovable's framework layer. It shows the answer, the retrieved paragraphs with their real IDs, citation chips (both `[P74]` and `【P74】`, with flags for IDs that were not retrieved), what the retrieved passages do not contain, a no-passages comparison and feedback linked to each run. Earlier questions are shown as history but never sent to the model.
- **Subject spaces:** a reader can create a space for a subject, add papers to it and keep the questions for that subject together. Each question is still about one selected paper, so answering works as before. Spaces are kept in the browser with the session records and included in the export.
- **Shared queue and free-tier limits:** Groq's limits apply to the whole account, so the server sends one model request at a time for all testers, in arrival order, and the interface shows each question's place in line. On a rate limit (HTTP 429) it follows Groq's `retry-after` for at most 2 retries and 60 seconds of waiting, shows that it is waiting, and gives a separate message when the daily request allowance is used up. Each rate-limit event is logged with the limit it points to.
- **Records:** each answer and its feedback are kept in the browser and exported by the researcher; the server's filesystem is temporary.

Citations show which paragraphs the model referred to; they do not prove that an answer is correct.

## Data and licence

The PeerQA text is **not** stored in this repository. If TUdatalib's bot check blocks the build server's download, the selected papers' lines are supplied as a Render secret file (`peerqa_subset.jsonl.gz.b64`: gzip + base64 of exactly the subset), accepted only if its SHA-256 matches the subset fingerprint in `config/v1_reference.json`. `scripts/fetch_peerqa.py` downloads PeerQA v1.0 from [TUdatalib](https://tudatalib.ulb.tu-darmstadt.de/handle/tudatalib/4467) during the build, checks that `papers.jsonl` has the exact SHA-256 of the version I evaluated, keeps only the selected papers, and stops with an error otherwise.

PeerQA: Baumgärtner, T., Briscoe, T., & Gurevych, I. (2025). *PeerQA: A scientific question answering dataset from peer reviews*. [arXiv:2502.13668](https://arxiv.org/abs/2502.13668). Code: [UKPLab/peerqa](https://github.com/UKPLab/peerqa). Licence: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). `config/Article-only filter.csv` contains short excerpts of two PeerQA papers and is shared under the same licence.

## Running it

```
pip install -r backend/requirements.txt
python scripts/fetch_peerqa.py
(cd frontend && npm ci && npm run build)
cd backend && PAPERLENS_DEV=1 GROQ_API_KEY=... uvicorn main:app --port 8000
```

For interface development, run `npm run dev` in `frontend/` next to the backend; API calls are passed on to port 8000. Tests: `npm test` in `frontend/`, and `python scripts/check_equivalence.py` from my Skills folder.

On Render (free plan, `render.yaml`): set `GROQ_API_KEY` and `PAPERLENS_ACCESS_CODE` in the dashboard. Keys are never stored in the repository.
