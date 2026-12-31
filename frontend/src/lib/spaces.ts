// Subject spaces (app v1.3): an interface-only way to group papers by subject. Each question is
// still about one selected paper, so answering works exactly as before. Spaces live in this
// browser with the other records and are part of the export. '' means "All PeerQA papers".
import type { Paper } from './api';
import type { Entry } from './records';

export type Space = { id: string; name: string; description: string; paper_ids: string[]; created_utc: string };

export const ALL = '';
export const MAX_NAME = 60;

function newId(): string {
  try { return `space-${crypto.randomUUID().slice(0, 8)}`; } catch { return `space-${Date.now().toString(36)}`; }
}

export function createSpace(name: string, description: string): Space {
  return { id: newId(), name: name.trim().slice(0, MAX_NAME), description: description.trim().slice(0, 300), paper_ids: [], created_utc: new Date().toISOString() };
}

/** Papers a question can be asked about in this space, in library order. Unknown ids are ignored. */
export function papersIn(spaceId: string, spaces: Space[], papers: Paper[]): Paper[] {
  if (spaceId === ALL) return papers;
  const space = spaces.find((s) => s.id === spaceId);
  if (!space) return [];
  return space.paper_ids.map((id) => papers.find((p) => p.paper_id === id)).filter((p): p is Paper => Boolean(p));
}

/** Questions belong to one paper in one space; questions from before spaces belong to "All PeerQA papers". */
export function entriesIn(entries: Entry[], spaceId: string, paperId: string): Entry[] {
  return entries.filter((e) => e.paper_id === paperId && (e.space_id ?? ALL) === spaceId);
}

export function addPaper(spaces: Space[], spaceId: string, paperId: string): Space[] {
  return spaces.map((s) => (s.id === spaceId && !s.paper_ids.includes(paperId) ? { ...s, paper_ids: [...s.paper_ids, paperId] } : s));
}

export function removePaper(spaces: Space[], spaceId: string, paperId: string): Space[] {
  return spaces.map((s) => (s.id === spaceId ? { ...s, paper_ids: s.paper_ids.filter((id) => id !== paperId) } : s));
}

export function renameSpace(spaces: Space[], spaceId: string, name: string): Space[] {
  const n = name.trim().slice(0, MAX_NAME);
  return n ? spaces.map((s) => (s.id === spaceId ? { ...s, name: n } : s)) : spaces;
}

/** App v1.8: the space for uploads when the reader has none of their own yet. */
export const DEFAULT_SPACE_NAME = 'My papers';

export function spaceName(spaceId: string | undefined, spaces: Space[]): string {
  if (!spaceId) return 'All research papers';
  return spaces.find((s) => s.id === spaceId)?.name ?? 'Deleted space';
}
