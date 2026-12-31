// The text of a retrieved passage (app v1.8): the closest matching sentence on a yellow fill,
// labelled as automatic, and the reader's own marks underlined in the colour of their note.
import type { ReactNode } from 'react';
import { passagePieces } from '@/lib/highlight';
import type { Note } from '@/lib/notes';

export const AUTO_LABEL = 'Closest matching sentence (automatic; check the whole passage)';

type Props = { pid: string; text: string; auto: { start: number; end: number }[]; notes: Note[]; activeNote: string;
  onMark: (n: Note) => void };

export default function PassageText({ pid, text, auto, notes, activeNote, onMark }: Props) {
  const pieces = passagePieces(text, auto, notes.filter((n) => n.quote).map((n) => ({ id: n.id, quote: n.quote })));
  // consecutive pieces inside one automatic sentence are grouped under its label
  const blocks: { auto: boolean; items: ReactNode[] }[] = [];
  pieces.forEach((p, i) => {
    const note = p.notes.length ? notes.find((n) => n.id === p.notes[0]) : undefined;
    const node = note
      ? <span key={i} className={`note-mark kind-${note.kind} ${p.notes.includes(activeNote) ? 'on' : ''}`} data-note={note.id} role="button" tabIndex={0}
          title="Your note: click to open it" onClick={() => { if (!window.getSelection()?.toString()) onMark(note); }}
          onKeyDown={(e) => { if (e.key === 'Enter') onMark(note); }}>{p.text}</span>
      : <span key={i}>{p.text}</span>;
    const last = blocks[blocks.length - 1];
    if (last && last.auto === p.auto && !(p.auto && p.autoStart)) last.items.push(node);
    else blocks.push({ auto: p.auto, items: [node] });
  });
  const out = blocks.map((b, i) => b.auto
    ? <span key={i} className="auto-sentence" data-testid="auto-sentence"><small>{AUTO_LABEL}</small>{b.items}</span>
    : <span key={i}>{b.items}</span>);
  return <p className="passage-text" data-pid={pid}>{out}</p>;
}
