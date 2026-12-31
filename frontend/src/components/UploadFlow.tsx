// Uploading a PDF (app v1.8, Sara's redesign). No space is needed first. While the paper is read,
// a magnifying lens moves over a page and the paragraphs PaperLens found drop into the paper's edge.
// The screen follows the real steps only: sending the file (the browser knows when it has arrived),
// the server reading it (no count is invented while it works), the paragraphs the server returned,
// and saving them in this browser. A PDF over the page limit gets a choice of which pages to read;
// scans, damaged files and dropped connections each get their own explanation.
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Check, FileUp, Loader2, Search } from 'lucide-react';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { api, ApiError, type UploadHandle, type UploadResult } from '@/lib/api';
import { countPages } from '@/lib/pdfPages';

export type StoredUpload = { paperId: string; title: string; paragraphs: number; part: string; spaceName: string };
type Fail = { kind: string; name: string; message?: string };
type Phase = 'choose' | 'counting' | 'range' | 'loading' | 'failed' | 'ready';

type Props = {
  open: boolean; setOpen: (open: boolean) => void; openToken: number;
  code: string; maxPages: number; maxMb: number;
  /** Where the paper goes, e.g. "My papers"; isNew: that space will be made for it. */
  target: { name: string; isNew: boolean };
  store: (r: UploadResult, file: File, data: ArrayBuffer, pdfPages: number | null) => Promise<StoredUpload>;
  onAsk: (paperId: string, question: string) => void;
  onSpace: () => void;
  toast: (message: string, action?: { label: string; run: () => void }) => void;
};

const TIPS = 'Every paragraph gets its own number, like P12. That is how you find it again. Answers come only from these paragraphs. Something missing? PaperLens tells you. And the edge below is where your notes will stick out.';
const STAGES = ['Sending your PDF', 'Reading your paper', 'Numbering the paragraphs', 'Making it searchable'];

const FAIL: Record<string, [string, string]> = {
  scan: ['PaperLens can’t find any text in this PDF', 'It looks like a scan: photos of pages instead of real text. If you can select words when you open the PDF yourself, try again. If not, download the version from the publisher, or run text recognition (OCR) on the file first.'],
  lost: ['The connection dropped while sending your PDF', 'Nothing is wrong with your paper. Check your internet connection and try again. You don’t have to choose the file again.'],
  broken: ['This PDF can’t be opened', 'It may be damaged or protected with a password. Open it yourself, save it as a new PDF without a password, and upload that one.'],
  type: ['This file is not a PDF', 'PaperLens reads PDF files only. In Word or Google Docs you can save your document as a PDF first.'],
  too_large: ['This PDF is too large', 'PaperLens reads PDFs up to {mb} MB. Try a version of the paper without large images, or save it again with smaller images.'],
  full: ['This browser has no room for another paper', 'Remove an uploaded paper from one of your spaces, then try again.'],
  other: ['PaperLens could not read this PDF', 'Please try another file.'],
};

const Lens = () => <svg viewBox="0 0 190 190" aria-hidden="true"><path d="M104 104 158 158" stroke="var(--lens-handle)" strokeWidth="17" strokeLinecap="round"/><path d="M112 112 154 154" stroke="var(--lens-shine)" strokeWidth="5" strokeLinecap="round"/><circle cx="60" cy="60" r="56" fill="none" stroke="var(--lens-handle)" strokeWidth="8"/><path d="M26 48a37 37 0 0 1 24-23" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" opacity=".85"/></svg>;
const lineBlock = (i: number) => <div className="scene-block" key={i}>{[100, 96, 99, 50 + ((i * 37) % 40)].map((w, j) => <i key={j} style={{ width: `${w}%` }}/>)}</div>;

export default function UploadFlow({ open, setOpen, openToken, code, maxPages, maxMb, target, store, onAsk, onSpace, toast }: Props) {
  const [phase, setPhase] = useState<Phase>('choose');
  const [file, setFile] = useState<File | null>(null);
  const [pages, setPages] = useState<number | null>(null);
  const [from, setFrom] = useState(1);
  const [stage, setStage] = useState(0);
  const [found, setFound] = useState(0);
  const [question, setQuestion] = useState('');
  const [fail, setFail] = useState<Fail | null>(null);
  const [done, setDone] = useState<StoredUpload | null>(null);
  const [over, setOver] = useState(false);
  const handle = useRef<UploadHandle | null>(null);
  const data = useRef<ArrayBuffer | null>(null);
  const openRef = useRef(open);
  const questionRef = useRef('');
  const input = useRef<HTMLInputElement>(null);
  openRef.current = open;
  questionRef.current = question;
  const busy = phase === 'loading' || phase === 'counting';

  // a new "Upload a PDF" starts again, unless a paper is still being read
  useEffect(() => { if (openToken && !busy) reset(); }, [openToken]); // eslint-disable-line react-hooks/exhaustive-deps

  function reset() { setPhase('choose'); setFile(null); setPages(null); setFrom(1); setFail(null); setDone(null); setQuestion(''); setFound(0); setStage(0); data.current = null; }

  function failed(f: Fail) {
    handle.current = null; setFail(f); setPhase('failed');
    if (!openRef.current) toast(`${f.name} was not added.`, { label: 'See why', run: () => setOpen(true) });
  }

  async function take(f: File) {
    setFile(f); setFail(null);
    if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') return failed({ kind: 'type', name: f.name });
    if (f.size > maxMb * 1024 * 1024) return failed({ kind: 'too_large', name: f.name });
    setPhase('counting');
    const buf = await f.arrayBuffer();
    data.current = buf;
    let n: number | null = null;
    try { n = await countPages(buf); }
    catch (e) {
      // a damaged or password-protected PDF; if PDF.js itself could not load, let the server decide
      if (!(e instanceof Error && /dynamically imported module|Failed to fetch|Loading chunk/i.test(e.message))) return failed({ kind: 'broken', name: f.name });
    }
    setPages(n);
    if (n !== null && n > maxPages) { setFrom(1); setPhase('range'); return; }
    send(f, buf, n, undefined);
  }

  function send(f: File, buf: ArrayBuffer, n: number | null, firstPage: number | undefined) {
    setPhase('loading'); setStage(0); setFound(0); setFail(null);
    const h = api.upload(code, f, { firstPage, onSent: () => setStage(1) });
    handle.current = h;
    h.promise.then(async (r) => {
      if (handle.current !== h) return;
      setStage(2);
      // the paragraphs arrive together; they drop into the edge as fast as the eye can follow (at most 1.5 s)
      const total = r.passages.length;
      if (openRef.current && total && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        const step = Math.max(1, Math.ceil(total / 40));
        for (let i = step; i < total; i += step) { setFound(i); await new Promise((ok) => setTimeout(ok, 35)); if (handle.current !== h) return; }
      }
      setFound(total); setStage(3);
      const stored = await store(r, f, buf, n).catch((e: Error) => { failed({ kind: e.message === 'full' ? 'full' : 'other', name: f.name, message: e.message }); return null; });
      if (!stored || handle.current !== h) return;
      handle.current = null; setDone(stored); setPhase('ready');
      if (!openRef.current) toast(`${stored.title} is ready.`, { label: 'Ask a question', run: () => onAsk(stored.paperId, questionRef.current.trim()) });
    }).catch((e: ApiError) => {
      if (handle.current !== h || e.kind === 'cancelled') return;
      failed({ kind: FAIL[e.kind] ? e.kind : 'other', name: f.name, message: e.message });
    });
  }

  function cancel() { const h = handle.current; handle.current = null; h?.abort(); reset(); setOpen(false); toast('Upload cancelled.'); }

  const name = (file?.name ?? '').replace(/\.pdf$/i, '');
  const title = phase === 'choose' ? 'Upload a PDF' : phase === 'range' ? `This paper has ${pages} pages. PaperLens reads up to ${maxPages}.`
    : phase === 'failed' && fail ? FAIL[fail.kind][0] : phase === 'ready' && done ? done.title : name || 'Upload a PDF';

  return <>
    <Dialog open={open} onOpenChange={(o) => setOpen(o)}>
      <DialogContent className={`demo-dialog upload-dialog ${phase === 'choose' ? '' : 'upload-wide'}`} data-testid="upload-dialog">
        <DialogTitle className={phase === 'range' || phase === 'failed' ? 'wrap' : ''}>{title}</DialogTitle>
        <DialogDescription className={phase === 'choose' ? '' : 'upload-filename'}>
          {phase === 'choose' ? <>{target.isNew ? <>It goes into a new space called <b>{target.name}</b>. You can rename it later.</> : <>It goes into <b>{target.name}</b>.</>}</>
            : phase === 'ready' ? `Your paper is in ${done?.spaceName ?? target.name}.` : file?.name}
        </DialogDescription>

        {phase === 'choose' && <>
          <div className={`upload-zone ${over ? 'over' : ''}`} data-testid="upload-zone" onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) take(f); }}>
            <FileUp size={30}/><b>Drop a PDF here</b>
            <span>Up to {maxPages} pages and {maxMb} MB. Is yours longer? You can choose which {maxPages} pages to read.</span>
            <input ref={input} type="file" accept="application/pdf,.pdf" className="visually-hidden" aria-label="Choose a PDF to upload" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) take(f); }}/>
            <button type="button" className="primary-button" onClick={() => input.current?.click()}>Choose a file</button>
          </div>
          <p className="upload-note">Uploads are meant for scientific papers. Your PDF is read on the PaperLens server and not stored there; the text and a copy of the PDF stay in this browser. Text-based PDFs work best: scanned pages cannot be read.</p>
        </>}

        {phase === 'counting' && <p className="loading-line" role="status"><Loader2 size={15} className="spin"/>Counting the pages…</p>}

        {phase === 'range' && pages && file && data.current && <PageWindow pages={pages} max={maxPages} from={from} setFrom={setFrom}
          onRead={() => send(file, data.current!, pages, from)} onAnother={reset}/>}

        {phase === 'loading' && <>
          <ReadingScene stage={stage} found={found}/>
          <div className="upload-question"><label htmlFor="upload-question">What do you want to find out first?</label>
            <input id="upload-question" type="text" autoComplete="off" maxLength={600} placeholder="Your question will be ready when the paper is" value={question} onChange={(e) => setQuestion(e.target.value)}/></div>
          <div className="upload-actions"><button type="button" className="primary-button" onClick={() => setOpen(false)}>Keep working while it loads</button>
            <button type="button" className="outline-button" onClick={cancel}>Cancel upload</button><span>Move the lens to see what’s hidden</span></div>
        </>}

        {phase === 'failed' && fail && <>
          <StillScene kind={fail.kind}/>
          <p className="upload-why">{FAIL[fail.kind][1].replace('{mb}', String(maxMb))}{fail.kind === 'other' && fail.message ? ` (${fail.message})` : ''}</p>
          {question && <p className="upload-why">Your question is kept: <b>{question}</b></p>}
          <div className="upload-actions">
            {fail.kind === 'lost' && file && data.current && <button type="button" className="primary-button" onClick={() => send(file, data.current!, pages, pages && pages > maxPages ? from : undefined)}>Try again</button>}
            <button type="button" className={fail.kind === 'lost' ? 'outline-button' : 'primary-button'} onClick={() => { const q = question; reset(); setQuestion(q); }}>Choose another file</button>
            <button type="button" className="outline-button" onClick={() => setOpen(false)}>Close</button></div>
        </>}

        {phase === 'ready' && done && <>
          <div className="upload-scene" aria-hidden="true"><div className="ready-edge"><span className="ready-tab"><Check size={16}/>Ready</span><div className="built-edge full">{Array.from({ length: Math.min(done.paragraphs, 160) }, (_, i) => <i key={i}/>)}</div></div>
            <div className="scene-status"><span role="status">All {done.paragraphs} paragraphs are searchable{done.part ? `, from ${done.part}` : ''}</span></div></div>
          <p className="upload-why">{question.trim() ? <>Your question is waiting: <b>{question.trim()}</b></> : <>Your paper is in {done.spaceName}.</>}</p>
          <div className="upload-actions"><button type="button" className="primary-button" autoFocus onClick={() => { setOpen(false); onAsk(done.paperId, question.trim()); }}>Ask a question about this paper</button>
            <button type="button" className="outline-button" onClick={() => { setOpen(false); onSpace(); }}>Back to {done.spaceName}</button></div>
        </>}
      </DialogContent>
    </Dialog>
    {!open && phase === 'loading' && <button type="button" className="upload-pill-float" data-testid="upload-progress-pill" onClick={() => setOpen(true)}>
      <Search size={18} className="look"/><span>{stage === 2 || stage === 3 ? `Reading: ${found} paragraphs found` : STAGES[stage]}</span></button>}
  </>;
}

/** The page being read: grey lines, a lens that moves over them and shows the tips underneath. */
function ReadingScene({ stage, found }: { stage: number; found: number }) {
  const sheet = useRef<HTMLDivElement>(null);
  const lens = useRef<HTMLDivElement>(null);
  const under = useRef<HTMLDivElement>(null);
  const hand = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => {
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let raf = 0, x = 90, y = 60; const t0 = performance.now();
    const loop = () => {
      const w = sheet.current?.clientWidth ?? 400, now = performance.now();
      const ph = ((now - t0) % 2240) / 2240, tri = ph < 0.5 ? ph * 2 : 2 - ph * 2, e = tri * tri * (3 - 2 * tri);
      const tx = hand.current ? hand.current.x : calm ? w / 2 : 50 + (w - 100) * e;
      const ty = hand.current ? hand.current.y : calm ? 70 : 62 + Math.sin(now / 700) * 12;
      const k = hand.current ? 0.4 : 0.16; x += (tx - x) * k; y += (ty - y) * k;
      if (lens.current) lens.current.style.transform = `translate(${x}px, ${y}px)`;
      if (under.current) under.current.style.clipPath = `circle(53px at ${x}px ${y}px)`;
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);
  const move = (e: React.PointerEvent) => { const b = sheet.current!.getBoundingClientRect(); hand.current = { x: e.clientX - b.left, y: e.clientY - b.top }; };
  return <div className="upload-scene">
    <div className="scene-sheet" ref={sheet} onPointerMove={move} onPointerDown={move} onPointerLeave={() => { hand.current = null; }}>
      <div className="scene-clip">{Array.from({ length: 6 }, (_, i) => lineBlock(i))}</div>
      <div className="scene-under" ref={under} aria-hidden="true">{TIPS}</div>
      <div className="scene-lens" ref={lens} aria-hidden="true"><Lens/></div>
    </div>
    <div className={`built-edge ${stage === 3 ? 'searching' : ''}`} aria-hidden="true">{Array.from({ length: Math.min(found, 160) }, (_, i) => <i key={i} style={{ '--i': i } as CSSProperties}/>)}</div>
    <div className="scene-status"><span role="status">{STAGES[stage]}{stage === 1 ? '. Long papers can take up to a minute.' : ''}</span><span>{found ? `${found} paragraph${found === 1 ? '' : 's'} found` : ''}</span></div>
  </div>;
}

function StillScene({ kind }: { kind: string }) {
  const sign = kind === 'scan' ? '?' : kind === 'lost' ? '…' : '!';
  return <div className="upload-scene" aria-hidden="true"><div className="scene-sheet still">
    <div className="scene-clip">{kind === 'scan' ? <div className="scene-photo">{Array.from({ length: 9 }, (_, i) => <i key={i}/>)}</div> : Array.from({ length: 4 }, (_, i) => lineBlock(i))}</div>
    <div className={`scene-lens ${kind === 'scan' ? 'look' : ''}`} data-sign={sign}><Lens/></div></div>
    <div className={`built-edge ${kind === 'lost' ? 'cut' : ''}`}>{kind === 'lost' ? Array.from({ length: 9 }, (_, i) => <i key={i}/>) : null}</div></div>;
}

/** A frame of `max` pages that slides over a longer paper; grab it anywhere or use the arrow keys. */
function PageWindow({ pages, max, from, setFrom, onRead, onAnother }: { pages: number; max: number; from: number; setFrom: (n: number) => void; onRead: () => void; onAnother: () => void }) {
  const slices = Math.min(pages, 110);
  const to = from + max - 1;
  const span = (a: number, b: number) => (a === b ? `page ${a}` : `pages ${a} to ${b}`);
  const left = [from > 1 && span(1, from - 1), to < pages && span(to + 1, pages)].filter(Boolean).join(' and ');
  const drag = useRef<{ x: number; v: number; w: number } | null>(null);
  const clamp = (v: number) => Math.max(1, Math.min(pages - max + 1, Math.round(v)));
  return <>
    <div className="upload-scene"><div className="page-window">
      <div className="page-book">{Array.from({ length: slices }, (_, i) => { const g = ((i + 0.5) / slices) * pages; return <i key={i} className={g > from - 1 && g < to ? 'in' : ''}/>; })}</div>
      <div className="page-frame" style={{ left: `${((from - 1) / pages) * 100}%`, width: `${(max / pages) * 100}%` }}><b>Pages {from} to {to}</b></div>
      <input type="range" min={1} max={pages - max + 1} value={from} aria-label="First page to read" aria-valuetext={`Pages ${from} to ${to}`}
        onChange={(e) => setFrom(Number(e.target.value))}
        onPointerDown={(e) => { e.preventDefault(); const el = e.currentTarget; el.focus(); el.setPointerCapture(e.pointerId); const w = el.clientWidth / pages; const at = e.nativeEvent.offsetX / w;
          let v = from; if (at < from - 1 || at > from - 1 + max) { v = clamp(at - max / 2 + 1); setFrom(v); } drag.current = { x: e.clientX, v, w }; }}
        onPointerMove={(e) => { if (drag.current) setFrom(clamp(drag.current.v + (e.clientX - drag.current.x) / drag.current.w)); }}
        onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}/>
    </div><div className="scene-status"><span role="status">{left ? `Left out: ${left}` : ''}</span></div></div>
    <p className="upload-why">Slide the frame over the pages you need. In most papers the main text comes first, and the references and appendices come last.</p>
    <div className="upload-actions small"><button type="button" className="outline-button" aria-pressed={from === 1} onClick={() => setFrom(1)}>First {max} pages</button>
      <button type="button" className="outline-button" aria-pressed={from === pages - max + 1} onClick={() => setFrom(pages - max + 1)}>Last {max} pages</button></div>
    <div className="upload-actions"><button type="button" className="primary-button" onClick={onRead}>Read pages {from} to {to}</button>
      <button type="button" className="outline-button" onClick={onAnother}>Choose another file</button></div>
  </>;
}
