// Notes per paper (app v1.8): the slip for one note, the notes margin beside the passages and the
// "My notes" page with search, filters and Markdown export. Notes are written in Shantell Sans, so
// the reader's own words look different from the tool and from the paper.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Copy, Download, Plus, Search, StickyNote, Trash2, X } from 'lucide-react';
import PaperEdge from '@/components/PaperEdge';
import { edgeLength, filterNotes, KINDS, notesMarkdown, notesOf, type Note, type NoteKind } from '@/lib/notes';

export type NoteActions = {
  change: (id: string, patch: Partial<Note>) => void;
  remove: (id: string) => void;
  /** Go to the passage of a note (or focus a whole-paper note). */
  go: (n: Note) => void;
  setActive: (id: string) => void;
};

function AutoTextarea({ value, onChange, autoFocus }: { value: string; onChange: (v: string) => void; autoFocus?: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { const t = ref.current; if (t) { t.style.height = 'auto'; t.style.height = `${t.scrollHeight}px`; } }, [value]);
  useEffect(() => { if (autoFocus) ref.current?.focus({ preventScroll: true }); }, [autoFocus]);
  return <textarea ref={ref} rows={1} className="slip-text" aria-label="Your note" placeholder="Write what you think…" value={value} onChange={(e) => onChange(e.target.value)}/>;
}

export function NoteSlip({ note, actions, active, autoFocus }: { note: Note; actions: NoteActions; active?: boolean; autoFocus?: boolean }) {
  return <article className={`note-slip kind-${note.kind} ${active ? 'on' : ''}`} data-note={note.id}
    onMouseEnter={() => actions.setActive(note.id)} onFocus={() => actions.setActive(note.id)}>
    <button type="button" className="slip-where" onClick={() => actions.go(note)}>
      <b>{note.pid ?? 'Whole paper'}</b>{note.pid && note.heading ? <span>{note.heading}</span> : null}</button>
    {note.quote && <blockquote>“{note.quote}”</blockquote>}
    <AutoTextarea value={note.text} autoFocus={autoFocus} onChange={(v) => actions.change(note.id, { text: v })}/>
    <div className="slip-kinds" role="group" aria-label="Kind of note">
      {KINDS.map(([k, label]) => <button key={k} type="button" className={`kind-${k}`} aria-pressed={note.kind === k} onClick={() => actions.change(note.id, { kind: k })}>{label}</button>)}
      <button type="button" className="slip-delete" aria-label="Delete note" onClick={() => actions.remove(note.id)}><Trash2 size={15}/></button>
    </div>
  </article>;
}

type PanelProps = { paperId: string; nParagraphs: number; notes: Note[]; retrieved: string[]; actions: NoteActions;
  activeNote: string; focusNote: string; onAddWhole: (text: string) => void; onClose: () => void; onAll: () => void };

/** The notes margin beside the passages, for the paper being read. */
export function NotesPanel({ paperId, nParagraphs, notes, retrieved, actions, activeNote, focusNote, onAddWhole, onClose, onAll }: PanelProps) {
  const [draft, setDraft] = useState('');
  const mine = notesOf(notes, paperId);
  return <aside className="notes-panel" aria-label="My notes" data-testid="notes-panel">
    <header><StickyNote size={18}/><h2>My notes</h2><button type="button" className="notes-close" aria-label="Close notes" onClick={onClose}><X size={18}/></button></header>
    <PaperEdge length={edgeLength(nParagraphs, [...retrieved, ...mine.map((n) => n.pid)])} notes={mine} retrieved={retrieved} activeNote={activeNote} onFlag={actions.go} label="Your notes on the edge of this paper"/>
    <form className="notes-quick" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) { onAddWhole(draft.trim()); setDraft(''); } }}>
      <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Note about the whole paper" aria-label="Write a note about the whole paper" autoComplete="off" maxLength={2000}/>
      <button type="submit" aria-label="Add note" disabled={!draft.trim()}><Plus size={17}/></button>
    </form>
    <div className="notes-slips">{mine.length ? mine.map((n) => <NoteSlip key={n.id} note={n} actions={actions} active={activeNote === n.id} autoFocus={focusNote === n.id}/>)
      : <p className="notes-hint">No notes yet. Select words in a passage, or press “Add note” on a passage.</p>}</div>
    <button type="button" className="subtle-button" onClick={onAll}>All notes and export</button>
    <p className="notes-hint">Saved in this browser as you type. Notes are not sent anywhere.</p>
  </aside>;
}

type PageProps = { notes: Note[]; papers: { paper_id: string; title: string; n_paragraphs: number }[]; actions: NoteActions;
  activeNote: string; spaceLabel?: string; spacePaperIds?: string[]; onAllSpaces: () => void; onOpenPaper: (paperId: string) => void };

/** "My notes": every note, grouped per paper, with search, filters and a Markdown export. */
export function NotesPage({ notes, papers, actions, activeNote, spaceLabel, spacePaperIds, onAllSpaces, onOpenPaper }: PageProps) {
  const [kind, setKind] = useState<NoteKind | 'all'>('all');
  const [search, setSearch] = useState('');
  const [copied, setCopied] = useState(false);
  const shown = filterNotes(notes, kind, search, spacePaperIds);
  // papers of notes whose paper is no longer listed (e.g. an uploaded paper removed later) still show
  const known = useMemo(() => [...papers, ...[...new Set(notes.map((n) => n.paper_id))].filter((id) => !papers.some((p) => p.paper_id === id))
    .map((id) => ({ paper_id: id, title: 'A paper that is no longer in this browser', n_paragraphs: 0 }))], [papers, notes]);
  const md = notesMarkdown(shown, known);
  const groups = known.filter((p) => shown.some((n) => n.paper_id === p.paper_id));
  async function copy() {
    try { await navigator.clipboard.writeText(md); setCopied(true); window.setTimeout(() => setCopied(false), 2500); }
    catch { const pre = document.getElementById('notes-md'); if (pre) window.getSelection()?.selectAllChildren(pre); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([md], { type: 'text/markdown' }));
    const a = document.createElement('a'); a.href = url; a.download = `paperlens-notes-${new Date().toISOString().slice(0, 10)}.md`; a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <section className="notes-page" data-testid="notes-page">
    <div className="page-head"><h1>My notes{spaceLabel ? <> in <span>{spaceLabel}</span></> : null}</h1>
      <p>Everything you marked while reading, per paper, so you can come back to it when you write.</p></div>
    <div className="notes-filters" role="group" aria-label="Filter notes">
      <button type="button" aria-pressed={kind === 'all'} onClick={() => setKind('all')}>All</button>
      {KINDS.map(([k, label]) => <button key={k} type="button" className={`kind-${k}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{label}</button>)}
      {spaceLabel && <button type="button" onClick={onAllSpaces}>Show every space</button>}
    </div>
    <div className="notes-book"><div>
      <label className="search-box"><Search size={18}/><input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search your notes" aria-label="Search your notes"/></label>
      {groups.length ? groups.map((p) => { const own = shown.filter((n) => n.paper_id === p.paper_id); return <section key={p.paper_id} className="notes-group">
        <div className="notes-group-head"><h2>{p.title}</h2>{p.n_paragraphs > 0 && <button type="button" className="outline-button" onClick={() => onOpenPaper(p.paper_id)}>Open paper</button>}</div>
        <PaperEdge size="big" length={edgeLength(p.n_paragraphs, own.map((n) => n.pid))} notes={own} activeNote={activeNote} onFlag={(n) => { document.querySelector(`.notes-page [data-note="${n.id}"].note-slip`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }); actions.setActive(n.id); }}/>
        <div className="notes-slips">{notesOf(own, p.paper_id).map((n) => <NoteSlip key={n.id} note={n} actions={actions} active={activeNote === n.id}/>)}</div>
      </section>; })
        : <p className="notes-hint notes-empty">{notes.length ? 'No notes match. Clear the search or choose All.' : 'No notes yet. Open a paper, select words in a passage and choose Useful, Doubt or Idea.'}</p>}
    </div>
    <aside className="notes-export"><h2>Export notes</h2><p>Markdown, grouped per paper, with paragraph IDs. It contains the notes shown on this page.</p>
      <pre id="notes-md" tabIndex={0}>{md}</pre>
      <div><button type="button" className="primary-button" onClick={copy}>{copied ? <Check size={15}/> : <Copy size={15}/>}{copied ? 'Copied' : 'Copy Markdown'}</button>
        <button type="button" className="outline-button" onClick={download}><Download size={15}/>Download .md</button></div>
      <p className="notes-hint">Your notes are kept only in this browser. They are not part of the research records export.</p>
    </aside></div>
  </section>;
}
