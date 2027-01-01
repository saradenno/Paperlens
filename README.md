# PaperLens

**Ask a question about a scientific paper and get an answer you can check.** PaperLens retrieves ten paragraphs of one paper, lets a language model answer only from them, cites the paragraph IDs it used and says what those paragraphs do not contain. Every cited paragraph opens next to the answer; for an uploaded paper, it can also be shown on the paper's own PDF page.

I built PaperLens for my Skills project in the Understanding AI minor at Inholland (2026–2027). It is a research prototype, not a product: I built it to find out where a source-grounded assistant helps and where it stops being reliable. This README is written for Data Science students and practitioners who use AI to read papers.

> **Status.** The hosted demo runs app v1.7 with the frozen answering pipeline v1. This repository also contains app v1.8 (interface changes from my user tests), which is not deployed yet. The hosted demo needs an access code, because it runs on a free model allowance.

## The one example to remember: 22%

One of the papers in my test set reports that 22% of press releases exaggerated correlational findings as causal. PaperLens retrieved the right paragraph and cited it. But in 11 of my 12 repeated attempts, the answer left out **what the 22% is a percentage of**: only the pairs whose papers drew correlational conclusions (22% of 6,244 pairs, about 8.5% of all pairs). The citation was real, the number was real, and the answer still misled. One of my two test users said she would have quoted it as it was.

A citation tells you where to look. It does not tell you that the claim is right.

## What I found

| What I tested | Result | Decision |
|---|---|---|
| Passages against the title only (12 answerable questions) | 7 correct, complete and supported answers with passages; 0 with the title only | Passages clearly help |
| BM25, embeddings and a hybrid (55 development questions, k = 10) | All annotated evidence retrieved for 28, 22 and 25 questions | BM25, k = 10 (for my data, not in general) |
| Retrieving 10, 20 or 30 paragraphs | 9, 8 and 10 of 12; a 2.4 times larger prompt for one extra good answer | Kept k = 10 |
| A prompt that asks for conditions, attribution and full citations | Kept the 22% subgroup once in 3 attempts; more contradictions; one invalid citation ID | Kept v1 |
| Structured JSON output with Python checks | Fewer structural failures (3 against 5), but fewer good answers (5 against 9 of 12) | Kept v1 |
| A second, larger model as a citation judge | Caught 3 of 6 citations that did not support their claim; 1 false alarm in 110 | Not added |
| Two moderated user tests | Both liked that a citation opens its passage; the "no answer" state looked like an answer | 13 interface changes in v1.8 |

Every change was decided by a rule I wrote before running it, and the prompt and JSON experiments were scored blind. The pattern across all of them: **the parts of reliability that can be checked mechanically worked; the parts that need understanding did not.** Dropped conditions, claims credited to the wrong study, and real citations that did not support the claim survived more context, more instructions, a stricter format and a second model.

## How I would check an answer (and how you can)

1. Ask one focused question about one paper.
2. Open every cited passage and read the sentence around the claim.
3. For every number: what is it a share of, what is it compared with, at which cut-off?
4. Whose finding is it: this paper's, or earlier research it quotes?
5. Was the amount tested, or established as a minimum?
6. For formulas, symbols and tables, look at the original PDF page.
7. If the answer says something is missing, rephrase once and search the paper yourself.
8. Cite the paper, never the assistant.

## How it works

- **Backend (Python, FastAPI):** runs my evaluated pipeline unchanged (`backend/pipeline/`), checked by SHA-256 fingerprint at start-up: BM25 retrieval with k = 10, my v1 prompt and openai/gpt-oss-20b on Groq. A shared queue respects Groq's free-tier limits.
- **Interface (React + Vite, `frontend/`):** my own design (a style guide first, then Lovable, then a redesign after my user tests). Answers, cited passages, the original-PDF view, subject spaces, uploads of one text-based PDF, and in v1.8 notes per paper.
- **Privacy:** the question, the paper's title and the ten retrieved paragraphs go to Groq. Questions, answers, feedback and notes stay in the reader's browser; the server keeps nothing. An uploaded PDF is read once on the server and not stored there.
- **Checks:** `checks/` contains the results of my offline and browser checks, including `checks/usability_v18_20261231-220257.json` (57 of 57 passed, no model calls).

## Limits

19 selected PeerQA questions, one model, BM25 only, mostly one run per question, scored by me without a second scorer (with AI assistance for first proposals, which I reviewed). Two user tests are examples, not rates. Answers about uploaded papers have not been evaluated against reference answers.

## Data and licence

The PeerQA text is **not** stored in this repository; `scripts/fetch_peerqa.py` downloads PeerQA v1.0 from [TUdatalib](https://tudatalib.ulb.tu-darmstadt.de/handle/tudatalib/4467) during the build and checks its SHA-256.

PeerQA: Baumgärtner, T., Briscoe, T., & Gurevych, I. (2025). PeerQA: A scientific question answering dataset from peer reviews. In *Proceedings of NAACL 2025* (pp. 508–544). https://doi.org/10.18653/v1/2025.naacl-long.22. Licence: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). `config/Article-only filter.csv` contains short excerpts of two PeerQA papers and is shared under the same licence.

**Papers used to test uploads.** Some result files in `checks/` contain short passages that PaperLens extracted from the openly available papers I used to test uploading, kept so the checks can be reproduced. All rights in those passages remain with their authors and publishers:

- Manning, E., Wein, S., & Schneider, N. (2020). A human evaluation of AMR-to-English generation systems. *COLING 2020*. https://doi.org/10.18653/v1/2020.coling-main.420
- Meng, R., Zhao, S., Han, S., He, D., Brusilovsky, P., & Chi, Y. (2017). Deep keyphrase generation. *ACL 2017*. https://doi.org/10.18653/v1/P17-1054
- Gong, M., Davies, J., Killick, R., Nemeth, C., Liu, S., & Quinton, J. N. (2025). A changepoint approach to automated estimation of soil moisture drydown parameters from time series data. *Scientific Reports, 15*, 42970. https://doi.org/10.1038/s41598-025-27067-w
- Soric, M., Gracianne, C., Manolescu, I., & Senellart, P. (2025). Benchmarking table extraction from heterogeneous scientific PDF documents. arXiv. https://arxiv.org/abs/2511.16134

**My own code.** I have not chosen a licence yet, so the code is shared for reading and learning; please ask me before reusing it.

## Running it

```
pip install -r backend/requirements.txt
python scripts/fetch_peerqa.py
(cd frontend && npm ci && npm run build)
cd backend && PAPERLENS_DEV=1 GROQ_API_KEY=... uvicorn main:app --port 8000
```

On Render (free plan, `render.yaml`): set `GROQ_API_KEY` and `PAPERLENS_ACCESS_CODE` in the dashboard. Keys and the access code are never stored in the repository.

## More

The full write-up (what I built, every experiment, and where PaperLens stops being reliable) is part of my Personal Process Bio and is not in this repository.
