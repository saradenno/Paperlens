# Increasing-k experiment (k = 10, 20, 30): prediction, recorded before the offline check

Recorded 25 December 2026, before any retrieval or model result for this experiment was produced. If a revision is added after the offline check, it is added below and this prediction stays unchanged.

## Design (fixed before the offline check)
- Questions: all 19 frozen main-evaluation questions (12 answerable, 7 unanswerable).
- Conditions: k = 10, 20 and 30; one fresh run per question at each k (57 requests). k = 10 is run fresh alongside the others; the original frozen results are historical context, not the k = 10 comparison arm.
- Unchanged: PeerQA's extracted paragraphs with the approved article-only filter (not uploaded-PDF extraction, not Docling), BM25, the v1 prompt, the model and generation settings, the same seed.
- The frozen evaluation files stay unchanged; this follow-up is saved separately.
- Rationale: in my Deep Dive interview, interviewee A1 advised testing where abstention breaks down by adding more chunks or more instructions, and counting abstention answers. k = 10, 20 and 30 are my own experimental choice, not her proposal. Manual scoring stays primary; a regex acknowledgement check is diagnostic only. One run per condition does not establish repeated-run stability.

## Prediction (Sara's words)
"I expect increasing k from 10 to 20 and 30 to retrieve some evidence that was previously missed, which may help the model give more complete answers. However, the extra passages may also contain related but non-answering information, making it harder to identify the relevant evidence. This could lead to unsupported claims or less appropriate acknowledgement of missing information.
I do not expect more passages to improve every answer or necessarily cause hallucinations. For unanswerable questions, I expect the model to continue acknowledging the gap, but I want to test whether additional context makes that behaviour less consistent. I also expect longer prompts and higher token usage."

## Revision recorded 26 December 2026, after the offline check and before any model call

Recorded at 09:14 UTC on 26 December 2026. At that moment no run folder existed and no answer for this experiment had been produced. This revision was written after the offline check (retrieval coverage and token sizes, no model answers). The prediction above stays unchanged; this revised prediction and the decision rule below are the ones I will compare the results with.

### Revised prediction (Sara's words)
"I expect increasing k from 10 to 20 and 30 to retrieve some evidence that was previously missed, helping the model answer certain questions more completely. However, additional passages may also contain related but non-answering information. I expect the results to vary: more context could help some answers while making others less precise or introducing unsupported claims.
For the unanswerable questions, I expect the model to acknowledge missing information, but I want to test whether it continues doing so as more passages are supplied. I do not assume that increasing k will necessarily cause hallucinations or reveal a breaking point.
This experiment follows interviewee A1's interview suggestion to increase the amount of context and investigate when abstention breaks down. The specific values k = 10, 20 and 30 are my way of testing that suggestion, not values prescribed by her. (Interviewee A1 interview transcript, 11:14–11:50 and 23:13–24:32.)"

### Decision and interpretation rule (Sara's words)
"I will compare the fresh k = 10, 20 and 30 answers using my existing scoring rules. I will assess answerable and unanswerable questions separately and check whether additional passages actually contain more required evidence.
A larger k will be a candidate for further validation if it produces more correct, complete and supported answers on answerable questions, without fewer appropriate acknowledgements on unanswerable questions. I will also inspect individual regressions, unsupported claims and token usage rather than relying only on totals.
The app will remain at k = 10 during this experiment. One run per question and k cannot establish reliability across repeated runs, so a promising result will not automatically change the app.
Interviewee A1 also suggested counting abstention with a pattern check. I will use that only as a diagnostic alongside manual scoring, because acknowledgement wording alone does not establish that the response is appropriate. (Interviewee A1 interview transcript, 26:33–27:14.)
If performance does not deteriorate, I will report that no breakdown was observed under these tested conditions."

### Run plan (fixed before any call)
57 fresh requests with `run_k.py`, over two days mixed by answerability and balanced by estimated tokens: day A = #20, #47, #73, #75, #115, #31 (answerable) and #58, #13, #18, #B-ecbcef29 (unanswerable), 30 requests; day B = #12, #35, #101, #120, #104, #99 (answerable) and #70, #95, #B-726e5635 (unanswerable), 27 requests. The three k values of each question are sent one after the other; at least 65 s between requests.
