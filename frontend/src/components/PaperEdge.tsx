// The paper's edge (app v1.8, Sara's redesign): the paper seen from the side, one slice per
// paragraph. Paragraphs retrieved for the current answer are tinted; each note sticks out as a
// coloured flag at its paragraph, like a sticky tab on a printed paper.
import { kindLabel, pidNumber, type Note } from '@/lib/notes';

type Props = { length: number; notes: Note[]; retrieved?: string[]; size?: 'normal' | 'big' | 'tiny';
  activeNote?: string; onFlag?: (n: Note) => void; label?: string };

export default function PaperEdge({ length, notes, retrieved = [], size = 'normal', activeNote, onFlag, label }: Props) {
  const flagged = notes.filter((n) => n.pid);
  const tinted = new Set(retrieved.map((p) => pidNumber(p)));
  const slices = Math.min(length, 400);
  return <div className={`paper-edge edge-${size}`} aria-label={label} role={size === 'tiny' ? 'img' : undefined}>
    <div className="edge-sheet">{Array.from({ length: slices }, (_, i) => <i key={i} className={size !== 'tiny' && tinted.has(Math.floor((i * length) / slices) + 1) ? 'retrieved' : ''}/>)}</div>
    {flagged.map((n) => {
      const same = flagged.filter((m) => m.pid === n.pid);
      const offset = same.indexOf(n) * (size === 'big' ? 12 : size === 'tiny' ? 0 : 5);
      const half = size === 'big' ? 19 : size === 'tiny' ? 5 : 12;
      // a flag near either end stays on the edge instead of sticking out of it
      const style = { left: `clamp(${half}px, calc(${((pidNumber(n.pid) - 0.5) / length) * 100}% + ${offset}px), calc(100% - ${half}px))` };
      return size === 'tiny' || !onFlag
        ? <span key={n.id} className={`edge-flag kind-${n.kind}`} style={style}/>
        : <button key={n.id} type="button" className={`edge-flag kind-${n.kind} ${activeNote === n.id ? 'on' : ''}`} style={style} data-note={n.id}
          aria-label={`${kindLabel(n.kind)} note at ${n.pid}`} title={`${kindLabel(n.kind)} · ${n.pid}${n.text ? ` · ${n.text.slice(0, 80)}` : ''}`} onClick={() => onFlag(n)}><span>{n.pid}</span></button>;
    })}
    {size !== 'tiny' && <div className="edge-ends"><span>P1</span><span>{size === 'big' ? 'Each flag is one of your notes' : ''}</span><span>P{length}</span></div>}
  </div>;
}
