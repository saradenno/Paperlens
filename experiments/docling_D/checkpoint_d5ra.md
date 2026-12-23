# Candidate D (Docling): checkpoint on d5ra09726f.pdf

Development evidence on a familiar PDF (the confirmation-check paper), not proof of general reliability.
Run: `runs/docling_D_20261223-222822` (conversion on my Mac); analysis: `analyse_D.py` (report `report_d5ra.json`).
Extraction quality and deployment feasibility are separate conclusions.

## Extraction quality: D compared with B and the rendered PDF

| Check | B | D |
|---|---|---|
| BQ1 sentence (p2 → p3, Fig. 2 between) in one passage | no (split across two passages by the Fig. 2 caption) | yes; correct pages 2–3 |
| BQ2 sentence (column break, p4) in one passage | no (start joined to a heading and p5 text; end in another passage) | yes, followed by its conclusion "This demonstrates …"; page 4 |
| Section headings found (19 printed in the PDF) | 2 | 19 (two contain the lost "fi" ligature); 3 false: "RSC Advances", "PAPER", the title |
| Figure captions / tables | captions treated as prose | 4 figure captions and Table 1 (with its caption) as separate passages |
| Formulas | garbled text inside prose passages | 3 labelled as formulas; text is the PDF's own garbled text (formula enrichment off) |
| Page headers and footers | removed by B's rules | 30 left out (furniture) |
| References | prose passages | 36 reference entries under "References" |
| Text found compared with pdftotext (word pairs) | 0.93 | 0.93 |
| Pages of the 12 required-element fragments | 12 of 12 correct | 12 of 12 correct |
| Lost fi/fl ligatures ("scientic") | present | still present (same text layer) |

Other fixes seen by reading the passages: the Conclusion paragraph split across columns is joined correctly
(passage 52); the Discussion text that B interleaved ("In such contexts, precise absolute performance levels")
is in the right order (passage 45); Discussion and Conclusion are no longer mixed (B's passage 61).

New or remaining problems in D:
1. Page 1 order: the first two Introduction paragraphs come before the affiliations and the abstract; the title
   is detected as a heading, so the abstract and the rest of the Introduction get the title as their heading,
   and the affiliation, licence line and author list end up in one passage.
2. Page 3, around the full-width Fig. 3: one Docling text item joins "An overview of the inputs and evaluation
   setup" with "we employed three core RAGAS metrics …" (wrong); the true continuations ("across all four
   methods …" and "… RAG system assessment") are separate passages.
3. Line-end hyphens are removed in compound names: RAG-Qwen → RAGQwen, RAG-Gemini → RAGGemini, BERT-Score →
   BERTScore (2×), Qwen2.5-7B-Instruct → Qwen2.5-7BInstruct (B keeps the hyphens).
4. Table 1's footnote appears twice in the table's Markdown.

## Retrieval (BM25, k = 10, v1 prompt; no model calls)
Required-element coverage in the top 10 is the same for B and D: BQ1 2/2, BQ2 3/3, O1 2/2, O2 2/2, O3 2/2.

## Resources (deployment feasibility)
Mac (Apple M1, 8 cores, 16 GB, macOS 15.3.2, Python 3.11.0), CPU only, 4 threads; one run.
- Model download (first run only): 67 s; models on disk 669 MB (layout 164 MB, an ONNX copy of the layout
  model 163 MB that this setup does not use, TableFormer 342 MB); environment 1.43 GB.
- Per worker: import 9.4 s; model loading 31.9 s; conversion 14.7 s and 16.8 s for the 8 pages (identical
  output both times); peak resident memory 834 MB after loading and 1,615 MB during conversion.
- B for comparison (cloud workspace, Intel Xeon, 2 cores; a different machine): 0.3–0.4 s, peak 46 MB.

Measured with time.perf_counter and ru_maxrss of the worker process (child processes: 7 MB). Shared libraries
count towards resident memory and macOS may compress memory. A Mac measurement does not show what Render
uses, but the peak is about three times the free plan's 512 MB, so D does not fit the free hosted app as it is.

## Checkpoint
D improves this PDF substantially (both boundary sentences whole, headings, captions, tables, references and
page furniture distinguished) with moderate new problems (page-1 order, one wrong join around a full-width
figure, removed hyphens). It is practical to run locally (about a minute per paper including model loading).
Next: the five-PDF comparison, with A3, BQ1, BQ2, the learning-rate exponent and U2's formula.
