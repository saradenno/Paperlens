# Sketch (not implemented, not run): BM25 versus hybrid retrieval on uploaded papers

Development experiment for later, separate from the frozen PeerQA evaluation (which stays on BM25, k = 10).

## Why it might be worth running
After the heading test, the only answerable development question with a required element outside the top 10 is
A1 (its encoder paragraph ranks 19th with headings in the searchable text, 23rd without). The question's words
("encoder", "decoder", "model") occur in many passages, so BM25 cannot single out the answer. One failure on 15
questions is weak justification on its own: the experiment becomes worthwhile if a fresh paper with paraphrased
questions (the answer worded differently from the question) shows more failures of this kind.

## Fixed for both methods
- Extraction version and passages: D's passages with the D2 heading associations (identical in both arms).
- Searchable text: heading + passage text in both arms (BM25 tokens and embedding input).
- Model-visible passages, k = 10, the v1 prompt and generation settings unchanged.
- Questions: the 15 answerable development questions (plus the unanswerable ones for their related passages),
  and any fresh-paper questions approved before running.

## Hybrid settings (documented before running)
- Embedding model: sentence-transformers/all-MiniLM-L6-v2, cosine similarity, zero-shot (the model used in my
  step-2 comparison, so results stay comparable); a second model only as a separately labelled arm.
- Fusion: reciprocal rank fusion, 1/(60 + rank) per ranking, ties kept in paper order (as in step 2).
- Candidate pool: full rankings from both methods before fusion.

## What counts as an improvement (decision rule to fix before running)
Hybrid recovers required elements that BM25 misses (A1 E1 here) without losing any required element BM25
retrieves, on the same questions and k. Ranks of supporting passages and prompt lengths reported for both.
It is not assumed that hybrid is better because kotaemon uses it; my step-2 check found hybrid behind BM25 at
k = 10 (25 versus 28 of 55 questions).

## Resources
- Offline: the MiniLM model is small (about 90 MB) and runs on CPU; embedding about 100–200 passages per paper.
- Hosted: an embedding model in the app needs memory beyond Render's free 512 MB together with the backend, or
  an embedding API with its own limits; this is a separate deployment question, decided after the results.
