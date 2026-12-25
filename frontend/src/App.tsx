import { lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronDown, ChevronRight, CircleHelp, Clock3, Columns2, Copy, Download, FileText, FlaskConical, FolderOpen, History, Info, KeyRound, Leaf, Library, Loader2, MessageSquare, Plus, Settings2, ShieldCheck, Sparkles, ThumbsDown, ThumbsUp, Upload, X } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { answerParts, citationIds, collapsedByDefault, missingDisplay, orderedPassages, pdfViewAllowed, passagesToggleLabel, readableMath, unknownCitations, waitingText, type Passage } from '@/lib/answer';
import { api, ApiError, type Info as AppInfo, type Paper, type JobStatus, type RunRecord } from '@/lib/api';
import { exportStore, loadStore, saveStore, type Entry, type Store } from '@/lib/records';
import { ALL, MAX_NAME, addPaper, createSpace, entriesIn, papersIn, removePaper, spaceName } from '@/lib/spaces';
import { STORAGE_LIMIT, newUploadId, pageLabel, storeSize, toPaper, unusedUploads, uploadPayload, type UploadedPaper } from '@/lib/uploads';
import { deletePdfs, fingerprint, savePdf } from '@/lib/pdfStore';

// Original-PDF reader for uploaded papers (app v1.6), loaded only when it is first opened.
const PdfReader = lazy(() => import('@/components/PdfReader'));

const CATEGORIES: [string, string][] = [
  ['wrong', 'Wrong'], ['not_supported', 'Not supported by the passages'],
  ['missed_information', 'Missed information'], ['paragraph_not_found', 'The right paragraph was not found'],
];
const CODE_KEY = 'paperlens-access-code';

function readCode(): string {
  try { return window.sessionStorage.getItem(CODE_KEY) ?? ''; } catch { return ''; }
}
function writeCode(code: string) {
  try { window.sessionStorage.setItem(CODE_KEY, code); } catch { /* memory only */ }
}

export default function App() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [waking, setWaking] = useState(true);
  const [code, setCode] = useState(readCode);
  const [codeInput, setCodeInput] = useState('');
  const [papers, setPapers] = useState<Paper[]>([]);
  const [paperId, setPaperId] = useState('');
  const [store, setStore] = useState<Store>(loadStore);
  const [currentId, setCurrentId] = useState('');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState<'' | 'rag' | 'baseline' | 'papers'>('');
  const [error, setError] = useState('');
  const [compare, setCompare] = useState(false);
  const [selectedPassage, setSelectedPassage] = useState('');
  const [modal, setModal] = useState('');
  const [feedbackRun, setFeedbackRun] = useState<RunRecord | null>(null);
  const [category, setCategory] = useState('');
  const [comment, setComment] = useState('');
  const [notice, setNotice] = useState('');
  const [copied, setCopied] = useState(false);
  // Open/closed state of the retrieved-passages section, per run. Display only: never sent anywhere.
  const [panelOpen, setPanelOpen] = useState<Record<string, boolean>>({});
  // Place in the shared queue or Groq wait for the question being answered.
  const [waiting, setWaiting] = useState<JobStatus | null>(null);
  // Subject spaces: the space being asked in ('' = All PeerQA papers), and the library view in the dialog
  // (null = all spaces, '' = All PeerQA papers, an id = that space).
  const [spaceId, setSpaceId] = useState(ALL);
  const [libraryId, setLibraryId] = useState<string | null>(null);
  const [spaceForm, setSpaceForm] = useState({ name: '', description: '' });
  const [paperToAdd, setPaperToAdd] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  // Uploading one scientific-paper PDF (app v1.4).
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [storageFull, setStorageFull] = useState(false);
  // Passage shown in the original-PDF reader ('' = reader closed). Display only.
  const [readerPid, setReaderPid] = useState('');
  const composer = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => { setStorageFull(!saveStore(store)); }, [store]);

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
      setPapers(list); setPaperId((id) => id || list[0]?.paper_id || ''); setError('');
    }).catch((e: ApiError) => {
      if (e.status === 401) { setCode(''); writeCode(''); setError('The access code is not correct.'); } else setError(e.message);
    }).finally(() => setBusy(''));
  }, [code, waking]);

  const space = store.spaces.find((x) => x.id === spaceId);
  // PeerQA papers and this browser's uploaded papers; "All PeerQA papers" shows PeerQA papers only.
  const allPapers = useMemo(() => [...papers, ...store.uploads.map(toPaper)], [papers, store.uploads]);
  const spacePapers = spaceId === ALL ? papers : papersIn(spaceId, store.spaces, allPapers);
  const uploadFor = (id: string): UploadedPaper | undefined => store.uploads.find((u) => u.paper_id === id);
  // A space can only ask about its own papers; keep the selected paper inside the space.
  useEffect(() => {
    if (!papers.length) return;
    if (!spacePapers.some((p) => p.paper_id === paperId)) { setPaperId(spacePapers[0]?.paper_id ?? ''); setCurrentId(''); }
  }, [spaceId, spacePapers.map((p) => p.paper_id).join(','), papers.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const paper = spacePapers.find((p) => p.paper_id === paperId);
  const paperEntries = entriesIn(store.entries, spaceId, paperId);
  // The chat and the retrieved-passages section always show the same entry. After "New question"
  // no entry is shown, so no earlier passages remain on screen.
  const entry = currentId === '__new__' ? undefined : (paperEntries.find((e) => e.id === currentId) ?? paperEntries[0]);
  const rag = entry?.rag;
  const retrieved: Passage[] = rag?.retrieved ?? [];
  const answerText = rag?.answer_text ?? '';
  const cited = citationIds(answerText);
  const ordered = useMemo(() => orderedPassages(answerText, retrieved), [answerText, retrieved]);
  const unknown = rag ? unknownCitations(answerText, retrieved) : [];
  const missing = missingDisplay(rag?.missing_status ?? null, rag?.missing_text ?? null);
  const collapsible = rag ? collapsedByDefault(rag.missing_status) : false;
  const passagesOpen = rag ? (panelOpen[rag.run_id] ?? !collapsible) : true;
  const runId = rag?.run_id ?? '';
  useEffect(() => { setSelectedPassage(''); setReaderPid(''); }, [runId]);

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
      if (fromUpload && !up) throw new Error('This uploaded paper is no longer in this browser, so the no-passages answer cannot be made.');
      const record = await api.ask(code, entry.paper_id, entry.question, 'baseline', setWaiting, up ? uploadPayload(up) : undefined);
      updateEntry(entry.id, { baseline: record });
    } catch (err) {
      setError((err as Error).message); setCompare(false);
    } finally { setBusy(''); setWaiting(null); }
  }

  async function sendFeedback(run: RunRecord, rating: 'helpful' | 'problem', cat = '', text = '') {
    try {
      const f = await api.feedback(code, run.run_id, rating, cat || null, text || null);
      setStore((s) => ({ ...s, feedback: [...s.feedback.filter((x) => x.run_id !== run.run_id), f] }));
      setNotice(`${rating === 'helpful' ? 'Helpful' : 'Problem'} feedback saved for ${run.run_id} (${run.mode === 'rag' ? 'RAG' : 'baseline'}).`);
    } catch (err) { setError((err as Error).message); }
    setModal(''); setComment(''); setCategory('');
  }

  async function uploadPdf(file: File, toSpace: string) {
    setUploadError('');
    const maxMb = info?.upload_limits?.max_mb ?? 15;
    if (!/\.pdf$/i.test(file.name) && file.type !== 'application/pdf') { setUploadError('Please choose a PDF file.'); return; }
    if (file.size > maxMb * 1024 * 1024) { setUploadError(`This PDF is larger than ${maxMb} MB.`); return; }
    setUploading(true);
    try {
      const data = await file.arrayBuffer();
      const r = await api.upload(code, file);
      const u: UploadedPaper = { paper_id: newUploadId(), title: r.title, filename: file.name, pages: r.pages,
        extraction_version: r.extraction_version, uploaded_utc: new Date().toISOString(), passages: r.passages,
        pdf_sha256: await fingerprint(data) };
      const next = { ...store, uploads: [...store.uploads, u], spaces: addPaper(store.spaces, toSpace, u.paper_id) };
      if (storeSize(next) > STORAGE_LIMIT) { setUploadError('This browser has no room for another uploaded paper. Remove an uploaded paper from a space first.'); return; }
      // A copy of the PDF stays in this browser so passages can be shown in it (never on the server).
      await savePdf(u.paper_id, data);
      setStore(next);
      if (toSpace === spaceId) { setPaperId(u.paper_id); setCurrentId(''); }
    } catch (err) {
      setUploadError(`The paper was not uploaded. ${(err as Error).message}`);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = '';
    }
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
    setSpaceId(id); setCurrentId(''); setCompare(false); setNotice(''); setError(''); setModal(''); setConfirmDelete(false);
  }

  function openLibrary(id: string | null) {
    setLibraryId(id); setPaperToAdd(''); setConfirmDelete(false); setModal('papers');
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
    if (spaceId === id) openSpace(ALL);
    setLibraryId(null); setConfirmDelete(false);
  }

  function jump(id: string) {
    if (!rag || !retrieved.some((p) => p.pid === id)) return;
    setSelectedPassage(id);
    if (!passagesOpen) setPanelOpen((o) => ({ ...o, [rag.run_id]: true }));
    // after a collapsed section opens, the passage exists only on the next render
    window.setTimeout(() => document.getElementById(`passage-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), passagesOpen ? 0 : 60);
  }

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
    const label = run.mode === 'rag' ? 'RAG' : 'baseline';
    return <div className="feedback-row"><span>Was this answer helpful?</span>
      <button aria-label={`Mark ${label} answer helpful`} className={saved?.rating === 'helpful' ? 'chosen' : ''} onClick={() => sendFeedback(run, 'helpful')}><ThumbsUp size={14}/>Helpful</button>
      <button aria-label={`Report problem with ${label} answer`} className={saved?.rating === 'problem' ? 'chosen' : ''} onClick={() => { setFeedbackRun(run); setModal('feedback'); }}><ThumbsDown size={14}/>Problem</button></div>;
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

  // v1.7: the PDF view only for an upload whose answer clearly says nothing is missing, and not
  // while a new question is being answered (the panel still shows the earlier run's passages)
  const isUpload = rag?.source === 'upload';
  const pdfAllowed = !!rag && isUpload && busy !== 'rag' && pdfViewAllowed(rag.missing_status, rag.missing_text ?? null);
  const readerUpload = pdfAllowed && rag ? uploadFor(rag.paper_id) : undefined;
  const readerPassage = readerUpload ? retrieved.find((p) => p.pid === readerPid) : undefined;
  return <div className={`app-shell ${readerPassage ? 'reading-document' : ''}`}>
    <aside className="sidebar">
      <div className="brand"><img src="/favicon.svg" alt=""/><span>PaperLens<span className="brand-dot">.</span></span></div>
      <div className="workspace-label">YOUR WORKSPACE</div>
      <button className="new-chat" onClick={() => { setCurrentId('__new__'); setCompare(false); setInput(''); composer.current?.focus(); }}><Plus size={17}/>New question</button>
      <nav aria-label="Workspace">
        <button className="nav-item active" onClick={() => setModal('')}><MessageSquare size={18}/>Ask about a paper<span className="active-dot"/></button>
        <button className="nav-item" onClick={() => openLibrary(null)}><BookOpen size={18}/>Paper library<span className="nav-count">{papers.length}</span></button>
        <button className="nav-item" onClick={() => setModal('history')}><History size={18}/>Recent runs</button>
      </nav>
      <div className="sidebar-divider"/>
      <div className="workspace-label">YOUR SUBJECT SPACES</div>
      <div className="sidebar-spaces">
        <button className={`conversation ${spaceId === ALL ? 'space-active' : ''}`} onClick={() => openSpace(ALL)}><Library size={14}/><span>All PeerQA papers</span></button>
        {store.spaces.map((x) => <button key={x.id} className={`conversation ${x.id === spaceId ? 'space-active' : ''}`} onClick={() => openSpace(x.id)}><FolderOpen size={14}/><span>{x.name}</span></button>)}
        <button className="conversation" onClick={() => setModal('create-space')}><Plus size={14}/><span>Create a space</span></button>
      </div>
      <div className="workspace-label">QUESTIONS ABOUT THIS PAPER</div>
      {paperEntries.length === 0 && <p className="sidebar-empty">No questions yet.</p>}
      {paperEntries.slice(0, 6).map((e) => <button key={e.id} className={`conversation ${e.id === entry?.id ? 'current' : ''}`} onClick={() => { setCurrentId(e.id); setCompare(false); }}><MessageSquare size={14}/><span>{e.question}</span></button>)}
      <p className="sidebar-empty">Each question is answered on its own; earlier questions are not sent to the model.</p>
      <div className="sidebar-bottom">
        <div className="little-note"><div className="note-icon"><Leaf size={18}/></div><strong>Check the passages.</strong><p>An answer with citations still needs a reader who checks them.</p></div>
        <button className="nav-item" onClick={() => setModal('guide')}><CircleHelp size={17}/>How PaperLens works<ArrowUpRight size={13}/></button>
        <div className="profile"><div className="avatar">P</div><div><strong>Research prototype</strong><span>pipeline {info?.pipeline ?? 'v1'} · {info?.app ?? 'app v1.7'}</span></div><button aria-label="Open settings and records" onClick={() => setModal('settings')}><Settings2 size={17}/></button></div>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div><span className="breadcrumb">Workspace</span><ChevronRight size={13}/><span>{spaceName(spaceId, store.spaces)}</span></div><span className="demo-pill"><FlaskConical size={12}/>Research prototype{info && !info.verified ? ' · pipeline not verified' : ''}</span></header>
      <main className="main-area">
        <section className="intro"><div className="eyebrow"><span/>YOUR RESEARCH, A LITTLE CLEARER</div><h1>Big questions. <span>Checkable answers.</span></h1><p>Ask about a paper, follow the evidence, and make up your own mind.</p></section>
        <div className="space-context" data-testid="space-context"><span>{spaceId === ALL ? <Library size={16}/> : <FolderOpen size={16}/>}{spaceName(spaceId, store.spaces)}<span className="space-scope">{spaceId === ALL ? 'The 23 selected PeerQA papers' : 'Questions stay in this space · one paper per question'}</span></span><button onClick={() => openLibrary(spaceId)}>{spaceId === ALL ? 'View paper library' : 'View space library'}<ArrowUpRight size={14}/></button></div>
        <div className={`research-grid ${readerPassage ? 'with-document' : ''}`}>
          <div className="chat-column">
            {space && spacePapers.length === 0 ? <div className="space-empty"><FolderOpen size={32}/><h2>What will you explore here?</h2><p>Add papers to {space.name}, then ask about one of them. The questions you ask here stay in this space.</p><button className="subtle-button" onClick={() => openLibrary(space.id)}>Add your first paper<Plus size={14}/></button></div> : <>
            <div className="paper-selector"><div className="paper-symbol"><FileText size={20}/></div><div className="paper-select-content"><label id="paper-label">YOU’RE EXPLORING</label>
              <Select value={paperId} onValueChange={(v) => { setPaperId(v); setCurrentId(''); setCompare(false); setNotice(''); }}><SelectTrigger aria-labelledby="paper-label" className="paper-trigger"><SelectValue placeholder={busy === 'papers' ? 'Loading papers…' : 'Choose a paper'}/></SelectTrigger><SelectContent>{spacePapers.map((p) => <SelectItem key={p.paper_id} value={p.paper_id}>{p.title}</SelectItem>)}</SelectContent></Select>
              <div className="paper-meta">{paper?.uploaded ? <><span className="upload-pill" data-testid="upload-pill">Uploaded paper · not evaluated</span>{paper.pages ? <><span>•</span>{paper.pages} pages</> : null}<span>•</span>{paper.n_paragraphs} passages</> : <>PeerQA paper{paper && <><span>•</span>{paper.n_paragraphs} paragraphs</>}</>}{space && <><span>•</span>{spacePapers.length} in this space</>}{paper?.article_only && <><span>•</span>Article passages only</>}</div></div></div>

            {entry && currentId !== '__new__' ? <>
              <div className="question-block"><div className="message-label"><span className="you-avatar">Y</span><strong>You</strong><span>{entry.id}</span></div><h2>{entry.question}</h2></div>
              {rag && <div className={`answer-pair ${compare ? 'comparing' : ''}`}>
                <article className="answer-card"><div className="answer-heading"><div className="assistant-symbol"><Sparkles size={18}/></div><strong>PaperLens</strong><span className="grounded-badge"><span/>With retrieved passages</span>{rag.source === 'upload' && <span className="upload-pill" data-testid="answer-upload-label" title="Uploaded papers have no checked reference answers. Check the answer against the passages and the paper.">Uploaded paper — not evaluated</span>}</div>
                  <div className="answer-body">{renderAnswer(answerText)}</div>
                  {unknown.map((id) => <p className="warning" key={id}><AlertTriangle size={13}/>{id} was cited but was not among the retrieved passages.</p>)}
                  {missing.show && <div className={`missing-box ${rag.missing_status === 'omitted' ? 'omitted' : ''}`} data-testid="missing-box"><Info size={16}/><div><strong>{missing.title}</strong><p>{readableMath(missing.body)}</p>{rag.missing_status === 'stated' && <p className="missing-scope">This describes the {retrieved.length} retrieved passages, not necessarily the whole paper.</p>}</div></div>}
                  <div className="evidence-summary"><ShieldCheck size={15}/><span>{cited.length ? `${cited.length} passage${cited.length === 1 ? '' : 's'} cited` : 'No passages cited'}</span><span className="summary-divider"/><span>A citation shows where to look, not that the claim is correct</span></div>
                  <div className="answer-tools"><button className={`compare-button ${compare ? 'chosen' : ''}`} onClick={toggleCompare} disabled={busy === 'baseline'}>{busy === 'baseline' ? <Loader2 size={15} className="spin"/> : <Columns2 size={15}/>}{compare ? 'Hide comparison' : 'Compare with no-passages answer'}<ChevronRight size={13}/></button>
                    <button className="icon-button" aria-label="Copy raw answer" onClick={async () => { try { await navigator.clipboard.writeText(rag.answer_raw); setCopied(true); } catch { setModal('raw'); } }}>{copied ? <Check size={15}/> : <Copy size={15}/>}</button></div>
                  {feedbackControls(rag)}
                </article>
                {compare && <article className="baseline-card"><div className="baseline-label"><Columns2 size={16}/><strong>No-passages answer</strong><span>Baseline</span>{entry.rag?.source === 'upload' && <span className="upload-pill">Uploaded paper — not evaluated</span>}</div>
                  <div className="baseline-warning"><Info size={14}/>Same model, given only the paper’s title and the question. No passages were supplied.</div>
                  {entry.baseline ? <><div className="answer-body">{readableMath(entry.baseline.answer_text).split(/\n\s*\n/).map((p, i) => <p key={i}>{p}</p>)}</div>{feedbackControls(entry.baseline)}</> : <p className="loading-line" role="status"><Loader2 size={14} className="spin"/>{waitingText(busy === 'baseline' ? waiting : null, 'baseline')}</p>}
                </article>}
              </div>}
              {notice && <p className="feedback-notice" role="status"><Check size={15}/>{notice}</p>}
              {rag && <button className="run-details" onClick={() => setModal('run')}><span><Clock3 size={12}/>{rag.run_id}<span>·</span>pipeline {rag.pipeline}, {rag.app}</span><span>Run details<ArrowUpRight size={11}/></span></button>}
            </> : <div className="question-block empty-state"><h2>Ask your first question about this paper.</h2><p>PaperLens retrieves 10 paragraphs of the paper, answers only from them and shows them on the right, with what they do not contain.</p></div>}

            {busy === 'rag' && <p className="loading-line" role="status" data-testid="waiting-line"><Loader2 size={14} className="spin"/>{waitingText(waiting, 'rag')}</p>}
            {error && <p className="warning" role="alert"><AlertTriangle size={13}/>{error}</p>}
            {storageFull && <p className="warning" role="alert"><AlertTriangle size={13}/>This browser could not save your records (its storage may be full). Export your records in Settings, then remove an uploaded paper.</p>}
            <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(input); }}>
              <textarea ref={composer} aria-label="Ask a question about this paper" value={input} maxLength={600} onChange={(e) => setInput(e.target.value)} placeholder="What would you like to know about this paper?" onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(input); } }}/>
              <div><span><FileText size={13}/>Current paper<span>·</span>{info?.k ?? 10} retrieved passages</span><button aria-label="Send question" disabled={!input.trim() || Boolean(busy) || !paperId} type="submit"><ArrowUp size={19}/></button></div>
            </form>
            <p className="composer-note"><Info size={11}/>Your question, the paper’s title and the retrieved paragraphs are sent to Groq. Always check the retrieved passages. <button className="inline-link" onClick={() => setModal('privacy')}>What is sent where</button></p>
            </>}
          </div>
          {readerPassage && readerUpload ? <Suspense fallback={<aside className="pdf-reader"><p className="pdf-load-status" role="status"><Loader2 size={14} className="spin"/>Opening the PDF reader…</p></aside>}>
            <PdfReader paperId={readerUpload.paper_id} title={readerUpload.title} filename={readerUpload.filename} pdfSha={readerUpload.pdf_sha256} pageCount={readerUpload.pages}
              passage={{ pid: readerPassage.pid, pages: readerPassage.pages ?? [], text: readerPassage.text }}
              onClose={() => { const id = readerPid; setReaderPid(''); window.setTimeout(() => document.getElementById(`passage-${id}`)?.scrollIntoView({ block: 'nearest' }), 60); }}/>
          </Suspense> :
          <aside className="evidence-panel" aria-label="Retrieved passages"><div className="evidence-heading"><div><BookOpen size={18}/><h2>Retrieved passages</h2></div><span>{retrieved.length} passages</span></div>
            <p className="evidence-description">Passages retrieved for this question. Retrieval does not guarantee that they support the answer.</p>
            {rag && <p className="panel-run" data-testid="panel-run">For <span className="mono">{rag.run_id}</span>: “{rag.question}”</p>}
            {busy === 'rag' && rag && <p className="panel-pending" role="status"><Loader2 size={12} className="spin"/>Retrieving passages for your new question. Until it is answered, this section shows the passages for {rag.run_id}.</p>}
            {rag && collapsible && <div className="passages-toggle">
              {!passagesOpen && <p>The answer says the retrieved passages don’t contain some of the information, so this section starts collapsed. The passages are kept in the run record.</p>}
              <p className="passages-disclaimer" data-testid="passages-disclaimer">These retrieved passages do not necessarily answer the question.</p>
              <button className="subtle-button" aria-expanded={passagesOpen} aria-controls="passage-list" onClick={() => setPanelOpen((o) => ({ ...o, [rag.run_id]: !passagesOpen }))}>{passagesToggleLabel(retrieved.length, passagesOpen)}{passagesOpen ? <ChevronDown size={13} className="flip"/> : <ChevronDown size={13}/>}</button>
            </div>}
            {rag && isUpload && !pdfAllowed && busy !== 'rag' && retrieved.length > 0 && <p className="pdf-off-note" data-testid="pdf-off-note">The original-PDF view is off for this answer, because {rag.missing_status === 'stated' ? 'it reports missing information' : 'it does not clearly say that nothing is missing'}. This avoids showing passages in the PDF as though they support the answer.</p>}
            {passagesOpen && <>
              {retrieved.length > 0 && <div className="evidence-key"><span className="key-dot"/>Cited passages first<span className="rank-note">Then by retrieval rank</span></div>}
              <div className="passage-list" id="passage-list">{ordered.map((p) => <article id={`passage-${p.pid}`} key={`${runId}-${p.pid}`} data-pid={p.pid} className={`passage ${cited.includes(p.pid) ? 'cited' : ''} ${selectedPassage === p.pid ? 'selected-passage' : ''}`}>
                <div className="passage-header"><span className="passage-id">{p.pid}</span><span>Rank {p.rank}</span>{pageLabel(p.pages) && <span className="passage-page">{pageLabel(p.pages)}</span>}{cited.includes(p.pid) && <span className="cited-label"><Check size={11}/>Cited</span>}</div>
                <h3>{p.heading || 'Paragraph'}</h3><p>{p.text}</p>
                {readerUpload && <button className="passage-pdf-action" type="button" data-testid="open-in-pdf" onClick={() => { setSelectedPassage(p.pid); setReaderPid(p.pid); }}><FileText size={15}/>Show in the original PDF{pageLabel(p.pages) ? ` (${pageLabel(p.pages)})` : ''}</button>}</article>)}
                {retrieved.length === 0 && <p className="evidence-empty">Ask a question to see the passages retrieved for it.</p>}
              </div>
            </>}
            <div className="evidence-footer"><ShieldCheck size={13}/>Every passage supplied to the model for this answer is listed here.</div></aside>}
        </div>
      </main>
      <footer className="page-footer"><span>PaperLens research prototype · PeerQA papers (CC BY-NC-SA 4.0)</span><span>pipeline {info?.pipeline ?? 'v1'}<span className="footer-dot"/></span></footer>
    </div>

    <Dialog open={Boolean(modal)} onOpenChange={(open) => { if (!open) setModal(''); }}><DialogContent className={`demo-dialog ${modal === 'papers' ? 'spaces-dialog' : ''}`}><DialogHeader>
      <DialogTitle>{({ feedback: 'Help improve this answer', papers: libraryId === null ? 'Your paper library' : spaceName(libraryId, store.spaces), 'create-space': 'A new space for your curiosity', history: 'Recent runs', guide: 'A question, an answer and its passages', settings: 'Settings and records', run: `Run ${rag?.run_id ?? ''}`, raw: 'Unchanged raw answer', privacy: 'What is sent where' } as Record<string, string>)[modal] ?? 'PaperLens'}</DialogTitle>
      <DialogDescription>{modal === 'feedback' && feedbackRun ? `Feedback for ${feedbackRun.run_id} · ${feedbackRun.mode === 'rag' ? 'RAG' : 'baseline'}.` : modal === 'papers' ? 'Subject spaces · keep the papers for one subject and their questions together' : modal === 'create-space' ? 'Spaces are kept in this browser with your records.' : 'PaperLens research prototype'}</DialogDescription></DialogHeader>
      {modal === 'feedback' && feedbackRun && <form onSubmit={(e) => { e.preventDefault(); sendFeedback(feedbackRun, 'problem', category, comment); }}>
        <label className="field-label">What went wrong? <span>(optional)</span></label>
        <Select value={category} onValueChange={setCategory}><SelectTrigger aria-label="Problem category"><SelectValue placeholder="Choose a category"/></SelectTrigger><SelectContent>{CATEGORIES.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent></Select>
        <label className="field-label" htmlFor="feedback-comment">Anything else? <span>(optional)</span></label>
        <textarea id="feedback-comment" className="dialog-textarea" maxLength={2000} placeholder="Tell us a little more…" value={comment} onChange={(e) => setComment(e.target.value)}/>
        <button className="primary-button" type="submit">Submit feedback<ArrowUpRight size={15}/></button></form>}
      {modal === 'create-space' && <form onSubmit={(e) => { e.preventDefault(); submitSpace(); }}>
        <label className="field-label" htmlFor="space-name">Space name</label>
        <input id="space-name" className="space-input" placeholder="e.g. Readability research" maxLength={MAX_NAME} value={spaceForm.name} onChange={(e) => setSpaceForm((f) => ({ ...f, name: e.target.value }))} required/>
        <label className="field-label" htmlFor="space-description">What are you exploring? <span>(optional)</span></label>
        <textarea id="space-description" className="dialog-textarea" maxLength={300} placeholder="Give this collection a little direction…" value={spaceForm.description} onChange={(e) => setSpaceForm((f) => ({ ...f, description: e.target.value }))}/>
        <button className="primary-button" disabled={!spaceForm.name.trim()} type="submit">Create space<Plus size={15}/></button></form>}
      {modal === 'papers' && <div className="spaces-library">
        {libraryId === null ? <>
          <div className="library-intro"><div><h3>A little home for every big idea.</h3><p>Collect papers by subject. Open a space to see its papers and ask about them there.</p></div><button className="primary-button" onClick={() => setModal('create-space')}><Plus size={16}/>Create space</button></div>
          <div className="space-card-grid">
            <button className="subject-card subject-tone-0" onClick={() => setLibraryId(ALL)} aria-label="Open All PeerQA papers library"><div className="subject-icon"><Library size={25}/></div><h3>All PeerQA papers</h3><p>The papers selected from the PeerQA dataset for this prototype’s evaluation.</p><div className="subject-card-footer"><span><FileText size={13}/>{papers.length} papers</span><ArrowUpRight size={16}/></div></button>
            {store.spaces.map((x, i) => <button key={x.id} className={`subject-card subject-tone-${(i + 1) % 3}`} onClick={() => { setLibraryId(x.id); setPaperToAdd(''); setConfirmDelete(false); }} aria-label={`Open ${x.name} library`}><div className="subject-icon"><FolderOpen size={25}/></div><h3>{x.name}</h3><p>{x.description || 'Your own collection of papers and questions.'}</p><div className="subject-card-footer"><span><FileText size={13}/>{x.paper_ids.length} {x.paper_ids.length === 1 ? 'paper' : 'papers'}</span><ArrowUpRight size={16}/></div></button>)}
            <button className="subject-card create-subject" onClick={() => setModal('create-space')}><Plus size={25}/><h3>Make room for a new idea</h3><p>Create a subject space of your own.</p></button>
          </div></> : libraryId === ALL ? <>
          <button className="subtle-button" onClick={() => setLibraryId(null)}><ChevronRight className="back-arrow" size={14}/>All spaces</button>
          <div className="library-intro"><div><h3>All PeerQA papers</h3><p>{papers.length} papers selected from PeerQA (CC BY-NC-SA 4.0). Choose one to ask about.</p></div><button className="primary-button" onClick={() => openSpace(ALL)}>Ask here<MessageSquare size={15}/></button></div>
          <div className="dialog-list">{papers.map((p) => <button key={p.paper_id} onClick={() => { openSpace(ALL); setPaperId(p.paper_id); }}><FileText size={16}/><span>{p.title}{p.article_only ? ' (article passages only)' : ''}</span><ChevronRight size={15}/></button>)}</div></> : (() => {
          const lib = store.spaces.find((x) => x.id === libraryId);
          if (!lib) return <p className="dialog-empty">This space no longer exists.</p>;
          const inLib = papersIn(lib.id, store.spaces, allPapers);
          const addable = papers.filter((p) => !lib.paper_ids.includes(p.paper_id));
          const questions = store.entries.filter((e) => e.space_id === lib.id).length;
          return <>
            <button className="subtle-button" onClick={() => setLibraryId(null)}><ChevronRight className="back-arrow" size={14}/>All spaces</button>
            <div className="library-intro"><div><h3>{lib.description || 'Your own collection of papers and questions.'}</h3><p>{inLib.length} {inLib.length === 1 ? 'paper' : 'papers'} · {questions} {questions === 1 ? 'question' : 'questions'} asked in this space</p></div><button className="primary-button" onClick={() => openSpace(lib.id)}>Ask in this space<MessageSquare size={15}/></button></div>
            <div className="space-library-layout"><section>
              <h3 className="space-section-heading">Papers in this space</h3>
              {inLib.length ? inLib.map((p) => <div className="space-paper-row" key={p.paper_id}><FileText size={21}/><div><strong>{p.title}</strong><small>{p.uploaded ? `Uploaded paper · not evaluated · ${p.pages ? `${p.pages} pages · ` : ''}${p.n_paragraphs} passages` : `PeerQA paper · ${p.n_paragraphs} paragraphs`}</small></div><button className="row-remove" aria-label={`Remove ${p.title} from ${lib.name}`} onClick={() => removeFromSpace(lib.id, p.paper_id)}><X size={14}/></button></div>)
                : <div className="library-empty"><BookOpen size={30}/><h3>A fresh shelf, just for you.</h3><p>Add papers from the PeerQA library below, or upload a scientific paper of your own.</p></div>}
              {addable.length > 0 && <form className="add-paper-form" onSubmit={(e) => { e.preventDefault(); if (!paperToAdd) return; setStore((st) => ({ ...st, spaces: addPaper(st.spaces, lib.id, paperToAdd) })); setPaperToAdd(''); }}>
                <label className="field-label" id="add-paper-label">Add a PeerQA paper</label>
                <div><Select value={paperToAdd} onValueChange={setPaperToAdd}><SelectTrigger aria-labelledby="add-paper-label" className="space-input"><SelectValue placeholder="Choose a paper"/></SelectTrigger><SelectContent>{addable.map((p) => <SelectItem key={p.paper_id} value={p.paper_id}>{p.title}</SelectItem>)}</SelectContent></Select>
                <button className="primary-button" type="submit" disabled={!paperToAdd}>Add paper<Plus size={14}/></button></div></form>}
              <div className="upload-section" data-testid="upload-section">
                <h3 className="space-section-heading">Upload a scientific paper (PDF)</h3>
                <p className="upload-note">{info?.upload_notice ?? 'Uploads are meant for scientific papers; PaperLens does not check what you upload. Your PDF is processed temporarily on the server and is not stored there. The extracted text and a copy of the PDF are kept in this browser, so you can see passages in the original.'}</p>
                <p className="upload-note">One text-based PDF at a time, up to {info?.upload_limits?.max_mb ?? 15} MB and {info?.upload_limits?.max_pages ?? 40} pages. Scanned PDFs cannot be read.</p>
                <input ref={fileInput} id="upload-file" type="file" accept="application/pdf,.pdf" className="visually-hidden" aria-label="Choose a PDF to upload" onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadPdf(f, lib.id); }}/>
                <button className="primary-button" type="button" disabled={uploading} onClick={() => fileInput.current?.click()}>{uploading ? <><Loader2 size={14} className="spin"/>Reading the PDF…</> : <><Upload size={14}/>Choose a PDF</>}</button>
                {uploadError && <p className="warning" role="alert" data-testid="upload-error"><AlertTriangle size={13}/>{uploadError}</p>}
              </div>
              <div className="space-danger">{confirmDelete ? <><p>Delete “{lib.name}”? Its {questions} {questions === 1 ? 'question stays' : 'questions stay'} in your records and in the export.</p><div><button className="danger-button" onClick={() => deleteSpace(lib.id)}>Delete space</button><button className="subtle-button" onClick={() => setConfirmDelete(false)}>Keep it</button></div></> : <button className="subtle-button" onClick={() => setConfirmDelete(true)}>Delete this space</button>}</div>
            </section>
            <aside className="space-how"><Sparkles size={23}/><h3>One subject. Your papers.</h3><p>The papers and questions for one subject live together in this space.</p><div><span>01</span>Collect relevant papers</div><div><span>02</span>Ask about one paper at a time</div><div><span>03</span>Check the retrieved passages</div><p>Each answer still uses only the paper you chose; nothing comes from your other spaces.</p></aside></div>
          </>;
        })()}
      </div>}
      {modal === 'history' && <div className="dialog-list">{store.entries.length === 0 && <p className="dialog-empty">No runs yet.</p>}{store.entries.map((e) => { const gone = Boolean(e.space_id) && !store.spaces.some((x) => x.id === e.space_id); return <button key={e.id} disabled={gone} onClick={() => { setSpaceId(e.space_id ?? ALL); setPaperId(e.paper_id); setCurrentId(e.id); setCompare(false); setModal(''); }}><MessageSquare size={16}/><span>{e.id} · {e.question}<small className="run-space">{spaceName(e.space_id, store.spaces)}{gone ? ' · kept in your records and the export' : ''}</small></span><ChevronRight size={15}/></button>; })}</div>}
      {modal === 'guide' && <div className="guide-content"><h3>1. Choose a paper and ask a question</h3><p>PaperLens finds the 10 paragraphs of the paper that best match your question (BM25 retrieval) and asks a language model to answer only from them.</p><h3>2. Follow the citations</h3><p>Click a paragraph ID to highlight it. Cited paragraphs come first; the others keep their retrieval rank. A citation shows where to look; check whether the paragraph really supports the claim. A red ID was not among the retrieved paragraphs.</p><h3>3. Look at what is missing</h3><p>If the retrieved paragraphs do not contain part of the answer, PaperLens says so. That describes these paragraphs, not the whole paper. In that case the retrieved-passages section starts collapsed; open it to inspect all passages, or click a citation to jump to one.</p><h3>4. Compare and give feedback</h3><p>The no-passages answer comes from the same model with only the title and the question. Feedback is linked to each answer’s run ID. Each question is answered on its own; earlier questions are not sent.</p><h3>5. Upload a scientific paper</h3><p>In a subject space you can upload one text-based scientific-paper PDF. PaperLens extracts its text into numbered passages (with page numbers) and answers in the same way, from 10 retrieved passages. Extraction can damage formulas, symbols and tables, and answers about uploaded papers have not been evaluated, so check them against the passages and the paper.</p><h3>6. See a passage in your PDF</h3><p>For an uploaded paper, choose “Show in the original PDF” under a retrieved passage. PaperLens opens that page of your own PDF, kept in this browser, and highlights the passage where it can find it. Tables, formulas and figure text are often not highlighted, because extraction changes them; the right page still opens. A highlight shows where a passage is, not that it supports the answer. When the answer reports missing information, or does not clearly say that nothing is missing, the PDF view is off for that answer; the passages stay available as text.</p></div>}
      {modal === 'privacy' && <div className="guide-content"><p>{info?.notice}</p>{info?.upload_notice && <><h3>Uploaded papers</h3><p>{info.upload_notice}</p></>}<p>The access code limits the app to invited testers, so the free model allowance is not used up by others.</p></div>}
      {modal === 'settings' && <div className="settings-list"><div><span>Model</span><strong>{info?.model}</strong></div><div><span>Retrieved passages</span><strong>{info?.k}</strong></div><div><span>Version</span><strong>pipeline {info?.pipeline}, {info?.app}</strong></div><div><span>Pipeline files verified</span><strong>{info?.verified ? 'Yes' : 'No'}</strong></div><div><span>Records in this browser</span><strong>{store.entries.length} questions, {store.feedback.length} feedback, {store.spaces.length} spaces, {store.uploads.length} uploaded papers</strong></div>
        <button className="primary-button" onClick={() => exportStore(store, info?.app ?? 'app v1.7')}><Download size={15}/>Export records (JSON)</button>
        <p>The researcher exports these records after each session; the server does not keep them.</p>
        <button className="subtle-button" onClick={() => { setCode(''); writeCode(''); setModal(''); }}>Sign out (forget the access code)</button></div>}
      {modal === 'run' && rag && <div className="settings-list"><div><span>Mode</span><strong>RAG{entry?.baseline ? ' + no-passages comparison' : ''}</strong></div><div><span>Version</span><strong>pipeline {rag.pipeline}, {rag.app}</strong></div><div><span>Finish</span><strong>{rag.finish_reason}</strong></div><div><span>Tokens (prompt / completion)</span><strong>{String(rag.usage?.prompt_tokens ?? '–')} / {String(rag.usage?.completion_tokens ?? '–')}</strong></div>
        <h3>Question</h3><p>{rag.question}</p><h3>Retrieved IDs</h3><p className="mono">{rag.retrieved.map((p) => p.pid).join(', ')}</p><h3>Paper</h3><p>{rag.title}</p><h3>Space</h3><p>{spaceName(entry?.space_id, store.spaces)}</p>
        <button className="subtle-button" onClick={() => setModal('raw')}>View unchanged raw answer<ArrowUpRight size={13}/></button></div>}
      {modal === 'raw' && rag && <pre className="raw-answer">{rag.answer_raw}</pre>}
    </DialogContent></Dialog>
  </div>;
}
