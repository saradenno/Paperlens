# Increasing-k experiment (k = 10, 20, 30): prediction, recorded before the offline check

Recorded 25 December 2026, before any retrieval or model result for this experiment was produced. If a revision is added after the offline check, it is added below and this prediction stays unchanged.

## Design (fixed before the offline check)
- Questions: all 19 frozen main-evaluation questions (12 answerable, 7 unanswerable).
- Conditions: k = 10, 20 and 30; one fresh run per question at each k (57 requests). k = 10 is run fresh alongside the others; the original frozen results are historical context, not the k = 10 comparison arm.
- Unchanged: PeerQA's extracted paragraphs with the approved article-only filter (not uploaded-PDF extraction, not Docling), BM25, the v1 prompt, the model and generation settings, the same seed.
- The frozen evaluation files stay unchanged; this follow-up is saved separately.
- Rationale: in my Deep Dive interview, Theresa (A1) advised testing where abstention breaks down by adding more chunks or more instructions, and counting abstention answers. k = 10, 20 and 30 are my own experimental choice, not her proposal. Manual scoring stays primary; a regex acknowledgement check is diagnostic only. One run per condition does not establish repeated-run stability.

## Prediction (Sara's words)
"I expect increasing k from 10 to 20 and 30 to retrieve some evidence that was previously missed, which may help the model give more complete answers. However, the extra passages may also contain related but non-answering information, making it harder to identify the relevant evidence. This could lead to unsupported claims or less appropriate acknowledgement of missing information.
I do not expect more passages to improve every answer or necessarily cause hallucinations. For unanswerable questions, I expect the model to continue acknowledging the gap, but I want to test whether additional context makes that behaviour less consistent. I also expect longer prompts and higher token usage."
