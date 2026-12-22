import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronDown, ChevronRight, CircleHelp, Clock3, Columns2, Copy, Download, FileText, FlaskConical, History, Info, KeyRound, Leaf, Loader2, MessageSquare, Plus, Settings2, ShieldCheck, Sparkles, ThumbsDown, ThumbsUp } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { answerParts, citationIds, collapsedByDefault, missingDisplay, orderedPassages, passagesToggleLabel, readableMath, unknownCitations, waitingText, type Passage } from '@/lib/answer';
import { api, ApiError, type Info as AppInfo, type Paper, type JobStatus, type RunRecord } from '@/lib/api';
import { exportStore, loadStore, saveStore, type Entry, type Store } from '@/lib/records';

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
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { saveStore(store); }, [store]);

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

  const paper = papers.find((p) => p.paper_id === paperId);
  const paperEntries = store.entries.filter((e) => e.paper_id === paperId);
  // The chat and the retrieved-passages section always show the same entry. After "New question"
  // no entry is shown, so no earlier passages remain on screen.
  const entry = currentId === '__new__' ? undefined : (store.entries.find((e) => e.id === currentId && e.paper_id === paperId) ?? paperEntries[0]);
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
  useEffect(() => { setSelectedPassage(''); }, [runId]);

  function updateEntry(id: string, patch: Partial<Entry>) {
    setStore((s) => ({ ...s, entries: s.entries.map((e) => (e.id === id ? { ...e, ...patch } : e)) }));
  }

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy || !paperId) return;
    setBusy('rag'); setError(''); setNotice(''); setCompare(false); setCopied(false); setSelectedPassage('');
    try {
      const record = await api.ask(code, paperId, q, 'rag', setWaiting);
      const e: Entry = { id: record.run_id, paper_id: paperId, question: q, rag: record };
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
      const record = await api.ask(code, entry.paper_id, entry.question, 'baseline', setWaiting);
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

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><img src="/favicon.svg" alt=""/><span>PaperLens<span className="brand-dot">.</span></span></div>
      <div className="workspace-label">YOUR WORKSPACE</div>
      <button className="new-chat" onClick={() => { setCurrentId('__new__'); setCompare(false); setInput(''); composer.current?.focus(); }}><Plus size={17}/>New question</button>
      <nav aria-label="Workspace">
        <button className="nav-item active" onClick={() => setModal('')}><MessageSquare size={18}/>Ask about a paper<span className="active-dot"/></button>
        <button className="nav-item" onClick={() => setModal('papers')}><BookOpen size={18}/>Paper library<span className="nav-count">{papers.length}</span></button>
        <button className="nav-item" onClick={() => setModal('history')}><History size={18}/>Recent runs</button>
      </nav>
      <div className="sidebar-divider"/>
      <div className="workspace-label">QUESTIONS ABOUT THIS PAPER</div>
      {paperEntries.length === 0 && <p className="sidebar-empty">No questions yet.</p>}
      {paperEntries.slice(0, 6).map((e) => <button key={e.id} className={`conversation ${e.id === entry?.id ? 'current' : ''}`} onClick={() => { setCurrentId(e.id); setCompare(false); }}><MessageSquare size={14}/><span>{e.question}</span></button>)}
      <p className="sidebar-empty">Each question is answered on its own; earlier questions are not sent to the model.</p>
      <div className="sidebar-bottom">
        <div className="little-note"><div className="note-icon"><Leaf size={18}/></div><strong>Check the passages.</strong><p>An answer with citations still<br/>needs a reader who checks them.</p></div>
        <button className="nav-item" onClick={() => setModal('guide')}><CircleHelp size={17}/>How PaperLens works<ArrowUpRight size={13}/></button>
        <div className="profile"><div className="avatar">P</div><div><strong>Research prototype</strong><span>pipeline {info?.pipeline ?? 'v1'} · {info?.app ?? 'app v1.2'}</span></div><button aria-label="Open settings and records" onClick={() => setModal('settings')}><Settings2 size={17}/></button></div>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div><span className="breadcrumb">Workspace</span><ChevronRight size={13}/><span>Ask about a paper</span></div><span className="demo-pill"><FlaskConical size={12}/>Research prototype{info && !info.verified ? ' · pipeline not verified' : ''}</span></header>
      <main className="main-area">
        <section className="intro"><div className="eyebrow"><span/>YOUR RESEARCH, A LITTLE CLEARER</div><h1>Big questions. <span>Checkable answers.</span></h1><p>Ask about a paper, follow the evidence, and make up your own mind.</p></section>
        <div className="research-grid">
          <div className="chat-column">
            <div className="paper-selector"><div className="paper-symbol"><FileText size={20}/></div><div className="paper-select-content"><label id="paper-label">YOU’RE EXPLORING</label>
              <Select value={paperId} onValueChange={(v) => { setPaperId(v); setCurrentId(''); setCompare(false); setNotice(''); }}><SelectTrigger aria-labelledby="paper-label" className="paper-trigger"><SelectValue placeholder={busy === 'papers' ? 'Loading papers…' : 'Choose a paper'}/></SelectTrigger><SelectContent>{papers.map((p) => <SelectItem key={p.paper_id} value={p.paper_id}>{p.title}</SelectItem>)}</SelectContent></Select>
              <div className="paper-meta">PeerQA paper{paper && <><span>•</span>{paper.n_paragraphs} paragraphs</>}{paper?.article_only && <><span>•</span>Article passages only</>}</div></div></div>

            {entry && currentId !== '__new__' ? <>
              <div className="question-block"><div className="message-label"><span className="you-avatar">Y</span><strong>You</strong><span>{entry.id}</span></div><h2>{entry.question}</h2></div>
              {rag && <div className={`answer-pair ${compare ? 'comparing' : ''}`}>
                <article className="answer-card"><div className="answer-heading"><div className="assistant-symbol"><Sparkles size={18}/></div><strong>PaperLens</strong><span className="grounded-badge"><span/>With retrieved passages</span></div>
                  <div className="answer-body">{renderAnswer(answerText)}</div>
                  {unknown.map((id) => <p className="warning" key={id}><AlertTriangle size={13}/>{id} was cited but was not among the retrieved passages.</p>)}
                  {missing.show && <div className={`missing-box ${rag.missing_status === 'omitted' ? 'omitted' : ''}`} data-testid="missing-box"><Info size={16}/><div><strong>{missing.title}</strong><p>{readableMath(missing.body)}</p>{rag.missing_status === 'stated' && <p className="missing-scope">This describes the {retrieved.length} retrieved passages, not necessarily the whole paper.</p>}</div></div>}
                  <div className="evidence-summary"><ShieldCheck size={15}/><span>{cited.length ? `${cited.length} passage${cited.length === 1 ? '' : 's'} cited` : 'No passages cited'}</span><span className="summary-divider"/><span>A citation shows where to look, not that the claim is correct</span></div>
                  <div className="answer-tools"><button className={`compare-button ${compare ? 'chosen' : ''}`} onClick={toggleCompare} disabled={busy === 'baseline'}>{busy === 'baseline' ? <Loader2 size={15} className="spin"/> : <Columns2 size={15}/>}{compare ? 'Hide comparison' : 'Compare with no-passages answer'}<ChevronRight size={13}/></button>
                    <button className="icon-button" aria-label="Copy raw answer" onClick={async () => { try { await navigator.clipboard.writeText(rag.answer_raw); setCopied(true); } catch { setModal('raw'); } }}>{copied ? <Check size={15}/> : <Copy size={15}/>}</button></div>
                  {feedbackControls(rag)}
                </article>
                {compare && <article className="baseline-card"><div className="baseline-label"><Columns2 size={16}/><strong>No-passages answer</strong><span>Baseline</span></div>
                  <div className="baseline-warning"><Info size={14}/>Same model, given only the paper’s title and the question. No passages were supplied.</div>
                  {entry.baseline ? <><div className="answer-body">{readableMath(entry.baseline.answer_text).split(/\n\s*\n/).map((p, i) => <p key={i}>{p}</p>)}</div>{feedbackControls(entry.baseline)}</> : <p className="loading-line" role="status"><Loader2 size={14} className="spin"/>{waitingText(busy === 'baseline' ? waiting : null, 'baseline')}</p>}
                </article>}
              </div>}
              {notice && <p className="feedback-notice" role="status"><Check size={15}/>{notice}</p>}
              {rag && <button className="run-details" onClick={() => setModal('run')}><span><Clock3 size={12}/>{rag.run_id}<span>·</span>pipeline {rag.pipeline}, {rag.app}</span><span>Run details<ArrowUpRight size={11}/></span></button>}
            </> : <div className="question-block empty-state"><h2>Ask your first question about this paper.</h2><p>PaperLens retrieves 10 paragraphs of the paper, answers only from them and shows them on the right, with what they do not contain.</p></div>}

            {busy === 'rag' && <p className="loading-line" role="status" data-testid="waiting-line"><Loader2 size={14} className="spin"/>{waitingText(waiting, 'rag')}</p>}
            {error && <p className="warning" role="alert"><AlertTriangle size={13}/>{error}</p>}
            <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(input); }}>
              <textarea ref={composer} aria-label="Ask a question about this paper" value={input} maxLength={600} onChange={(e) => setInput(e.target.value)} placeholder="What would you like to know about this paper?" onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(input); } }}/>
              <div><span><FileText size={13}/>Current paper<span>·</span>{info?.k ?? 10} retrieved passages</span><button aria-label="Send question" disabled={!input.trim() || Boolean(busy) || !paperId} type="submit"><ArrowUp size={19}/></button></div>
            </form>
            <p className="composer-note"><Info size={11}/>Your question, the paper’s title and the retrieved paragraphs are sent to Groq. Always check the retrieved passages. <button className="inline-link" onClick={() => setModal('privacy')}>What is sent where</button></p>
          </div>
          <aside className="evidence-panel" aria-label="Retrieved passages"><div className="evidence-heading"><div><BookOpen size={18}/><h2>Retrieved passages</h2></div><span>{retrieved.length} passages</span></div>
            <p className="evidence-description">Passages retrieved for this question. Retrieval does not guarantee that they support the answer.</p>
            {rag && <p className="panel-run" data-testid="panel-run">For <span className="mono">{rag.run_id}</span>: “{rag.question}”</p>}
            {busy === 'rag' && rag && <p className="panel-pending" role="status"><Loader2 size={12} className="spin"/>Retrieving passages for your new question. Until it is answered, this section shows the passages for {rag.run_id}.</p>}
            {rag && collapsible && <div className="passages-toggle">
              {!passagesOpen && <p>The answer says the retrieved passages don’t contain some of the information, so this section starts collapsed. The passages are kept in the run record.</p>}
              <button className="subtle-button" aria-expanded={passagesOpen} aria-controls="passage-list" onClick={() => setPanelOpen((o) => ({ ...o, [rag.run_id]: !passagesOpen }))}>{passagesToggleLabel(retrieved.length, passagesOpen)}{passagesOpen ? <ChevronDown size={13} className="flip"/> : <ChevronDown size={13}/>}</button>
            </div>}
            {passagesOpen && <>
              {retrieved.length > 0 && <div className="evidence-key"><span className="key-dot"/>Cited passages first<span className="rank-note">Then by retrieval rank</span></div>}
              <div className="passage-list" id="passage-list">{ordered.map((p) => <article id={`passage-${p.pid}`} key={`${runId}-${p.pid}`} data-pid={p.pid} className={`passage ${cited.includes(p.pid) ? 'cited' : ''} ${selectedPassage === p.pid ? 'selected-passage' : ''}`}>
                <div className="passage-header"><span className="passage-id">{p.pid}</span><span>Rank {p.rank}</span>{cited.includes(p.pid) && <span className="cited-label"><Check size={11}/>Cited</span>}</div>
                <h3>{p.heading || 'Paragraph'}</h3><p>{p.text}</p></article>)}
                {retrieved.length === 0 && <p className="evidence-empty">Ask a question to see the passages retrieved for it.</p>}
              </div>
            </>}
            <div className="evidence-footer"><ShieldCheck size={13}/>Every passage supplied to the model for this answer is listed here.</div></aside>
        </div>
      </main>
      <footer className="page-footer"><span>PaperLens research prototype · PeerQA papers (CC BY-NC-SA 4.0)</span><span>pipeline {info?.pipeline ?? 'v1'}<span className="footer-dot"/></span></footer>
    </div>

    <Dialog open={Boolean(modal)} onOpenChange={(open) => { if (!open) setModal(''); }}><DialogContent className="demo-dialog"><DialogHeader>
      <DialogTitle>{({ feedback: 'Help improve this answer', papers: 'Paper library', history: 'Recent runs', guide: 'A question, an answer and its passages', settings: 'Settings and records', run: `Run ${rag?.run_id ?? ''}`, raw: 'Unchanged raw answer', privacy: 'What is sent where' } as Record<string, string>)[modal] ?? 'PaperLens'}</DialogTitle>
      <DialogDescription>{modal === 'feedback' && feedbackRun ? `Feedback for ${feedbackRun.run_id} · ${feedbackRun.mode === 'rag' ? 'RAG' : 'baseline'}.` : 'PaperLens research prototype'}</DialogDescription></DialogHeader>
      {modal === 'feedback' && feedbackRun && <form onSubmit={(e) => { e.preventDefault(); sendFeedback(feedbackRun, 'problem', category, comment); }}>
        <label className="field-label">What went wrong? <span>(optional)</span></label>
        <Select value={category} onValueChange={setCategory}><SelectTrigger aria-label="Problem category"><SelectValue placeholder="Choose a category"/></SelectTrigger><SelectContent>{CATEGORIES.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent></Select>
        <label className="field-label" htmlFor="feedback-comment">Anything else? <span>(optional)</span></label>
        <textarea id="feedback-comment" className="dialog-textarea" maxLength={2000} placeholder="Tell us a little more…" value={comment} onChange={(e) => setComment(e.target.value)}/>
        <button className="primary-button" type="submit">Submit feedback<ArrowUpRight size={15}/></button></form>}
      {modal === 'papers' && <div className="dialog-list">{papers.map((p) => <button key={p.paper_id} onClick={() => { setPaperId(p.paper_id); setCurrentId(''); setCompare(false); setModal(''); }}><FileText size={16}/><span>{p.title}{p.article_only ? ' (article passages only)' : ''}</span><ChevronRight size={15}/></button>)}</div>}
      {modal === 'history' && <div className="dialog-list">{store.entries.length === 0 && <p className="dialog-empty">No runs yet.</p>}{store.entries.map((e) => <button key={e.id} onClick={() => { setPaperId(e.paper_id); setCurrentId(e.id); setCompare(false); setModal(''); }}><MessageSquare size={16}/><span>{e.id} · {e.question}</span><ChevronRight size={15}/></button>)}</div>}
      {modal === 'guide' && <div className="guide-content"><h3>1. Choose a paper and ask a question</h3><p>PaperLens finds the 10 paragraphs of the paper that best match your question (BM25 retrieval) and asks a language model to answer only from them.</p><h3>2. Follow the citations</h3><p>Click a paragraph ID to highlight it. Cited paragraphs come first; the others keep their retrieval rank. A citation shows where to look; check whether the paragraph really supports the claim. A red ID was not among the retrieved paragraphs.</p><h3>3. Look at what is missing</h3><p>If the retrieved paragraphs do not contain part of the answer, PaperLens says so. That describes these paragraphs, not the whole paper. In that case the retrieved-passages section starts collapsed; open it to inspect all passages, or click a citation to jump to one.</p><h3>4. Compare and give feedback</h3><p>The no-passages answer comes from the same model with only the title and the question. Feedback is linked to each answer’s run ID. Each question is answered on its own; earlier questions are not sent.</p></div>}
      {modal === 'privacy' && <div className="guide-content"><p>{info?.notice}</p><p>The access code limits the app to invited testers, so the free model allowance is not used up by others.</p></div>}
      {modal === 'settings' && <div className="settings-list"><div><span>Model</span><strong>{info?.model}</strong></div><div><span>Retrieved passages</span><strong>{info?.k}</strong></div><div><span>Version</span><strong>pipeline {info?.pipeline}, {info?.app}</strong></div><div><span>Pipeline files verified</span><strong>{info?.verified ? 'Yes' : 'No'}</strong></div><div><span>Records in this browser</span><strong>{store.entries.length} questions, {store.feedback.length} feedback</strong></div>
        <button className="primary-button" onClick={() => exportStore(store, info?.app ?? 'app v1.2')}><Download size={15}/>Export records (JSON)</button>
        <p>The researcher exports these records after each session; the server does not keep them.</p>
        <button className="subtle-button" onClick={() => { setCode(''); writeCode(''); setModal(''); }}>Sign out (forget the access code)</button></div>}
      {modal === 'run' && rag && <div className="settings-list"><div><span>Mode</span><strong>RAG{entry?.baseline ? ' + no-passages comparison' : ''}</strong></div><div><span>Version</span><strong>pipeline {rag.pipeline}, {rag.app}</strong></div><div><span>Finish</span><strong>{rag.finish_reason}</strong></div><div><span>Tokens (prompt / completion)</span><strong>{String(rag.usage?.prompt_tokens ?? '–')} / {String(rag.usage?.completion_tokens ?? '–')}</strong></div>
        <h3>Question</h3><p>{rag.question}</p><h3>Retrieved IDs</h3><p className="mono">{rag.retrieved.map((p) => p.pid).join(', ')}</p><h3>Paper</h3><p>{rag.title}</p>
        <button className="subtle-button" onClick={() => setModal('raw')}>View unchanged raw answer<ArrowUpRight size={13}/></button></div>}
      {modal === 'raw' && rag && <pre className="raw-answer">{rag.answer_raw}</pre>}
    </DialogContent></Dialog>
  </div>;
}
