# Upload experiment 8 — D2 versus D-M (offline, development): prediction and decision rule

Recorded before running. Development evidence: the change was designed after observing A1, so a pass is not independent confirmation.

## Arms
- Control: D2 passages without merging (`analyse_D.build_d(headings="D2")`).
- Candidate: D-M, with eligible neighbouring prose paragraphs grouped into passages.

Both arms use the same D2 heading corrections. Headings stay unindexed and out of the model-visible text in both arms. BM25 settings, k = 10 and the answering prompt are unchanged. No model calls.

## Merge conditions
Merge only when:
- passages are consecutive in the document's reading order;
- they belong to the same confidently identified section;
- no table, caption, formula, footnote, reference block or section boundary intervenes;
- the resulting passage is at most 1,000 characters, including separators.

Do not merge passages simply because both have missing or uncertain headings. Preserve source text, constituent passage IDs and all source pages. Do not truncate existing long tables or other non-prose passages to satisfy the merge limit. A merge audit records exactly what was grouped and why.

Implementation choices (fixed before running): prose = Docling `text`/`paragraph` passages (list items are not merged); "confidently identified section" = a non-empty D2 heading; separator = one line break ("\n", 1 character, counted in the limit); grouping is greedy in reading order; any non-furniture Docling item between two passages (other than items already inside them) blocks the merge; page headers and footers do not.

## Prediction (Sara's words)
"I expect grouping the adjacent encoder and decoder paragraphs to improve A1's ranking because their complementary information will be searchable together. I hope both required elements reach the top 10 without reducing evidence coverage elsewhere. However, longer passages may change BM25 rankings, so I do not assume that merging will improve every question."

## Decision rule
Run on all 15 answerable development questions. D-M progresses to proposed answer validation only if:
1. both A1 elements are retrieved in the top 10;
2. no required element retrieved by the control is lost;
3. the complete-sentence checks for A3, BQ1 and BQ2 still pass;
4. non-prose passages remain unchanged and every newly merged passage respects the limit.

Reported: supporting-passage ranks, element coverage, passage counts, prompt-token lengths and any incorrect or uncertain merges. B's existing results are kept as context; the controlled comparison is D2 versus D-M. Kept separate from the planned increasing-k experiment (k = 10, 20, 30).

## Amendment before running (25 December 2026, before any D-M result was produced)
Separator changed from a blank line to one line break. Reason: rag_core.build_rag_prompt separates passages with blank lines, so a blank line inside a merged passage would look like a new, unlabelled passage to the model. BM25 is unaffected (whitespace is not tokenised); the merge limit becomes 1 character less strict per join.
