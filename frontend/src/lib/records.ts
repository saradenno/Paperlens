// Session records kept in this browser, so the researcher can export them after a user test.
// The server's files are temporary (Render free tier), so this export is the record that is kept.
import type { FeedbackRecord, RunRecord } from './api';
import type { Space } from './spaces';
import type { UploadedPaper } from './uploads';

// space_id: the subject space the question was asked in; absent = "All PeerQA papers".
export type Entry = { id: string; paper_id: string; space_id?: string; question: string; rag?: RunRecord; baseline?: RunRecord };
// Deleting a space keeps its questions here, so no run record is lost before export.
// uploads: uploaded papers (title and extracted passages), kept only in this browser (app v1.4).
export type Store = { entries: Entry[]; feedback: FeedbackRecord[]; spaces: Space[]; uploads: UploadedPaper[] };

const KEY = 'paperlens-records-v1';

export function loadStore(): Store {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw) { const s = JSON.parse(raw) as Partial<Store>; return { entries: s.entries ?? [], feedback: s.feedback ?? [], spaces: s.spaces ?? [], uploads: s.uploads ?? [] }; }
  } catch { /* storage unavailable: keep records in memory only */ }
  return { entries: [], feedback: [], spaces: [], uploads: [] };
}

/** Returns false when the browser refused to save (for example because its storage is full). */
export function saveStore(store: Store): boolean {
  try { window.localStorage.setItem(KEY, JSON.stringify(store)); return true; } catch { return false; }
}

export function exportStore(store: Store, app: string): void {
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const blob = new Blob([JSON.stringify({ exported_utc: new Date().toISOString(), app, ...store }, null, 1)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `paperlens-session-${stamp}.json`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
