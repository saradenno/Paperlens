// Original-PDF reader for uploaded papers (app v1.6). Shows the page of a retrieved passage in the
// PDF the user uploaded, with the passage highlighted where it can be found. The PDF comes from
// this browser (IndexedDB); nothing is sent to the server. Loaded lazily with PDF.js.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, ArrowLeft, ChevronLeft, ChevronRight, FileText, Loader2, Minus, Plus, StickyNote, Upload } from 'lucide-react';
import * as pdfjs from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { acceptable, itemRects, locate, type TextItem } from '@/lib/pdfLocate';
import { fingerprint, loadPdf, savePdf } from '@/lib/pdfStore';
import { KINDS, type NoteKind } from '@/lib/notes';

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

export type ReaderPassage = { pid: string; pages: number[]; text: string };
// app v1.8: context marks a passage shown although the answer reports (or does not rule out)
// missing information; onAddNote adds a note to this passage without leaving the page.
type Props = { paperId: string; title: string; filename: string; pdfSha?: string; pageCount: number; passage: ReaderPassage; onClose: () => void;
  context?: boolean; onAddNote?: (text: string, kind: NoteKind) => void };
type Highlight = { state: 'searching' | 'found' | 'not-found'; rects: { left: number; top: number; width: number; height: number }[] };

export default function PdfReader({ paperId, title, filename, pdfSha, pageCount, passage, onClose, context, onAddNote }: Props) {
  const [doc, setDoc] = useState<pdfjs.PDFDocumentProxy | null>(null);
  const [missing, setMissing] = useState(false);
  const [loadError, setLoadError] = useState('');
  const first = passage.pages[0] ?? 1;
  const [page, setPage] = useState(first);
  const [zoom, setZoom] = useState(1);
  const fileInput = useRef<HTMLInputElement>(null);
  const [noting, setNoting] = useState(false);
  const [noteText, setNoteText] = useState('');
  const [noteKind, setNoteKind] = useState<NoteKind>('useful');
  const passageKey = `${passage.pid}|${passage.pages.join(',')}`;

  // app v1.8: only a different passage moves the reader; a re-render (for example when a dialog
  // opens or a note is saved) keeps the page the reader is on
  useEffect(() => { setPage(passage.pages[0] ?? 1); setNoting(false); }, [passageKey]); // eslint-disable-line react-hooks/exhaustive-deps

  async function openData(data: ArrayBuffer) {
    try {
      const d = await pdfjs.getDocument({ data: new Uint8Array(data.slice(0)) }).promise;
      setDoc(d); setMissing(false); setLoadError('');
    } catch { setLoadError('This PDF could not be opened in the browser.'); }
  }

  useEffect(() => {
    let cancelled = false;
    setDoc(null); setMissing(false); setLoadError('');
    loadPdf(paperId).then((data) => { if (cancelled) return; if (data) openData(data); else setMissing(true); });
    return () => { cancelled = true; };
  }, [paperId]);

  async function chooseAgain(file: File) {
    const data = await file.arrayBuffer();
    if (pdfSha && (await fingerprint(data)) !== pdfSha) { setLoadError('This is not the same PDF that was uploaded. Please choose the original file.'); return; }
    if (!pdfSha) {
      const d = await pdfjs.getDocument({ data: new Uint8Array(data.slice(0)) }).promise.catch(() => null);
      if (!d || d.numPages !== pageCount) { setLoadError('This PDF does not match the uploaded paper (different number of pages).'); return; }
    }
    await savePdf(paperId, data);
    openData(data);
  }

  const onPassagePage = passage.pages.includes(page);
  return <aside className="pdf-reader" aria-label="Original PDF reader" data-testid="pdf-reader">
    <div className="pdf-reader-header"><button className="pdf-back" onClick={onClose}><ArrowLeft size={17}/>Back to passages</button>
      {onAddNote && <button className="outline-button small" type="button" aria-expanded={noting} onClick={() => setNoting(!noting)}><StickyNote size={15}/>Add note</button>}</div>
    {noting && onAddNote && <form className="pdf-note-form" data-testid="pdf-note-form" onSubmit={(e) => { e.preventDefault(); if (!noteText.trim()) return; onAddNote(noteText.trim(), noteKind); setNoteText(''); setNoting(false); }}>
      <label htmlFor="pdf-note-text">Add a note to {passage.pid}</label>
      <textarea id="pdf-note-text" className="slip-text" autoFocus value={noteText} maxLength={2000} onChange={(e) => setNoteText(e.target.value)} placeholder="Write what you think…"/>
      <div className="slip-kinds" role="group" aria-label="Kind of note">{KINDS.map(([k, label]) => <button key={k} type="button" className={`kind-${k}`} aria-pressed={noteKind === k} onClick={() => setNoteKind(k)}>{label}</button>)}</div>
      <p>The PDF stays on this page.</p>
      <div><button className="primary-button" type="submit" disabled={!noteText.trim()}>Save note</button><button className="outline-button" type="button" onClick={() => setNoting(false)}>Cancel</button></div>
    </form>}
    {context && <p className="context-label" data-testid="reader-context">Shown for context; this passage may not support an answer.</p>}
    <div className="pdf-document-title"><FileText size={19}/><div><h2>{title}</h2><span>Your uploaded PDF · {filename} · {pageCount} pages</span></div></div>
    {missing && <div className="pdf-missing" data-testid="pdf-missing">
      <p>The original PDF is not in this browser (for example after clearing it, or on another device). Choose the same file again to see this passage in it.</p>
      <input ref={fileInput} type="file" accept="application/pdf,.pdf" className="visually-hidden" aria-label="Choose the same PDF again" onChange={(e) => { const f = e.target.files?.[0]; if (f) chooseAgain(f); }}/>
      <button className="primary-button" type="button" onClick={() => fileInput.current?.click()}><Upload size={14}/>Choose the PDF</button>
    </div>}
    {loadError && <p className="warning pdf-error" role="alert"><AlertTriangle size={13}/>{loadError}</p>}
    {doc && <>
      <div className="pdf-reader-toolbar">
        <div><button className="pdf-icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={18}/></button>
          <span aria-live="polite">Page {page} of {doc.numPages}</span>
          <button className="pdf-icon" aria-label="Next page" disabled={page >= doc.numPages} onClick={() => setPage(page + 1)}><ChevronRight size={18}/></button></div>
        <div><button className="pdf-icon" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(Math.max(1, zoom - 0.25))}><Minus size={17}/></button>
          <span>{Math.round(zoom * 100)}%</span>
          <button className="pdf-icon" aria-label="Zoom in" disabled={zoom >= 2.5} onClick={() => setZoom(Math.min(2.5, zoom + 0.25))}><Plus size={17}/></button>
          <button className="pdf-fit" onClick={() => setZoom(1)}>Fit width</button></div>
      </div>
      <PdfPage doc={doc} page={page} zoom={zoom} passage={passage} onPassagePage={onPassagePage} onReturn={() => setPage(first)}/>
    </>}
    {!doc && !missing && !loadError && <p className="pdf-load-status" role="status"><Loader2 size={14} className="spin"/>Opening your PDF…</p>}
    <div className="pdf-reader-footer"><span>The highlight shows where this passage was found in your PDF. Check the surrounding text too.</span></div>
  </aside>;
}

function PdfPage({ doc, page, zoom, passage, onPassagePage, onReturn }: { doc: pdfjs.PDFDocumentProxy; page: number; zoom: number; passage: ReaderPassage; onPassagePage: boolean; onReturn: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const mark = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(560);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hl, setHl] = useState<Highlight>({ state: 'searching', rects: [] });

  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver((e) => { const w = e[0]?.contentRect.width; if (w) setWidth(Math.max(240, w - 32)); });
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;
    let task: pdfjs.RenderTask | undefined;
    (async () => {
      const p = await doc.getPage(page);
      if (cancelled || !canvas.current) return;
      const base = p.getViewport({ scale: 1 });
      const vp = p.getViewport({ scale: (width * zoom) / base.width });
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const c = canvas.current;
      c.width = Math.floor(vp.width * ratio); c.height = Math.floor(vp.height * ratio);
      c.style.width = `${vp.width}px`; c.style.height = `${vp.height}px`;
      setSize({ w: vp.width, h: vp.height });
      task = p.render({ canvas: c, viewport: vp, transform: [ratio, 0, 0, ratio, 0, 0] });
      await task.promise.catch(() => undefined);
      if (cancelled) return;
      if (!passage.pages.includes(page)) { setHl({ state: 'not-found', rects: [] }); return; }
      const items = (await p.getTextContent()).items.filter((i) => 'str' in i) as unknown as TextItem[];
      const loc = locate(passage.text, items);
      if (!acceptable(loc, passage.pages.length > 1)) { setHl({ state: 'not-found', rects: [] }); return; }
      const rects = itemRects(items, loc!.items).map((r) => {
        const [x1, y1] = vp.convertToViewportPoint(r[0], r[1]);
        const [x2, y2] = vp.convertToViewportPoint(r[2], r[3]);
        return { left: Math.min(x1, x2) - 2, top: Math.min(y1, y2) - 1, width: Math.abs(x2 - x1) + 4, height: Math.abs(y2 - y1) + 2 };
      });
      setHl({ state: 'found', rects });
    })();
    return () => { cancelled = true; task?.cancel(); };
  }, [doc, page, width, zoom, passage.pid, passage.text, passage.pages.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (hl.state === 'found' && mark.current && box.current) {
      box.current.scrollTop = Math.max(0, mark.current.offsetTop - box.current.clientHeight / 4);
    }
  }, [hl]);

  const other = passage.pages.filter((x) => x !== page);
  return <>
    <div className="pdf-selection-note" data-testid="pdf-note" data-highlight={hl.state} data-page={page}>
      <span className="pdf-highlight-key"/>
      {!onPassagePage ? <>{passage.pid} is on {passage.pages.length > 1 ? 'pages' : 'page'} {passage.pages.join(' and ')}<button onClick={onReturn}>Return to passage</button></>
        : hl.state === 'found' ? <>Highlighted: {passage.pid}{other.length ? ` (continues on page ${other.join(', ')})` : ''}</>
        : hl.state === 'searching' ? <>Finding {passage.pid} on this page…</>
        : <>{passage.pid} is on this page, but PaperLens could not find its exact text to highlight (tables, formulas and figure text often differ after extraction).</>}
    </div>
    <div className="pdf-page-scroll" ref={box}>
      <div className="pdf-page-sheet" style={{ width: size.w || undefined, height: size.h || undefined }}>
        <canvas ref={canvas} aria-label={`Page ${page} of your PDF`}/>
        {hl.rects.map((r, i) => <div key={i} ref={i === 0 ? mark : undefined} className="pdf-passage-highlight" data-testid="pdf-highlight" style={{ left: r.left, top: r.top, width: r.width, height: r.height }}/>)}
      </div>
    </div>
  </>;
}
