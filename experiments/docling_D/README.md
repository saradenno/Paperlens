# Candidate D: Docling extraction (upload extension, development experiment)

Offline comparison of Docling's layout-aware PDF extraction with B. The app stays on B; nothing
here is imported by the app; the frozen evaluation, files and earlier results are unchanged.
No Groq calls, no remote parsing services, no paid services.

## Files
- `convert_docling.py`: runs on my Mac in a separate environment (`~/docling_env`). Records the
  setup, downloads only the layout and TableFormer models (timed and sized), then converts each
  PDF in its own offline worker process (model loading timed separately from two conversions;
  peak memory recorded). Saves the structured DoclingDocument JSON and a Markdown view.
- `analyse_D.py`: builds D's passages from the saved JSON (structure kept: tables with their own
  captions, figure captions, footnotes, formulas and references as separate passages; page
  headers and footers left out; B's continuation rule; no overlap; B's split length) and compares
  D with B: extraction quality and retrieval (BM25, k = 10, v1 prompt) reported separately.
- `runs/`: copies of the run folders from `~/paperlens_runs/docling_D_<time>/`.

## Fixed settings
Docling 2.159.2 (MIT; docling-core 2.110.0, docling-ibm-models 4.0.6, docling-parse 7.29.1, all MIT).
OCR off; table structure on (TableFormer, default `accurate` mode); formula and code enrichment
off; picture classification, picture description and chart extraction off (the paper's own
captions are kept, nothing is generated); no page, picture or table images; remote services and
external plugins off; CPU, 4 threads. Layout model: Docling's default (Heron,
`docling-project/docling-layout-heron`); table model: `docling-project/docling-models`. Docling
asks for the `main` revision, so the downloaded commit hashes and the licences in the model cards
are recorded in `run.json`.

## Status
Development evidence on familiar PDFs, not proof of general reliability. Starts with
d5ra09726f.pdf (BQ1, BQ2); the five-PDF comparison follows only after the checkpoint.
