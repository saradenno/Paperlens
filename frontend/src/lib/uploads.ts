// Uploaded papers (app v1.4): one text-based scientific-paper PDF at a time. The server extracts
// the PDF in memory (upload extraction version B) and returns numbered passages; they are kept in
// this browser and sent with each question, so the server keeps nothing. Answers about uploaded
// papers use the same v1 retrieval, prompt and settings, but have no checked reference answers.
import type { Paper } from './api';
import type { Store } from './records';

export type UploadedPassage = { pid: number; page: number | null; pages: number[]; text: string };
export type UploadedPaper = {
  paper_id: string; title: string; filename: string; pages: number; extraction_version: string;
  uploaded_utc: string; passages: UploadedPassage[];
  /** SHA-256 of the uploaded PDF (app v1.6); its copy is kept in this browser's IndexedDB, not in this record. */
  pdf_sha256?: string;
  /** App v1.8, longer PDFs: the first page read and the PDF's total number of pages ("pages" is the number read). */
  first_page?: number; pdf_pages?: number;
};

/** "pages 41 to 80 of 112" for a paper of which only a window was read; '' when the whole PDF was read. */
export function partRead(u: Pick<UploadedPaper, 'first_page' | 'pages' | 'pdf_pages'>): string {
  if (!u.pdf_pages || u.pdf_pages <= u.pages) return '';
  const a = u.first_page ?? 1;
  return `pages ${a} to ${a + u.pages - 1} of ${u.pdf_pages}`;
}

export function newUploadId(): string {
  try { return `upload-${crypto.randomUUID().slice(0, 8)}`; } catch { return `upload-${Date.now().toString(36)}`; }
}

export function isUploadId(paperId: string): boolean {
  return paperId.startsWith('upload-');
}

/** An uploaded paper as it appears in paper lists. */
export function toPaper(u: UploadedPaper): Paper {
  return { paper_id: u.paper_id, title: u.title, article_only: false, n_paragraphs: u.passages.length, uploaded: true, pages: u.pages };
}

/** What the browser sends with each question about an uploaded paper. */
export function uploadPayload(u: UploadedPaper) {
  return { title: u.title, extraction_version: u.extraction_version,
    passages: u.passages.map((p) => ({ pid: p.pid, page: p.page, pages: p.pages, text: p.text })) };
}

/** "p. 7" or "pp. 7–8"; empty when no page is known (PeerQA passages). */
export function pageLabel(pages?: number[] | null): string {
  if (!pages || pages.length === 0) return '';
  const lo = Math.min(...pages), hi = Math.max(...pages);
  return lo === hi ? `p. ${lo}` : `pp. ${lo}–${hi}`;
}

/** Uploaded papers that no space uses any more can be removed from the browser. */
export function unusedUploads(store: Store): string[] {
  const used = new Set(store.spaces.flatMap((s) => s.paper_ids));
  return store.uploads.filter((u) => !used.has(u.paper_id)).map((u) => u.paper_id);
}

/** Whether a store fits in this browser's storage (about 5 MB per site). */
export function storeSize(store: Store): number {
  return new Blob([JSON.stringify(store)]).size;
}
export const STORAGE_LIMIT = 4.5 * 1024 * 1024;
