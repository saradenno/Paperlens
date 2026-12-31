import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronRight, CircleHelp, Columns2, Copy, Download, FileText, FlaskConical, FolderOpen, History, Info, KeyRound, Leaf, Library, Loader2, MessageSquare, PenLine, Plus, Search, Settings2, ShieldCheck, Sparkles, StickyNote, ThumbsDown, ThumbsUp, Upload, X } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { answerParts, citationIds, orderedPassages, pdfViewAllowed, readableMath, unknownCitations, waitingText, type Passage } from '@/lib/answer';
import { api, ApiError, type Info as AppInfo, type Paper, type JobStatus, type RunRecord, type UploadResult } from '@/lib/api';
import { exportStore, loadStore, saveStore, type Entry, type Store } from '@/lib/records';
import { ALL, DEFAULT_SPACE_NAME, MAX_NAME, addPaper, createSpace, entriesIn, papersIn, removePaper, renameSpace, spaceName } from '@/lib/spaces';
import { STORAGE_LIMIT, newUploadId, pageLabel, partRead, storeSize, toPaper, unusedUploads, uploadPayload, type UploadedPaper } from '@/lib/uploads';
import { deletePdfs, fingerprint, savePdf } from '@/lib/pdfStore';
import { autoRanges } from '@/lib/highlight';
import { edgeLength, expandToWords, KINDS, kindLabel, loadNotes, makeNote, notesOf, saveNotes, type Note, type NoteKind } from '@/lib/notes';
import { displayTitle } from '@/lib/titles';
import PaperEdge from '@/components/PaperEdge';
import PassageText, { AUTO_LABEL } from '@/components/PassageText';
import { NotesPage, NotesPanel, type NoteActions } from '@/components/Notes';
import UploadFlow, { type StoredUpload } from '@/components/UploadFlow';

// Original-PDF reader for uploaded papers (app v1.6), loaded only when it is first opened.
const PdfReader = lazy(() => import('@/components/PdfReader'));

// app v1.8: more than one problem can be chosen; the last four come from the user tests
// (a dropped condition, a claim credited to the wrong study, stronger wording, no citation).
const CATEGORIES: [string, string][] = [
  ['wrong', 'Wrong'], ['not_supported', 'Not supported by the passages'],
  ['missed_information', 'Missed information'], ['paragraph_not_found', 'The right paragraph was not found'],
  ['missing_condition', 'Missing condition or context (for example what a number refers to)'],
  ['wrong_source', 'Credited to the wrong source'], ['overstated', 'Claim stronger than the passage'], ['no_citation', 'Claim without a citation'],
];
const CODE_KEY = 'paperlens-access-code';
const PEERQA_TIP = 'Papers from the PeerQA research dataset, selected for this prototype’s evaluation.';
const PID_TIP = 'Paragraph IDs follow the paper’s original numbering. Some parts, such as the reference list, are not searched, so IDs can be higher than the number of searched paragraphs.';
type View = 'ask' | 'spaces' | 'space' | 'notes';

function readCode(): string {
  try { return window.sessionStorage.getItem(CODE_KEY) ?? ''; } catch { return ''; }
}
function writeCode(code: string) {
  try { window.sessionStorage.setItem(CODE_KEY, code); } catch { /* memory only */ }
}

/** A small "i" button that explains a term in plain words. */
function Tip({ text }: { text: string }) {
  return <span className="tip"><button type="button" className="tip-button" aria-label={text}><Info size={15}/></button><span className="tip-text" role="tooltip">{text}</span></span>;
}

export default function App() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [waking, setWaking] = useState(true);
  const [code, setCode] = useState(readCode);
  const [codeInput, setCodeInput] = useState('');
  const [papers, setPapers] = useState<Paper[]>([]);
  // app v1.8: no paper is chosen until the reader chooses one
  const [paperId, setPaperId] = useState('');
  const [store, setStore] = useState<Store>(loadStore);
  const [currentId, setCurrentId] = useState('');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState<'' | 'rag' | 'baseline' | 'papers'>('');
  const [error, setError] = useState('');
  const [compare, setCompare] = useState(false);
  const [selectedPassage, setSelectedPassage] = useState('');
  const [modal, setModal] = useState('');
  // inline feedback form: the run it is for, the problems chosen and the comment
  const [feedbackRun, setFeedbackRun] = useState<RunRecord | null>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const [comment, setComment] = useState('');
  const [notice, setNotice] = useState('');
  const [copied, setCopied] = useState(false);
  const [waiting, setWaiting] = useState<JobStatus | null>(null);
  // where the reader is: a paper ('ask'), all spaces, one space's papers, or their notes
  const [view, setView] = useState<View>('ask');
  const [spaceId, setSpaceId] = useState(ALL);
  const [libraryId, setLibraryId] = useState(ALL);
  const [spaceForm, setSpaceForm] = useState({ name: '', description: '' });
  const [renameText, setRenameText] = useState('');
  const [paperToAdd, setPaperToAdd] = useState('');
  const [paperSearch, setPaperSearch] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [storageFull, setStorageFull] = useState(false);
  const [readerPid, setReaderPid] = useState('');
  // uploads (app v1.8): the dialog, a token that starts it afresh, and the space it goes into
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadToken, setUploadToken] = useState(0);
  const [uploadTarget, setUploadTarget] = useState<string | null>(null);
  // notes (app v1.8)
  const [notes, setNotes] = useState<Note[]>(loadNotes);
  const [notesOpen, setNotesOpen] = useState(() => window.innerWidth >= 1100);
  const [notesSpace, setNotesSpace] = useState<string | null>(null);
  const [activeNote, setActiveNote] = useState('');
  const [focusNote, setFocusNote] = useState('');
  const [selBar, setSelBar] = useState<{ pid: string; quote: string; left: number; top: number } | null>(null);
  const [thread, setThread] = useState<{ d: string; kind: NoteKind } | null>(null);
  const [toast, setToast] = useState<{ id: number; message: string; action?: { label: string; run: () => void } } | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const storeRef = useRef(store);
  storeRef.current = store;

  useEffect(() => { setStorageFull(!saveStore(store)); }, [store]);
  useEffect(() => { if (!saveNotes(notes)) setStorageFull(true); }, [notes]);
  useEffect(() => { if (!toast) return; const t = window.setTimeout(() => setToast(null), 6500); return () => window.clearTimeout(t); }, [toast]);
  const showToast = useCallback((message: string, action?: { label: string; run: () => void }) => setToast({ id: Date.now(), message, action }), []);

  // Wake the free server and read the data notice before anything else.
  useEffect(() => {
    let stop = false;
    (async () => {
      for (let i = 0; i < 8 && !stop; i++) {
        try { await api.health(); setInfo(await api.info()); setWaking(false); return; }
        catch { await new Promise((r) => setTimeout(r, 8000)); }
      }
      if (!stop) { setWaking(false); setError('The server did not answer. Please reload the page in a minute.'); }
    })();
    return () => { stop = true; };
  }, []);

  useEffect(() => {
    if (!code || waking) return;
    setBusy('papers');
    api.papers(code).then((list) => {
      setPapers(list.map((p) => ({ ...p, title: displayTitle(p.paper_id, p.title) }))); setError('');
    }).catch((e: ApiError) => {
      if (e.status === 401) { setCode(''); writeCode(''); setError('The access code is not correct.'); } else setError(e.message);
    }).finally(() => setBusy(''));
  }, [code, waking]);

  const space = store.spaces.find((x) => x.id === spaceId);
  // PeerQA papers and this browser's uploaded papers; "All research papers" shows PeerQA papers only.
  const allPapers = useMemo(() => [...papers, ...store.uploads.map(toPaper)], [papers, store.uploads]);
  const spacePapers = spaceId === ALL ? papers : papersIn(spaceId, store.spaces, allPapers);
  const uploadFor = (id: string): UploadedPaper | undefined => store.uploads.find((u) => u.paper_id === id);
  // A space can only ask about its own papers; a paper that is not in the space is no longer chosen.
  useEffect(() => {
    if (!papers.length || !paperId) return;
    if (!spacePapers.some((p) => p.paper_id === paperId)) { setPaperId(''); setCurrentId(''); }
  }, [spaceId, spacePapers.map((p) => p.paper_id).join(','), papers.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const paper = spacePapers.find((p) => p.paper_id === paperId);
  const paperUpload = paper?.uploaded ? uploadFor(paper.paper_id) : undefined;
  const paperEntries = entriesIn(store.entries, spaceId, paperId);
  // The chat and the passages always show the same entry. After choosing a paper or "New question"
  // no entry is shown, so no earlier passages remain on screen.
  const entry = currentId === '__new__' ? undefined : (paperEntries.find((e) => e.id === currentId) ?? paperEntries[0]);
  const rag = entry?.rag;
  const retrieved: Passage[] = useMemo(() => rag?.retrieved ?? [], [rag]);
  const answerText = rag?.answer_text ?? '';
  const cited = citationIds(answerText);
  const ordered = useMemo(() => orderedPassages(answerText, retrieved), [answerText, retrieved]);
  const unknown = rag ? unknownCitations(answerText, retrieved) : [];
  const runId = rag?.run_id ?? '';
  const retrievedRef = useRef(retrieved);
  retrievedRef.current = retrieved;
  useEffect(() => { setSelectedPassage(''); setReaderPid(''); setFeedbackRun(null); }, [runId]);
  const paperNotes = useMemo(() => (paper ? notesOf(notes, paper.paper_id) : []), [notes, paper]);

  function updateEntry(id: string, patch: Partial<Entry>) {
    setStore((s) => ({ ...s, entries: s.entries.map((e) => (e.id === id ? { ...e, ...patch } : e)) }));
  }

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy || !paper) return;
    const askedIn = spaceId, askedAbout = paper.paper_id;
    setBusy('rag'); setError(''); setNotice(''); setCompare(false); setCopied(false); setSelectedPassage(''); setReaderPid('');
    try {
      const up = paper.uploaded ? uploadFor(askedAbout) : undefined;
      if (paper.uploaded && !up) throw new Error('This uploaded paper is no longer in this browser. Please upload it again.');
      const record = await api.ask(code, askedAbout, q, 'rag', setWaiting, up ? uploadPayload(up) : undefined);
      const e: Entry = { id: record.run_id, paper_id: askedAbout, ...(askedIn ? { space_id: askedIn } : {}), question: q, rag: record };
      setStore((s) => ({ ...s, entries: [e, ...s.entries] }));
      setCurrentId(e.id); setInput('');
    } catch (err) {
      setError(`Your question was not answered. ${(err as Error).message}`);
    } finally { setBusy(''); setWaiting(null); }
  }

  async function toggleCompare() {
    if (!entry) return;
    if (compare) { setCompare(false); return; }
    setCompare(true);
    if (entry.baseline) return;
    setBusy('baseline'); setError('');
    try {
      const fromUpload = entry.rag?.source === 'upload';
      const up = fromUpload ? uploadFor(entry.paper_id) : undefined;
      if (fromUpload && !up) throw new Error('This uploaded paper is no longer in this browser, so the answer without passages cannot be made.');
      const record = await api.ask(code, entry.paper_id, entry.question, 'baseline', setWaiting, up ? uploadPayload(up) : undefined);
      updateEntry(entry.id, { baseline: record });
    } catch (err) {
      setError((err as Error).message); setCompare(false);
    } finally { setBusy(''); setWaiting(null); }
  }

  async function sendFeedback(run: RunRecord, rating: 'helpful' | 'problem', cats: string[] = [], text = '') {
    try {
      const f = await api.feedback(code, run.run_id, rating, cats.length ? cats.join(',') : null, text || null);
      setStore((s) => ({ ...s, feedback: [...s.feedback.filter((x) => x.run_id !== run.run_id), f] }));
      const kind = run.mode === 'rag' ? 'the answer with passages' : 'the answer without passages';
      setNotice(rating === 'helpful' ? `Thank you. “Helpful” is saved for ${kind}.`
        : `Thank you. Your problem report${cats.length ? ` (${cats.length} ${cats.length === 1 ? 'problem' : 'problems'})` : ''} is saved for ${kind}.`);
    } catch (err) { setError((err as Error).message); }
    setFeedbackRun(null); setComment(''); setCategories([]);
  }

  /** Stores an uploaded paper in this browser (called by the upload flow when the server has read it). */
  async function storeUpload(r: UploadResult, file: File, data: ArrayBuffer, pdfPages: number | null): Promise<StoredUpload> {
    const u: UploadedPaper = { paper_id: newUploadId(), title: r.title, filename: file.name, pages: r.pages,
      extraction_version: r.extraction_version, uploaded_utc: new Date().toISOString(), passages: r.passages,
      pdf_sha256: await fingerprint(data), first_page: r.first_page ?? 1, pdf_pages: pdfPages ?? r.pages };
    const current = storeRef.current;
    const made = uploadTarget && current.spaces.some((s) => s.id === uploadTarget) ? null : createSpace(DEFAULT_SPACE_NAME, '');
    const target = made ? made.id : uploadTarget!;
    const withSpace = (spaces: Store['spaces']) => addPaper(made && !spaces.some((s) => s.id === made.id) ? [...spaces, made] : spaces, target, u.paper_id);
    if (storeSize({ ...current, uploads: [...current.uploads, u], spaces: withSpace(current.spaces) }) > STORAGE_LIMIT) throw new Error('full');
    // A copy of the PDF stays in this browser so passages can be shown in it (never on the server).
    await savePdf(u.paper_id, data);
    setStore((st) => ({ ...st, uploads: [...st.uploads, u], spaces: withSpace(st.spaces) }));
    setUploadTarget(target);
    return { paperId: u.paper_id, title: u.title, paragraphs: u.passages.length, part: partRead(u), spaceName: made ? made.name : spaceName(target, current.spaces) };
  }

  function openUpload() {
    // the paper goes into the space being looked at, else the reader's first space, else a new "My papers"
    const here = view === 'space' && libraryId !== ALL ? libraryId : spaceId !== ALL ? spaceId : store.spaces[0]?.id ?? null;
    setUploadTarget(here); setUploadToken((t) => t + 1); setUploadOpen(true);
  }

  /** Removes a paper from a space; an uploaded paper no space uses any more is removed from this browser. */
  function removeFromSpace(spaceToChange: string, id: string) {
    setStore((st) => {
      const next = { ...st, spaces: removePaper(st.spaces, spaceToChange, id) };
      const unused = unusedUploads(next);
      if (unused.length) void deletePdfs(unused);
      return { ...next, uploads: next.uploads.filter((u) => !unused.includes(u.paper_id)) };
    });
  }

  function openSpace(id: string) {
    setSpaceId(id); setCurrentId(''); setCompare(false); setNotice(''); setError(''); setModal(''); setConfirmDelete(false); setView('ask');
  }

  /** Opens a paper to ask about, in a space that contains it. */
  function openPaper(id: string, inSpace?: string, question = '') {
    const sp = inSpace ?? store.spaces.find((s) => s.id === spaceId && s.paper_ids.includes(id))?.id
      ?? (papers.some((p) => p.paper_id === id) ? ALL : store.spaces.find((s) => s.paper_ids.includes(id))?.id ?? ALL);
    openSpace(sp); setPaperId(id); setPaperSearch(''); setInput(question);
    window.setTimeout(() => composer.current?.focus(), 50);
  }

  function openLibrary(id: string) {
    setLibraryId(id); setPaperToAdd(''); setConfirmDelete(false); setPaperSearch(''); setView('space'); setModal('');
  }

  function submitSpace() {
    const name = spaceForm.name.trim();
    if (!name) return;
    const created = createSpace(name, spaceForm.description);
    setStore((st) => ({ ...st, spaces: [...st.spaces, created] }));
    setSpaceForm({ name: '', description: '' });
    openLibrary(created.id);
  }

  function deleteSpace(id: string) {
    // The space goes; its questions stay in the records (shown as "Deleted space"), so nothing is lost before export.
    setStore((st) => {
      const next = { ...st, spaces: st.spaces.filter((x) => x.id !== id) };
      const unused = unusedUploads(next);
      if (unused.length) void deletePdfs(unused);
      return { ...next, uploads: next.uploads.filter((u) => !unused.includes(u.paper_id)) };
    });
    if (spaceId === id) setSpaceId(ALL);
    setView('spaces'); setConfirmDelete(false);
  }

  function flashPassage(id: string) {
    setSelectedPassage(id);
    window.setTimeout(() => {
      const el = document.getElementById(`passage-${id}`);
      (el?.querySelector('.auto-sentence') ?? el)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
  }

  function jump(id: string) {
    if (!rag || !retrieved.some((p) => p.pid === id)) return;
    setReaderPid('');
    flashPassage(id);
  }

  // ---------- notes ----------
  function addNote(fields: Partial<Note>) {
    if (!paper) return;
    const n = makeNote({ paper_id: paper.paper_id, run_id: rag?.run_id, ...fields });
    setNotes((ns) => [...ns, n]); setNotesOpen(true); setActiveNote(n.id); setFocusNote(fields.text ? '' : n.id);
    window.setTimeout(() => document.querySelector(`.notes-panel [data-note="${n.id}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 80);
    return n;
  }

  const noteActions: NoteActions = {
    change: (id, patch) => setNotes((ns) => ns.map((n) => (n.id === id ? { ...n, ...patch, updated_utc: new Date().toISOString() } : n))),
    remove: (id) => {
      const i = notes.findIndex((n) => n.id === id), n = notes[i];
      if (!n) return;
      setNotes((ns) => ns.filter((x) => x.id !== id));
      showToast('Note deleted.', { label: 'Undo', run: () => setNotes((ns) => [...ns.slice(0, i), n, ...ns.slice(i)]) });
    },
    go: (n) => {
      setActiveNote(n.id);
      if (!n.pid) { if (view !== 'ask' || paper?.paper_id !== n.paper_id) openPaper(n.paper_id); setNotesOpen(true); setFocusNote(n.id); return; }
      const here = view === 'ask' && paper?.paper_id === n.paper_id;
      if (here && retrieved.some((p) => p.pid === n.pid)) {
        setReaderPid('');
        window.setTimeout(() => (document.querySelector(`.evidence-panel .note-mark[data-note="${n.id}"]`) ?? document.getElementById(`passage-${n.pid}`))?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 40);
        setSelectedPassage(n.pid);
        return;
      }
      // open the answer the note was made from, when it is still in this browser
      const from = n.run_id ? store.entries.find((e) => e.id === n.run_id) : undefined;
      if (from) {
        if (!here) openPaper(n.paper_id, from.space_id ?? ALL);
        setCurrentId(from.id); setNotesOpen(true);
        window.setTimeout(() => { setSelectedPassage(n.pid!); document.getElementById(`passage-${n.pid}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 120);
      } else {
        if (!here) openPaper(n.paper_id);
        setNotesOpen(true);
        showToast(`${n.pid} is not among the passages of this answer. Ask a question about it to see it again.`);
      }
    },
    setActive: setActiveNote,
  };

  // a selection of words in a passage offers the three kinds of note
  useEffect(() => {
    function check() {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount) { setSelBar(null); return; }
      const range = sel.getRangeAt(0);
      const node = range.commonAncestorContainer;
      const box = (node.nodeType === 3 ? node.parentElement : (node as Element))?.closest('.passage-text');
      if (!box) { setSelBar(null); return; }
      const pid = box.getAttribute('data-pid') ?? '';
      const text = retrievedRef.current.find((p) => p.pid === pid)?.text ?? '';
      const raw = sel.toString().split(AUTO_LABEL).join('').replace(/\s+/g, ' ').trim();
      if (raw.length < 2 || !text) { setSelBar(null); return; }
      const r = range.getBoundingClientRect();
      const top = r.top > 130 ? r.top - 56 : r.bottom + 10;
      setSelBar({ pid, quote: expandToWords(text, raw), left: Math.max(150, Math.min(window.innerWidth - 150, r.left + r.width / 2)), top: Math.max(8, Math.min(window.innerHeight - 60, top)) });
    }
    const up = (e: Event) => { if (!(e.target as Element).closest?.('.selection-bar')) window.setTimeout(check, 10); };
    const key = (e: KeyboardEvent) => { if (e.shiftKey || e.key === 'Shift') check(); if (e.key === 'Escape') setSelBar(null); };
    document.addEventListener('pointerup', up); document.addEventListener('keyup', key);
    return () => { document.removeEventListener('pointerup', up); document.removeEventListener('keyup', key); };
  }, []);

  function markSelection(kind: NoteKind) {
    if (!selBar) return;
    const p = retrieved.find((x) => x.pid === selBar.pid);
    addNote({ pid: selBar.pid, heading: p?.heading ?? null, quote: selBar.quote, kind });
    window.getSelection()?.removeAllRanges(); setSelBar(null);
  }

  // the thread from a note in the margin to its words in the passage (wide screens only)
  const drawThread = useCallback(() => {
    const n = notes.find((x) => x.id === activeNote);
    if (!n || !n.pid || view !== 'ask' || !notesOpen || uploadOpen || modal || window.innerWidth < 1100) { setThread(null); return; }
    const a = document.querySelector(`.evidence-panel [data-note="${n.id}"]`), b = document.querySelector(`.notes-panel .note-slip[data-note="${n.id}"]`);
    if (!a || !b) { setThread(null); return; }
    const rs = [...a.getClientRects()], r = rs[rs.length - 1], q = b.getBoundingClientRect(), m = document.querySelector('.notes-panel')!.getBoundingClientRect();
    const y1 = r.bottom - 1, y2 = q.top + 24, x1 = r.right, x2 = q.left - 6;
    if (x2 <= x1 || y1 < 0 || y1 > window.innerHeight || y2 < m.top || y2 > m.bottom) { setThread(null); return; }
    const c = Math.max(30, (x2 - x1) / 2);
    setThread({ d: `M${x1} ${y1}C${x1 + c} ${y1} ${x2 - c} ${y2} ${x2} ${y2}`, kind: n.kind });
  }, [activeNote, notes, view, notesOpen, uploadOpen, modal]);
  useEffect(() => {
    drawThread();
    window.addEventListener('scroll', drawThread, true); window.addEventListener('resize', drawThread);
    return () => { window.removeEventListener('scroll', drawThread, true); window.removeEventListener('resize', drawThread); };
  }, [drawThread]);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && notesOpen && window.innerWidth < 1100 && !document.querySelector('[role=dialog]')) setNotesOpen(false); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [notesOpen]);

  function renderAnswer(text: string): ReactNode {
    return readableMath(text).split(/\n\s*\n/).map((para, i) => <p key={i}>{answerParts(para).map((part, j) => {
      if (part.kind === 'text') return <span key={j}>{part.text}</span>;
      return <span key={j}>{part.ids.map((id) => {
        const valid = retrieved.some((p) => p.pid === id);
        return <button key={id} className={`citation ${valid ? '' : 'invalid'}`} onClick={() => jump(id)} aria-label={valid ? `View passage ${id}` : `${id} was not among the retrieved passages`} title={valid ? `View passage ${id}` : 'Not among the retrieved passages'} disabled={!valid}>{id}{valid ? <ArrowUpRight size={10}/> : <AlertTriangle size={10}/>}</button>;
      })}</span>;
    })}</p>);
  }

  function feedbackControls(run: RunRecord) {
    const saved = store.feedback.find((f) => f.run_id === run.run_id);
    const label = run.mode === 'rag' ? 'answer with passages' : 'answer without passages';
    const open = feedbackRun?.run_id === run.run_id;
    return <>
      <div className="feedback-row"><span>Was this answer helpful?</span>
        <button aria-label={`Mark ${label} helpful`} className={saved?.rating === 'helpful' ? 'chosen' : ''} onClick={() => sendFeedback(run, 'helpful')}><ThumbsUp size={14}/>Helpful</button>
        <button aria-label={`Report a problem with the ${label}`} aria-expanded={open} className={saved?.rating === 'problem' || open ? 'chosen' : ''} onClick={() => { setFeedbackRun(open ? null : run); setCategories([]); setComment(''); }}><ThumbsDown size={14}/>Report a problem</button></div>
      {open && <form className="feedback-form" data-testid="feedback-form" onSubmit={(e) => { e.preventDefault(); sendFeedback(run, 'problem', categories, comment); }}>
        <h3>What is wrong? Choose all that fit.</h3>
        {CATEGORIES.map(([v, l]) => <label key={v}><input type="checkbox" name="category" value={v} checked={categories.includes(v)} onChange={(e) => setCategories((c) => (e.target.checked ? [...c, v] : c.filter((x) => x !== v)))}/>{l}</label>)}
        <label className="field-label" htmlFor={`fb-${run.run_id}`}>Anything else? <span>(optional)</span></label>
        <textarea id={`fb-${run.run_id}`} className="dialog-textarea" maxLength={2000} placeholder="Tell us a little more…" value={comment} onChange={(e) => setComment(e.target.value)}/>
        <div className="form-actions"><button className="primary-button" type="submit">Save feedback</button><button className="outline-button" type="button" onClick={() => setFeedbackRun(null)}>Cancel</button></div>
      </form>}
    </>;
  }

  if (!code || waking) {
    return <div className="gate"><div className="gate-card">
      <div className="brand"><img src="/favicon.svg" alt=""/><span>PaperLens<span className="brand-dot">.</span></span></div>
      <p className="gate-sub">A research prototype for asking questions about scientific papers and checking the passages behind each answer.</p>
      {waking ? <p className="gate-status" role="status"><Loader2 size={15} className="spin"/>Waking up the server. On free hosting this can take up to a minute.</p> : <>
        <div className="privacy-box"><ShieldCheck size={16}/><div><strong>What is sent where</strong><p>{info?.notice ?? 'Your question, the paper title and retrieved paragraphs are sent to the server and to Groq, which runs the language model.'}</p></div></div>
        <form onSubmit={(e) => { e.preventDefault(); const c = codeInput.trim(); if (c) { writeCode(c); setCode(c); setError(''); } }}>
          <label className="field-label" htmlFor="code"><KeyRound size={12}/> Access code from the researcher</label>
          <input id="code" className="gate-input" type="password" autoComplete="off" value={codeInput} onChange={(e) => setCodeInput(e.target.value)}/>
          <button className="primary-button" type="submit" disabled={!codeInput.trim()}>I understand, continue<ArrowUpRight size={15}/></button>
        </form></>}
      {error && <p className="warning" role="alert">{error}</p>}
    </div></div>;
  }

  // app v1.8: "Show in the original PDF" is always offered for an uploaded paper (P1 trusted the
  // answer less when it was withheld). When the answer reports missing information, or does not
  // clearly say that nothing is missing, each passage is labelled as shown for context instead.
  const isUpload = rag?.source === 'upload';
  const contextOnly = !!rag && !pdfViewAllowed(rag.missing_status, rag.missing_text ?? null);
  const readerUpload = rag && isUpload && busy !== 'rag' ? uploadFor(rag.paper_id) : undefined;
  const readerSource = readerUpload ? retrieved.find((p) => p.pid === readerPid) : undefined;
  const stated = rag?.missing_status === 'stated';
  const headings = [...new Set(ordered.map((p) => p.heading).filter((h): h is string => Boolean(h)))];
  const showNotes = view === 'ask' && !!paper && notesOpen;
  const uploadTargetName = (() => { const t = uploadTarget ? store.spaces.find((s) => s.id === uploadTarget) : undefined; return t ? { name: t.name, isNew: false } : { name: DEFAULT_SPACE_NAME, isNew: true }; })();
  const notesInSpace = (id: string) => { const ids = id === ALL ? papers.map((p) => p.paper_id) : store.spaces.find((s) => s.id === id)?.paper_ids ?? []; return notes.filter((n) => ids.includes(n.paper_id)).length; };
  const notesCount = (id: string) => notes.filter((n) => n.paper_id === id).length;
  const matchSearch = (list: Paper[]) => list.filter((p) => p.title.toLowerCase().includes(paperSearch.trim().toLowerCase()));

  function paperRow(p: Paper, onOpen: () => void, remove?: () => void) {
    const c = notesCount(p.paper_id);
    const up = p.uploaded ? uploadFor(p.paper_id) : undefined;
    const part = up ? partRead(up) : '';
    return <div className="paper-row" key={p.paper_id}><button type="button" className="paper-row-open" onClick={onOpen}>
      <span className="paper-row-title"><strong>{p.title}</strong><small>{p.uploaded ? `Uploaded paper · not evaluated · ${p.n_paragraphs} passages${part ? ` · ${part}` : ''} · PDF` : `${p.n_paragraphs} searched paragraphs · no PDF`}{p.article_only ? ' · article passages only' : ''}</small></span>
      <span className="paper-row-edge"><PaperEdge size="tiny" length={edgeLength(p.n_paragraphs, notesOf(notes, p.paper_id).map((n) => n.pid))} notes={notesOf(notes, p.paper_id)} label={`${c} notes on this paper`}/></span>
      <span className="paper-row-notes">{c} {c === 1 ? 'note' : 'notes'}</span></button>
      {remove && <button className="row-remove" aria-label={`Remove ${p.title} from this space`} onClick={remove}><X size={14}/></button>}</div>;
  }

  const crumbs: ReactNode[] = view === 'notes' ? [<span key="n" className="crumb-current">My notes</span>]
    : [<button key="s" className="crumb" onClick={() => setView('spaces')}>Spaces</button>,
      ...(view === 'spaces' ? [] : [<button key="sp" className={view === 'space' ? 'crumb crumb-current' : 'crumb'} onClick={() => openLibrary(view === 'space' ? libraryId : spaceId)}>{spaceName(view === 'space' ? libraryId : spaceId, store.spaces)}</button>]),
      ...(view === 'ask' && paper ? [<span key="p" className="crumb-current">{paper.title}</span>] : [])];

  return <div className={`app-shell ${readerSource ? 'reading-document' : ''} ${showNotes ? 'notes-rail' : ''}`}>
    <aside className="sidebar">
      <div className="brand"><img src="/favicon.svg" alt=""/><span>PaperLens<span className="brand-dot">.</span></span></div>
      <div className="workspace-label">YOUR WORKSPACE</div>
      <button className="new-chat" onClick={() => { setView('ask'); setPaperId(''); setCurrentId(''); setCompare(false); setInput(''); setPaperSearch(''); }}><Plus size={17}/>New question</button>
      <button className="new-chat upload-start" onClick={openUpload}><Upload size={17}/>Upload a PDF</button>
      <nav aria-label="Workspace">
        <button className={`nav-item ${view === 'ask' ? 'active' : ''}`} onClick={() => { setView('ask'); setModal(''); }}><MessageSquare size={18}/>Ask about a paper{view === 'ask' && <span className="active-dot"/>}</button>
        <button className={`nav-item ${view === 'notes' ? 'active' : ''}`} onClick={() => { setNotesSpace(null); setView('notes'); }}><StickyNote size={18}/>My notes<span className="nav-count">{notes.length}</span></button>
        <button className={`nav-item ${view === 'spaces' || view === 'space' ? 'active' : ''}`} onClick={() => setView('spaces')}><BookOpen size={18}/>Spaces<span className="nav-count">{store.spaces.length + 1}</span></button>
        <button className="nav-item" onClick={() => setModal('history')}><History size={18}/>Recent runs</button>
      </nav>
      <div className="sidebar-divider"/>
      <div className="workspace-label">YOUR SUBJECT SPACES</div>
      <div className="sidebar-spaces">
        <button className={`conversation ${spaceId === ALL && view === 'ask' ? 'space-active' : ''}`} onClick={() => openLibrary(ALL)}><Library size={14}/><span>All research papers</span><em>{papers.length}</em></button>
        {store.spaces.map((x) => <button key={x.id} className={`conversation ${x.id === spaceId && view === 'ask' ? 'space-active' : ''}`} onClick={() => openLibrary(x.id)}><FolderOpen size={14}/><span>{x.name}</span><em>{x.paper_ids.length}</em></button>)}
        <button className="conversation" onClick={() => setModal('create-space')}><Plus size={14}/><span>Create a space</span></button>
      </div>
      {paper && view === 'ask' && <>
        <div className="workspace-label">QUESTIONS ABOUT THIS PAPER</div>
        {paperEntries.length === 0 && <p className="sidebar-empty">No questions yet.</p>}
        {paperEntries.slice(0, 6).map((e) => <button key={e.id} className={`conversation ${e.id === entry?.id ? 'current' : ''}`} onClick={() => { setCurrentId(e.id); setCompare(false); }}><MessageSquare size={14}/><span>{e.question}</span></button>)}
        <p className="sidebar-empty">Each question is answered on its own; earlier questions are not sent to the model.</p></>}
      <div className="sidebar-bottom">
        <div className="little-note"><div className="note-icon"><Leaf size={18}/></div><strong>Check the passages.</strong><p>An answer with citations still needs a reader who checks them.</p></div>
        <button className="nav-item" onClick={() => setModal('guide')}><CircleHelp size={17}/>How PaperLens works<ArrowUpRight size={13}/></button>
        <div className="profile"><div className="avatar">P</div><div><strong>Research prototype</strong><span>pipeline {info?.pipeline ?? 'v1'} · {info?.app ?? 'app v1.8'}</span></div><button aria-label="Open settings and records" onClick={() => setModal('settings')}><Settings2 size={17}/></button></div>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar"><nav aria-label="Breadcrumb" className="crumbs">{crumbs.map((c, i) => <span key={i} className="crumb-item">{i > 0 && <ChevronRight size={13}/>}{c}</span>)}</nav>
        <span className="demo-pill"><FlaskConical size={12}/>Research prototype{info && !info.verified ? ' · pipeline not verified' : ''}</span></header>
      <main className="main-area">
        {view === 'notes' && <NotesPage notes={notes} papers={allPapers} actions={noteActions} activeNote={activeNote}
          spaceLabel={notesSpace !== null ? spaceName(notesSpace, store.spaces) : undefined}
          spacePaperIds={notesSpace === null ? undefined : notesSpace === ALL ? papers.map((p) => p.paper_id) : store.spaces.find((s) => s.id === notesSpace)?.paper_ids ?? []}
          onAllSpaces={() => setNotesSpace(null)} onOpenPaper={(id) => openPaper(id)}/>}

        {view === 'spaces' && <section className="library-page" data-testid="spaces-page">
          <div className="upload-banner" data-testid="upload-banner"><div><strong>Add a paper from your computer.</strong>
            <span>{store.spaces.length ? 'PDF files with selectable text work best.' : 'You don’t need a space first. We’ll make one called “My papers”.'}</span></div>
            <button className="primary-button" onClick={openUpload}><Upload size={16}/>Upload a PDF</button></div>
          <div className="library-intro"><div><h1>Your spaces</h1><p>Collect papers by subject. Open a space to see its papers and your notes, and ask about them there.</p></div><button className="outline-button" onClick={() => setModal('create-space')}><Plus size={16}/>Create a space</button></div>
          <div className="space-card-grid">
            <button className="subject-card subject-tone-0" onClick={() => openLibrary(ALL)} aria-label="Open All research papers"><div className="subject-icon"><Library size={25}/></div><h3>All research papers</h3><p>{PEERQA_TIP}</p><div className="subject-card-footer"><span><FileText size={13}/>{papers.length} papers · {notesInSpace(ALL)} notes</span><ArrowUpRight size={16}/></div></button>
            {store.spaces.map((x, i) => <button key={x.id} className={`subject-card subject-tone-${(i + 1) % 3}`} onClick={() => openLibrary(x.id)} aria-label={`Open ${x.name}`}><div className="subject-icon"><FolderOpen size={25}/></div><h3>{x.name}</h3><p>{x.description || 'Your own collection of papers and questions.'}</p><div className="subject-card-footer"><span><FileText size={13}/>{x.paper_ids.length} {x.paper_ids.length === 1 ? 'paper' : 'papers'} · {notesInSpace(x.id)} notes</span><ArrowUpRight size={16}/></div></button>)}
            <button className="subject-card create-subject" onClick={() => setModal('create-space')}><Plus size={25}/><h3>Make room for a new idea</h3><p>Create a subject space of your own.</p></button>
          </div>
        </section>}

        {view === 'space' && (() => {
          const lib = store.spaces.find((x) => x.id === libraryId);
          if (libraryId !== ALL && !lib) return <p className="dialog-empty">This space no longer exists.</p>;
          const inLib = lib ? papersIn(lib.id, store.spaces, allPapers) : papers;
          const addable = lib ? papers.filter((p) => !lib.paper_ids.includes(p.paper_id)) : [];
          const questions = store.entries.filter((e) => (e.space_id ?? ALL) === libraryId).length;
          return <section className="library-page" data-testid="space-page">
            <div className="library-intro"><div><h1>{lib ? lib.name : <>All research papers <Tip text={PEERQA_TIP}/></>}</h1>
              <p>{lib ? `${lib.description ? `${lib.description} · ` : ''}${inLib.length} ${inLib.length === 1 ? 'paper' : 'papers'} · ${questions} ${questions === 1 ? 'question' : 'questions'} asked here` : `${papers.length} papers from the PeerQA dataset (CC BY-NC-SA 4.0). Choose one to ask about.`}</p></div>
              <div className="library-actions">{lib && <button className="outline-button" onClick={() => { setRenameText(lib.name); setModal('rename-space'); }}><PenLine size={15}/>Rename</button>}
                {lib && <button className="primary-button" data-testid="add-another-paper" onClick={openUpload}><Plus size={15}/>Add another paper</button>}</div></div>
            <div className="tabs" role="tablist"><button role="tab" aria-selected="true">Papers in this space ({inLib.length})</button>
              <button role="tab" aria-selected="false" onClick={() => { setNotesSpace(libraryId); setView('notes'); }}>Notes in this space ({notesInSpace(libraryId)})</button></div>
            <div className={lib ? 'space-library-layout' : ''}><section>
              {inLib.length > 6 && <label className="search-box"><Search size={18}/><input type="search" value={paperSearch} onChange={(e) => setPaperSearch(e.target.value)} placeholder="Search by title" aria-label="Search papers by title"/></label>}
              {inLib.length ? matchSearch(inLib).map((p) => paperRow(p, () => openPaper(p.paper_id, libraryId), lib ? () => removeFromSpace(lib.id, p.paper_id) : undefined))
                : <div className="library-empty"><BookOpen size={30}/><h3>A fresh shelf, just for you.</h3><p>Upload a paper of your own with “Add another paper”, or add a paper from the research papers below.</p></div>}
              {inLib.length > 0 && !matchSearch(inLib).length && <p className="dialog-empty">No paper with “{paperSearch}” in its title.</p>}
              {lib && addable.length > 0 && <form className="add-paper-form" onSubmit={(e) => { e.preventDefault(); if (!paperToAdd) return; setStore((st) => ({ ...st, spaces: addPaper(st.spaces, lib.id, paperToAdd) })); setPaperToAdd(''); }}>
                <label className="field-label" id="add-paper-label">Add one of the research papers</label>
                <div><Select value={paperToAdd} onValueChange={setPaperToAdd}><SelectTrigger aria-labelledby="add-paper-label" className="space-input"><SelectValue placeholder="Choose a paper"/></SelectTrigger><SelectContent>{addable.map((p) => <SelectItem key={p.paper_id} value={p.paper_id}>{p.title}</SelectItem>)}</SelectContent></Select>
                <button className="primary-button" type="submit" disabled={!paperToAdd}>Add paper<Plus size={14}/></button></div></form>}
              {lib && <div className="space-danger">{confirmDelete ? <><p>Delete “{lib.name}”? Its {questions} {questions === 1 ? 'question stays' : 'questions stay'} in your records and in the export.</p><div><button className="danger-button" onClick={() => deleteSpace(lib.id)}>Delete space</button><button className="subtle-button" onClick={() => setConfirmDelete(false)}>Keep it</button></div></> : <button className="subtle-button" onClick={() => setConfirmDelete(true)}>Delete this space</button>}</div>}
            </section>
            {lib && <aside className="space-how"><Sparkles size={23}/><h3>One subject. Your papers.</h3><p>The papers, questions and notes for one subject live together in this space.</p><div><span>01</span>Collect relevant papers</div><div><span>02</span>Ask about one paper at a time</div><div><span>03</span>Check the passages and note what matters</div><p>Each answer still uses only the paper you chose; nothing comes from your other spaces.</p></aside>}</div>
          </section>;
        })()}

        {view === 'ask' && <>
        <section className="intro"><div className="eyebrow"><span/>YOUR RESEARCH, A LITTLE CLEARER</div><h1>Big questions. <span>Checkable answers.</span></h1><p>Ask about a paper, follow the evidence, and make up your own mind.</p></section>
        <div className="space-context" data-testid="space-context"><span>{spaceId === ALL ? <Library size={16}/> : <FolderOpen size={16}/>}{spaceName(spaceId, store.spaces)}{spaceId === ALL && <Tip text={PEERQA_TIP}/>}<span className="space-scope">{spaceId === ALL ? `${papers.length} research papers` : 'Questions stay in this space · one paper per question'}</span></span>
          <div className="space-context-actions"><button className="outline-button" data-testid="papers-in-space" onClick={() => openLibrary(spaceId)}><BookOpen size={15}/>Papers in this space ({spacePapers.length})</button>
            {paper && <button className="outline-button" aria-expanded={notesOpen} data-testid="notes-toggle" onClick={() => setNotesOpen(!notesOpen)}><StickyNote size={15}/>{notesOpen ? 'Hide notes' : `Notes ${paperNotes.length}`}</button>}</div></div>
        <div className={`research-grid ${readerSource ? 'with-document' : ''} ${showNotes ? 'with-notes' : ''}`}>
          <div className="chat-column">
            {space && spacePapers.length === 0 ? <div className="space-empty"><FolderOpen size={32}/><h2>What will you explore here?</h2><p>Add papers to {space.name}, then ask about one of them. The questions you ask here stay in this space.</p><div className="form-actions"><button className="primary-button" onClick={openUpload}><Upload size={15}/>Upload a PDF</button><button className="outline-button" onClick={() => openLibrary(space.id)}>Add a research paper</button></div></div>
            : !paper ? <section className="paper-chooser" data-testid="paper-chooser"><h2>Choose a paper</h2>
                <label className="search-box"><Search size={18}/><input type="search" value={paperSearch} onChange={(e) => setPaperSearch(e.target.value)} placeholder="Search by title" aria-label="Search papers by title" autoComplete="off"/></label>
                {busy === 'papers' && <p className="loading-line"><Loader2 size={14} className="spin"/>Loading papers…</p>}
                <div className="paper-list">{matchSearch(spacePapers).map((p) => paperRow(p, () => openPaper(p.paper_id, spaceId)))}
                  {spacePapers.length > 0 && !matchSearch(spacePapers).length && <p className="dialog-empty">No paper with “{paperSearch}” in its title. <button className="inline-link" onClick={openUpload}>Upload a PDF</button></p>}</div>
              </section>
            : <div className="paper-selector" data-testid="paper-header"><div className="paper-symbol"><FileText size={20}/></div><div className="paper-select-content"><label>YOU’RE EXPLORING</label>
                <h2 className="paper-title">{paper.title}</h2>
                <div className="paper-meta">{paper.uploaded ? <><span className="upload-pill" data-testid="upload-pill">Uploaded paper · not evaluated</span>{paper.pages ? <><span>•</span>{paperUpload && partRead(paperUpload) ? <strong className="part-read">Only {partRead(paperUpload)} were read</strong> : `${paper.pages} pages`}</> : null}<span>•</span>{paper.n_paragraphs} passages</>
                  : <><span data-testid="paragraph-count">{paper.n_paragraphs} searched paragraphs</span><Tip text={PID_TIP}/></>}{space && <><span>•</span>{spacePapers.length} in this space</>}{paper.article_only && <><span>•</span>Article passages only</>}</div></div>
                <button className="outline-button" onClick={() => { setPaperId(''); setCurrentId(''); setCompare(false); }}>Change</button></div>}

            {paper && (entry && currentId !== '__new__' ? <>
              <div className="question-block"><div className="message-label"><span className="you-avatar">Y</span><strong>You</strong><span>{entry.id}</span></div><h2>{entry.question}</h2></div>
              {rag && stated && <section className="no-answer-banner" data-testid="missing-box" role="note">
                <h2><AlertTriangle size={24}/>Your question is not (fully) answered by this paper’s passages</h2>
                <p>PaperLens checked the {retrieved.length} passages that best match your question and could not find all of what you asked. Read what’s missing before you use this answer.</p>
                <dl><dt>What’s missing</dt><dd>{readableMath(rag.missing_text ?? '')}</dd></dl>
                <p>It may still be in the paper in other words. Try rephrasing your question.</p>
                {headings.length > 0 && <><p className="banner-small">Sections that were checked:</p><div className="banner-chips">{headings.map((h) => <span key={h}>{h}</span>)}</div></>}
                <button className="outline-button" data-testid="rephrase" onClick={() => { setInput(entry.question); window.setTimeout(() => { composer.current?.focus(); composer.current?.select(); composer.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 30); }}><PenLine size={15}/>Rephrase question</button>
              </section>}
              {rag && <div className={`answer-pair ${compare ? 'comparing' : ''}`}>
                <article className="answer-card"><div className="answer-heading"><div className="assistant-symbol"><Sparkles size={18}/></div><strong>PaperLens</strong><span className="grounded-badge"><span/>From the paper’s passages</span>{rag.source === 'upload' && <span className="upload-pill" data-testid="answer-upload-label" title="Uploaded papers have no checked reference answers. Check the answer against the passages and the paper.">Uploaded paper — not evaluated</span>}</div>
                  <div className="answer-body">{renderAnswer(answerText)}</div>
                  {unknown.map((id) => <p className="warning" key={id}><AlertTriangle size={13}/>{id} was cited but was not among the retrieved passages.</p>)}
                  {rag.missing_status === 'omitted' && <p className="neutral-note" data-testid="missing-omitted"><Info size={15}/>The model didn’t say whether anything is missing. Check the cited passages.</p>}
                  <div className="evidence-summary"><ShieldCheck size={15}/><span>{cited.length ? `${cited.length} passage${cited.length === 1 ? '' : 's'} cited` : 'No passages cited'}</span><span className="summary-divider"/><span>A citation shows where to look, not that the claim is correct</span></div>
                  <div className="answer-tools"><button className={`compare-button ${compare ? 'chosen' : ''}`} onClick={toggleCompare} disabled={busy === 'baseline'}>{busy === 'baseline' ? <Loader2 size={15} className="spin"/> : <Columns2 size={15}/>}{compare ? 'Hide the answer without passages' : 'Compare with an answer without passages'}<ChevronRight size={13}/></button></div>
                  {feedbackControls(rag)}
                  <details className="tech-details" data-testid="tech-details"><summary>Technical details</summary>
                    <dl><dt>Method</dt><dd>RAG (retrieval-augmented generation): the {retrieved.length} paragraphs that best match the question are found (BM25), and the model answers only from them</dd>
                      <dt>Model</dt><dd>{rag.model_returned ?? info?.model ?? '–'}</dd>
                      <dt>Finish</dt><dd>{rag.finish_reason ?? '–'}{rag.finish_reason === 'stop' ? ' (the answer is complete)' : rag.finish_reason === 'length' ? ' (the answer was cut off)' : ''}</dd>
                      <dt>Tokens</dt><dd>{String(rag.usage?.prompt_tokens ?? '–')} in the question and passages, {String(rag.usage?.completion_tokens ?? '–')} in the answer</dd>
                      <dt>Run</dt><dd className="mono">{rag.run_id}</dd><dt>Version</dt><dd>pipeline {rag.pipeline}, {rag.app}</dd>
                      <dt>Paragraphs given</dt><dd className="mono">{rag.retrieved.map((p) => p.pid).join(', ')}</dd><dt>Space</dt><dd>{spaceName(entry.space_id, store.spaces)}</dd></dl>
                    <div className="form-actions"><button className="outline-button" onClick={async () => { try { await navigator.clipboard.writeText(rag.answer_raw); setCopied(true); } catch { setModal('raw'); } }}>{copied ? <Check size={15}/> : <Copy size={15}/>}Copy the raw answer</button>
                      <button className="outline-button" onClick={() => setModal('raw')}>View the unchanged raw answer</button></div></details>
                </article>
                {compare && <article className="baseline-card"><div className="baseline-label"><Columns2 size={16}/><strong>Answer without passages</strong>{entry.rag?.source === 'upload' && <span className="upload-pill">Uploaded paper — not evaluated</span>}</div>
                  <div className="baseline-warning"><Info size={14}/>Same model, given only the paper’s title and your question. No passages were supplied.</div>
                  {entry.baseline ? <><div className="answer-body">{readableMath(entry.baseline.answer_text).split(/\n\s*\n/).map((p, i) => <p key={i}>{p}</p>)}</div>{feedbackControls(entry.baseline)}</> : <p className="loading-line" role="status"><Loader2 size={14} className="spin"/>{waitingText(busy === 'baseline' ? waiting : null, 'baseline')}</p>}
                </article>}
              </div>}
              {notice && <p className="feedback-notice" role="status"><Check size={15}/>{notice}</p>}
            </> : <div className="question-block empty-state"><h2>Ask your first question about this paper.</h2><p>PaperLens finds the {info?.k ?? 10} paragraphs of the paper that best match your question, answers only from them and shows them next to the answer, with what they do not contain.</p></div>)}

            {busy === 'rag' && <p className="loading-line" role="status" data-testid="waiting-line"><Loader2 size={14} className="spin"/>{waitingText(waiting, 'rag')}</p>}
            {error && <p className="warning" role="alert"><AlertTriangle size={13}/>{error}</p>}
            {storageFull && <p className="warning" role="alert"><AlertTriangle size={13}/>This browser could not save your records or notes (its storage may be full). Export your records in Settings and your notes in My notes, then remove an uploaded paper.</p>}
            {(paper || !(space && spacePapers.length === 0)) && <>
            <form className={`composer ${paper ? '' : 'disabled'}`} onSubmit={(e) => { e.preventDefault(); ask(input); }}>
              <textarea ref={composer} aria-label="Ask a question about this paper" value={input} maxLength={600} disabled={!paper} onChange={(e) => setInput(e.target.value)} placeholder={paper ? 'What would you like to know about this paper?' : 'Your question goes here'} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(input); } }}/>
              <div><span>{paper ? <><FileText size={13}/>Current paper<span>·</span>{info?.k ?? 10} paragraphs are searched for each question</> : 'Choose a paper first'}</span><button aria-label="Send question" disabled={!input.trim() || Boolean(busy) || !paper} type="submit"><ArrowUp size={19}/></button></div>
            </form>
            <p className="know-note" data-testid="know-note"><Info size={12}/>PaperLens answers only from the searched text of this paper. It may not know details such as the authors, reviews or other sources.</p>
            <p className="composer-note"><Info size={11}/>Your question, the paper’s title and the retrieved paragraphs are sent to Groq. Always check the passages. <button className="inline-link" onClick={() => setModal('privacy')}>What is sent where</button></p></>}
          </div>

          {paper && (readerSource && readerUpload ? <Suspense fallback={<aside className="pdf-reader"><p className="pdf-load-status" role="status"><Loader2 size={14} className="spin"/>Opening the PDF reader…</p></aside>}>
            <ReaderHolder upload={readerUpload} source={readerSource} context={contextOnly}
              onClose={() => { const id = readerPid; setReaderPid(''); window.setTimeout(() => document.getElementById(`passage-${id}`)?.scrollIntoView({ block: 'nearest' }), 60); }}
              onAddNote={(text, kind) => { addNote({ pid: readerSource.pid, heading: readerSource.heading, text, kind }); showToast(`Note saved next to ${readerSource.pid}. The PDF stays on this page.`); }}/>
          </Suspense> :
          <aside className="evidence-panel" aria-label="Retrieved passages"><div className="evidence-heading"><div><BookOpen size={18}/><h2>{stated ? 'Passages that were checked' : 'Retrieved passages'}</h2></div><span>{retrieved.length} passages</span></div>
            <p className="evidence-description">{stated ? 'These passages were searched for your question. They do not necessarily answer it: look for yourself.' : 'Passages found for this question. Being found does not mean they support the answer.'}{retrieved.length > 0 && ' Select any words to attach a note to them.'}</p>
            {rag && <p className="panel-run" data-testid="panel-run">For <span className="mono">{rag.run_id}</span>: “{rag.question}”</p>}
            {busy === 'rag' && rag && <p className="panel-pending" role="status"><Loader2 size={12} className="spin"/>Finding passages for your new question. Until it is answered, this section shows the passages for {rag.run_id}.</p>}
            {retrieved.length > 0 && <div className="evidence-key"><span className="key-dot"/>Cited passages first<span className="rank-note">Then by how well they match</span></div>}
            <div className="passage-list" id="passage-list">{ordered.map((p) => {
              const own = paperNotes.filter((n) => n.pid === p.pid);
              const isCited = cited.includes(p.pid);
              return <article id={`passage-${p.pid}`} key={`${runId}-${p.pid}`} data-pid={p.pid} className={`passage ${isCited ? 'cited' : ''} ${selectedPassage === p.pid ? 'selected-passage' : ''}`}>
                <div className="passage-header"><span className="passage-id">{p.pid}</span>{pageLabel(p.pages) && <span className="passage-page">{pageLabel(p.pages)}</span>}{isCited ? <span className="cited-label"><Check size={11}/>Cited</span> : <span className="cited-label rank" title="1 is the passage that matches your question best">Match {p.rank}</span>}</div>
                {isUpload ? (readerUpload && <button className="passage-pdf-action" type="button" data-testid="open-in-pdf" onClick={() => { setSelectedPassage(p.pid); setReaderPid(p.pid); }}><FileText size={15}/>Show in the original PDF{pageLabel(p.pages) ? ` (${pageLabel(p.pages)})` : ''}</button>)
                  : <p className="no-pdf" data-testid="no-pdf">No PDF available for this paper</p>}
                {isUpload && readerUpload && contextOnly && <p className="context-label" data-testid="context-label">Shown for context; this passage may not support an answer.</p>}
                <h3>{p.heading || 'Paragraph'}</h3>
                <PassageText pid={p.pid} text={p.text} auto={isCited ? autoRanges(answerText, p.pid, p.text) : []} notes={own} activeNote={activeNote} onMark={(n) => { setNotesOpen(true); setActiveNote(n.id); window.setTimeout(() => document.querySelector(`.notes-panel .note-slip[data-note="${n.id}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 60); }}/>
                <div className="passage-foot"><button type="button" className="outline-button small" data-testid="add-note" onClick={() => addNote({ pid: p.pid, heading: p.heading })}><StickyNote size={14}/>Add note</button>
                  {own.map((n) => <button key={n.id} type="button" className={`note-chip kind-${n.kind} ${activeNote === n.id ? 'on' : ''}`} data-note={n.id} title={`${kindLabel(n.kind)} note`} onMouseEnter={() => setActiveNote(n.id)}
                    onClick={() => { setNotesOpen(true); setActiveNote(n.id); window.setTimeout(() => document.querySelector(`.notes-panel .note-slip[data-note="${n.id}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 60); }}><span>{n.text || 'Empty note'}</span></button>)}</div>
              </article>; })}
              {retrieved.length === 0 && <p className="evidence-empty">Ask a question to see the passages found for it.</p>}
            </div>
            <div className="evidence-footer"><ShieldCheck size={13}/>Every passage given to the model for this answer is listed here.</div></aside>)}

          {showNotes && <NotesPanel paperId={paper.paper_id} nParagraphs={edgeLength(paper.n_paragraphs, store.entries.filter((e) => e.paper_id === paper.paper_id).flatMap((e) => e.rag?.retrieved.map((p) => p.pid) ?? []))} notes={notes} retrieved={retrieved.map((p) => p.pid)} actions={noteActions}
            activeNote={activeNote} focusNote={focusNote} onAddWhole={(text) => addNote({ text })} onClose={() => setNotesOpen(false)} onAll={() => { setNotesSpace(null); setView('notes'); }}/>}
        </div>
        </>}
      </main>
      <footer className="page-footer"><span>PaperLens research prototype · PeerQA papers (CC BY-NC-SA 4.0)</span><span>pipeline {info?.pipeline ?? 'v1'}<span className="footer-dot"/></span></footer>
    </div>

    {selBar && <div className="selection-bar" role="toolbar" aria-label="Add a note to the selected words" style={{ left: selBar.left, top: selBar.top }} onPointerDown={(e) => e.preventDefault()}>
      {KINDS.map(([k, label]) => <button key={k} type="button" className={`kind-${k}`} onClick={() => markSelection(k)}>{label}</button>)}</div>}
    {thread && <svg className="note-thread" aria-hidden="true"><path d={thread.d} className={`kind-${thread.kind}`}/></svg>}
    {toast && <div className="toast" role="status" key={toast.id}><span>{toast.message}</span>{toast.action && <button type="button" onClick={() => { toast.action!.run(); setToast(null); }}>{toast.action.label}</button>}</div>}

    <UploadFlow open={uploadOpen} setOpen={setUploadOpen} openToken={uploadToken} code={code} maxPages={info?.upload_limits?.max_pages ?? 40} maxMb={info?.upload_limits?.max_mb ?? 15}
      target={uploadTargetName} store={storeUpload} toast={showToast}
      onAsk={(id, q) => openPaper(id, store.spaces.find((s) => s.paper_ids.includes(id))?.id ?? uploadTarget ?? ALL, q)}
      onSpace={() => openLibrary(uploadTarget ?? ALL)}/>

    <Dialog open={Boolean(modal)} onOpenChange={(open) => { if (!open) setModal(''); }}><DialogContent className="demo-dialog"><DialogHeader>
      <DialogTitle>{({ 'create-space': 'A new space for your curiosity', 'rename-space': 'Rename this space', history: 'Recent runs', guide: 'A question, an answer and its passages', settings: 'Settings and records', raw: 'Unchanged raw answer', privacy: 'What is sent where' } as Record<string, string>)[modal] ?? 'PaperLens'}</DialogTitle>
      <DialogDescription>{modal === 'create-space' || modal === 'rename-space' ? 'Spaces are kept in this browser with your records.' : 'PaperLens research prototype'}</DialogDescription></DialogHeader>
      {modal === 'create-space' && <form onSubmit={(e) => { e.preventDefault(); submitSpace(); }}>
        <label className="field-label" htmlFor="space-name">Space name</label>
        <input id="space-name" className="space-input" placeholder="e.g. Readability research" maxLength={MAX_NAME} value={spaceForm.name} onChange={(e) => setSpaceForm((f) => ({ ...f, name: e.target.value }))} required/>
        <label className="field-label" htmlFor="space-description">What are you exploring? <span>(optional)</span></label>
        <textarea id="space-description" className="dialog-textarea" maxLength={300} placeholder="Give this collection a little direction…" value={spaceForm.description} onChange={(e) => setSpaceForm((f) => ({ ...f, description: e.target.value }))}/>
        <button className="primary-button" disabled={!spaceForm.name.trim()} type="submit">Create space<Plus size={15}/></button></form>}
      {modal === 'rename-space' && <form onSubmit={(e) => { e.preventDefault(); if (!renameText.trim()) return; setStore((st) => ({ ...st, spaces: renameSpace(st.spaces, libraryId, renameText) })); setModal(''); }}>
        <label className="field-label" htmlFor="rename-space">Name</label>
        <input id="rename-space" className="space-input" maxLength={MAX_NAME} value={renameText} onChange={(e) => setRenameText(e.target.value)} required autoFocus/>
        <button className="primary-button" disabled={!renameText.trim()} type="submit">Rename</button></form>}
      {modal === 'history' && <div className="dialog-list">{store.entries.length === 0 && <p className="dialog-empty">No runs yet.</p>}{store.entries.map((e) => { const gone = Boolean(e.space_id) && !store.spaces.some((x) => x.id === e.space_id); return <button key={e.id} disabled={gone} onClick={() => { openSpace(e.space_id ?? ALL); setPaperId(e.paper_id); setCurrentId(e.id); }}><MessageSquare size={16}/><span>{e.id} · {e.question}<small className="run-space">{spaceName(e.space_id, store.spaces)}{gone ? ' · kept in your records and the export' : ''}</small></span><ChevronRight size={15}/></button>; })}</div>}
      {modal === 'guide' && <div className="guide-content"><h3>1. Choose a paper and ask a question</h3><p>PaperLens finds the 10 paragraphs of the paper that best match your question (BM25 retrieval) and asks a language model to answer only from them. It does not know anything about the paper that is not in its searched text, such as the authors or its reviews.</p><h3>2. Follow the citations</h3><p>Click a paragraph ID to go to it. In a cited passage, the sentence that shares the most words and numbers with the claim is marked in yellow. That mark is automatic: check the whole passage. Cited paragraphs come first; the others follow in order of how well they match. A red ID was not among the retrieved paragraphs.</p><h3>3. Look at what is missing</h3><p>If the retrieved paragraphs do not contain part of the answer, a banner above the answer says what is missing and which sections were checked. That describes these paragraphs, not the whole paper: try other words. The passages stay open, so you can draw your own conclusions.</p><h3>4. Compare and give feedback</h3><p>The answer without passages comes from the same model with only the title and the question. When you report a problem, you can choose more than one. Each question is answered on its own; earlier questions are not sent.</p><h3>5. Upload a scientific paper</h3><p>Use “Upload a PDF” at any time; it goes into a space (a new one called “My papers” if you have none). PaperLens reads text-based PDFs of up to 40 pages; for a longer PDF you choose which 40 pages to read. Extraction can damage formulas, symbols and tables, and answers about uploaded papers have not been evaluated, so check them against the passages and the paper.</p><h3>6. See a passage in your PDF</h3><p>For an uploaded paper, choose “Show in the original PDF” at the top of a passage. PaperLens opens that page of your own PDF, kept in this browser, and highlights the passage where it can find it. When the answer reports missing information, or does not clearly say that nothing is missing, passages are labelled “shown for context”: they may not support an answer.</p><h3>7. Keep notes</h3><p>Select words in a passage and choose Useful, Doubt or Idea, or press “Add note”. Notes appear in the margin and as flags on the edge of the paper. “My notes” shows them per paper, with search, filters and a Markdown export. Notes stay in this browser.</p></div>}
      {modal === 'privacy' && <div className="guide-content"><p>{info?.notice}</p>{info?.upload_notice && <><h3>Uploaded papers</h3><p>{info.upload_notice}</p></>}<h3>Notes</h3><p>Your notes are kept only in this browser. They are not sent to the server or to Groq, and they are not part of the research records export.</p><p>The access code limits the app to invited testers, so the free model allowance is not used up by others.</p></div>}
      {modal === 'settings' && <div className="settings-list"><div><span>Model</span><strong>{info?.model}</strong></div><div><span>Retrieved passages</span><strong>{info?.k}</strong></div><div><span>Version</span><strong>pipeline {info?.pipeline}, {info?.app}</strong></div><div><span>Pipeline files verified</span><strong>{info?.verified ? 'Yes' : 'No'}</strong></div><div><span>Records in this browser</span><strong>{store.entries.length} questions, {store.feedback.length} feedback, {store.spaces.length} spaces, {store.uploads.length} uploaded papers</strong></div><div><span>Notes in this browser</span><strong>{notes.length} (exported separately, in My notes)</strong></div>
        <button className="primary-button" onClick={() => exportStore(store, info?.app ?? 'app v1.8')}><Download size={15}/>Export records (JSON)</button>
        <p>The researcher exports these records after each session; the server does not keep them. Notes are not included.</p>
        <button className="subtle-button" onClick={() => { setCode(''); writeCode(''); setModal(''); }}>Sign out (forget the access code)</button></div>}
      {modal === 'raw' && rag && <pre className="raw-answer">{rag.answer_raw}</pre>}
    </DialogContent></Dialog>
  </div>;
}

/** Keeps the passage given to the reader the same object while it is the same passage, so a
 *  re-render (a dialog, a saved note) does not move the reader back to the passage's page. */
function ReaderHolder({ upload, source, context, onClose, onAddNote }: { upload: UploadedPaper; source: Passage; context: boolean; onClose: () => void; onAddNote: (text: string, kind: NoteKind) => void }) {
  const passage = useMemo(() => ({ pid: source.pid, pages: source.pages ?? [], text: source.text }), [source.pid, source.text, (source.pages ?? []).join(',')]); // eslint-disable-line react-hooks/exhaustive-deps
  return <PdfReader paperId={upload.paper_id} title={upload.title} filename={upload.filename} pdfSha={upload.pdf_sha256} pageCount={upload.pdf_pages ?? upload.pages}
    passage={passage} context={context} onClose={onClose} onAddNote={onAddNote}/>;
}
