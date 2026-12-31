// Notes per paper (app v1.8), from P1's user test: a researcher writing a conclusion wants to mark
// a passage they have not read properly yet, or something they doubt, and come back to it later.
// A note belongs to one paper and, optionally, one paragraph (pid) and the words selected in it.
// Notes stay in this browser under their own key: they are the reader's own writing, so they are
// not part of the research export of questions and feedback. They can be exported as Markdown.

export type NoteKind = 'useful' | 'doubt' | 'idea';
export const KINDS: [NoteKind, string][] = [['useful', 'Useful'], ['doubt', 'Doubt'], ['idea', 'Idea']];
export const kindLabel = (k: NoteKind) => KINDS.find(([v]) => v === k)?.[1] ?? k;

export type Note = {
  id: string; paper_id: string;
  /** Paragraph ID such as "P39"; null for a note about the whole paper. */
  pid: string | null;
  /** Section heading of that paragraph when the note was made, for display. */
  heading?: string | null;
  kind: NoteKind;
  /** The selected words, exactly as in the passage; '' when none were selected. */
  quote: string;
  text: string;
  /** The answer the note was made from, so it can be opened again. */
  run_id?: string;
  created_utc: string; updated_utc: string;
};

const KEY = 'paperlens-notes-v1';

export function loadNotes(): Note[] {
  try { const n = JSON.parse(window.localStorage.getItem(KEY) ?? '[]'); return Array.isArray(n) ? n : []; } catch { return []; }
}
export function saveNotes(notes: Note[]): boolean {
  try { window.localStorage.setItem(KEY, JSON.stringify(notes)); return true; } catch { return false; }
}

function newId(): string {
  try { return `note-${crypto.randomUUID().slice(0, 8)}`; } catch { return `note-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`; }
}

export function makeNote(fields: Pick<Note, 'paper_id'> & Partial<Note>): Note {
  const now = new Date().toISOString();
  return { id: newId(), pid: null, kind: 'useful', quote: '', text: '', created_utc: now, updated_utc: now, ...fields };
}

export const pidNumber = (pid: string | null) => (pid ? Number(pid.slice(1)) : Number.POSITIVE_INFINITY);

/** Notes in the order of the paper: by paragraph, whole-paper notes last, then oldest first. */
export function sortNotes(notes: Note[]): Note[] {
  return [...notes].sort((a, b) => pidNumber(a.pid) - pidNumber(b.pid) || a.created_utc.localeCompare(b.created_utc));
}

export function notesOf(notes: Note[], paperId: string): Note[] {
  return sortNotes(notes.filter((n) => n.paper_id === paperId));
}

/** Filter by kind ('all' for every kind) and by search text in the note, the quote and the paragraph ID. */
export function filterNotes(notes: Note[], kind: NoteKind | 'all', search: string, paperIds?: string[]): Note[] {
  const q = search.trim().toLowerCase();
  return notes.filter((n) => (kind === 'all' || n.kind === kind) && (!paperIds || paperIds.includes(n.paper_id))
    && (!q || `${n.text} ${n.quote} ${n.pid ?? ''} ${n.heading ?? ''}`.toLowerCase().includes(q)));
}

/** Markdown grouped per paper, with paragraph IDs, in the order the papers are given. */
export function notesMarkdown(notes: Note[], papers: { paper_id: string; title: string }[]): string {
  const groups = papers.filter((p) => notes.some((n) => n.paper_id === p.paper_id)).map((p) => `# ${p.title}\n\n` +
    sortNotes(notes.filter((n) => n.paper_id === p.paper_id)).map((n) =>
      `- **${n.pid ?? 'Whole paper'}** (${kindLabel(n.kind).toLowerCase()}): ${n.text.trim().replace(/\n/g, '\n  ') || '(no text)'}` +
      (n.quote ? `\n  > ${n.quote}` : '')).join('\n'));
  return groups.join('\n\n') || 'No notes to export.';
}

/** Expand a selection to whole words of the passage, so a note never starts or ends mid-word. */
export function expandToWords(text: string, selected: string): string {
  const q = selected.replace(/\s+/g, ' ').trim();
  let i = text.indexOf(q);
  if (i < 0) return q;
  let j = i + q.length;
  while (i > 0 && /[\w-]/.test(text[i - 1]) && /\w/.test(text[i])) i--;
  while (j < text.length && /[\w-]/.test(text[j]) && /\w/.test(text[j - 1])) j++;
  return text.slice(i, j);
}

/** Number of paragraph slices on a paper's edge: the highest paragraph number known. */
export function edgeLength(nParagraphs: number, pids: (string | null)[]): number {
  return Math.max(1, nParagraphs, ...pids.filter(Boolean).map((p) => pidNumber(p)));
}
