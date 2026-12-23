# Candidate D (Docling) compared with B on the five upload PDFs

Development evidence on familiar PDFs, not proof of general reliability. No model calls; the app stays on B.
Conversion: `runs/docling_D_20261223-223618` (my Mac); analysis: `analyse_D.py` (`report_5pdfs.json` in the run folder).
Settings as in README.md (OCR off, table structure on, formula enrichment off, no generated captions, CPU, 4 threads).

## 1. Extraction quality (checked against the PDFs)

| Case | B | D |
|---|---|---|
| A3 (#30, p7 → p8): "recall around 8% (15%) of keyphrases at top 10 (50) predictions" | split: "8%" in one passage, "(15%) … top 10 (50)" in the next | whole sentence in one passage, pages 7–8, all values present |
| A4 (#30, p6): initial learning rate = 10⁻⁴ (superscript in the PDF) | exponent lost: "= 10−" | "= 10-4": ambiguous notation, the superscript is not kept |
| U2 (gong, p4–5): "1/e" and "ω = −1/log(λ)" (stacked fractions in the PDF) | "1 e" and "ω = log(λ)" (minus and 1 lost: wrong) | "1e" and "ω = - 1 log(λ)" (symbols kept, fraction lost: ambiguous) |
| BQ1 (d5ra, p2 → p3, Fig. 2 between) | split | whole, pages 2–3 |
| BQ2 (d5ra, column break p4) | split, with a heading and p5 text joined in | whole, followed by its conclusion |

| PDF | Headings: B → D | Tables (with own caption) | Figure captions | Other labels in D |
|---|---|---|---|---|
| s41598 (gong) | 1 → 21 | 4 (B: table cells as prose) | 8 | 69 page headers/footers left out, 2 formulas |
| soric | 2 → 31 | 4 | 4 | 12 footnotes, 20 page headers left out |
| P17-1054 (#30) | 13 → 26 | 4 | 1 | 11 formulas, 14 page footers left out |
| coling (#0) | 20 → 24 | 5 | 4 | 6 AMR examples labelled as code, 8 footnotes |
| d5ra | 5 → 22 (19 of 19 real ones) | 1 | 4 | 3 formulas, 30 headers/footers left out |

Text compared with pdftotext (share of word pairs found): B 0.93–0.98, D 0.91–0.96. The lower D values come
from tables written as Markdown (different cell order) and figure-internal text that is not extracted; the only
body line missing in D across the five PDFs is the author line of s41598 p1.

Problems in D:
1. Page 1 / front matter: d5ra's first Introduction paragraphs come before the abstract; affiliations and the
   licence line become body text; in s41598 an affiliation footnote ("1 School of Mathematical …") is joined into
   an Introduction sentence by the continuation rule.
2. One wrong join inside a Docling item (d5ra p3, around the full-width Fig. 3).
3. Line-end hyphens removed in compound names (RAG-Qwen → RAGQwen, Qwen2.5-7B-Instruct → Qwen2.5-7BInstruct).
4. Formulas have no readable text without formula enrichment (kept as the PDF's own text; unchanged from B).
5. Large tables become very long passages (up to 10,234 characters in soric); none was retrieved in these tests,
   but one could make a prompt much longer.
6. The continuation rule (taken from B) joins 2–3 reference entries in soric; they stay retrievable.
7. Lost fi/fl ligatures remain where the PDF's text layer lacks them (d5ra); s41598's ligature damage is gone.

## 2. Retrieval (BM25, k = 10, v1 prompt; required elements in the top 10)

Identical for B and D on 14 of 15 answerable questions (U1, U2, U4, U5, #30, #0, A2, A3, A4, BQ1, BQ2, O1–O3).
A3: the whole sentence is in one retrieved passage with D (B: no).
Regression: A1 ("What encoder and decoder does the model use?") B 2/2 → D 0/2. The supporting paragraph is intact
in D (passages 38 and 39), but B had merged the undetected heading "3.3 Details of the Encoder and Decoder" into
that paragraph, and those words matched the question. D separates the heading correctly, and headings are not
indexed, so the paragraph falls out of the top 10. Correct structure removed words that helped retrieval.
Prompt size against B: −12% to +29%.

## 3. Resources (deployment feasibility, separate from quality)

Mac (Apple M1, 16 GB, macOS 15.3.2, Python 3.11.0), CPU, 4 threads; one run per PDF.

| PDF | Pages | Model loading (s) | Conversion 1 / 2 (s) | Peak memory (MB) |
|---|---|---|---|---|
| d5ra | 8 | 8.6 | 15.2 / 13.6 | 1,331 |
| P17-1054 | 11 | 5.7 | 22.0 / 21.5 | 1,696 |
| soric | 11 | 6.9 | 33.6 / 36.5 | 2,028 |
| s41598 | 14 | 6.5 | 30.0 / 25.2 | 1,626 |
| coling | 14 | 5.5 | 26.6 / 29.7 | 1,947 |

Model loading took 31.9 s in the first run (cold) and 5.5–8.6 s here; memory after loading 809–898 MB. Output was
identical between the two conversions of every PDF. B (cloud workspace, different machine): about 0.4 s and 46 MB
for d5ra. Peak memory is 2.6–4× Render's free 512 MB.

## 4. Conclusions (kept separate)
- Extraction quality: D is clearly better on reading order, headings, tables, captions, footnotes and page
  furniture, and fixes A3, BQ1 and BQ2; A4's exponent and U2's formulas keep their symbols but lose superscripts and fractions (ambiguous); the lost ligatures remain in d5ra, and it adds the
  problems listed above.
- Retrieval: unchanged except one regression (A1) caused by headings no longer being part of the passage text.
- Deployment: practical locally; does not fit Render's free plan; needs a host with at least about 2–3 GB free
  memory for one conversion at a time.
