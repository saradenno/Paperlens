// Session records kept in this browser, so the researcher can export them after a user test.
// The server's files are temporary (Render free tier), so this export is the record that is kept.
import type { FeedbackRecord, RunRecord } from './api';
import type { Space } from './spaces';

// space_id: the subject space the question was asked in; absent = "All PeerQA papers".
export type Entry = { id: string; paper_id: string; space_id?: string; question: string; rag?: RunRecord; baseline?: RunRecord };
// Deleting a space keeps its questions here, so no run record is lost before export.
export type Store = { entries: Entry[]; feedback: FeedbackRecord[]; spaces: Space[] };

const KEY = 'paperlens-records-v1';

export function loadStore(): Store {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw) { const s = JSON.parse(raw) as Partial<Store>; return { entries: s.entries ?? [], feedback: s.feedback ?? [], spaces: s.spaces ?? [] }; }
  } catch { /* storage unavailable: keep records in memory only */ }
  return { entries: [], feedback: [], spaces: [] };
}

export function saveStore(store: Store): void {
  try { window.localStorage.setItem(KEY, JSON.stringify(store)); } catch { /* in memory only */ }
}

export function exportStore(store: Store, app: string): void {
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const blob = new Blob([JSON.stringify({ exported_utc: new Date().toISOString(), app, ...store }, null, 1)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `paperlens-session-${stamp}.json`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
