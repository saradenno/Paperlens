// Display helpers for answers. They never change the saved raw answer.

export type Passage = { pid: string; rank: number; heading: string | null; text: string; cited?: boolean; pages?: number[] };
export type MissingStatus = 'nothing' | 'stated' | 'omitted' | null;

const CITATION = /\[(P\d+(?:\s*[,;]\s*P\d+)*)\]|【(P\d+(?:\s*[,;]\s*P\d+)*)】/g;

/** Paragraph IDs cited in an answer, in order of first use; both [P74] and 【P74】 count. */
export function citationIds(answer: string): string[] {
  const ids: string[] = [];
  for (const m of answer.matchAll(CITATION)) {
    for (const id of (m[1] ?? m[2]).split(/\s*[,;]\s*/)) if (!ids.includes(id)) ids.push(id);
  }
  return ids;
}

/** Cited IDs that were not among the supplied passages. */
export function unknownCitations(answer: string, supplied: Passage[]): string[] {
  return citationIds(answer).filter((id) => !supplied.some((p) => p.pid === id));
}

/** Cited passages first, then the others, each group in retrieval rank order. */
export function orderedPassages(answer: string, supplied: Passage[]): Passage[] {
  const cited = citationIds(answer);
  return [...supplied].sort((a, b) => Number(cited.includes(b.pid)) - Number(cited.includes(a.pid)) || a.rank - b.rank);
}

/** Split an answer into text and citation parts for rendering. */
export type AnswerPart = { kind: 'text'; text: string } | { kind: 'cite'; ids: string[]; raw: string };
export function answerParts(answer: string): AnswerPart[] {
  const parts: AnswerPart[] = [];
  let last = 0;
  for (const m of answer.matchAll(CITATION)) {
    if (m.index! > last) parts.push({ kind: 'text', text: answer.slice(last, m.index) });
    parts.push({ kind: 'cite', ids: (m[1] ?? m[2]).split(/\s*[,;]\s*/), raw: m[0] });
    last = m.index! + m[0].length;
  }
  if (last < answer.length) parts.push({ kind: 'text', text: answer.slice(last) });
  return parts;
}

/** Make simple LaTeX notation readable, for display only: \([-0.1,\,0.1]\) -> [-0.1, 0.1]. */
export function readableMath(text: string): string {
  return text
    .replace(/\\\(|\\\)|\\\[|\\\]/g, '')
    .replace(/\\[,;:! ]/g, ' ')
    .replace(/\\(min|max|log|exp|sum)\b/g, '$1')
    .replace(/\\times/g, '×').replace(/\\leq?\b/g, '≤').replace(/\\geq?\b/g, '≥').replace(/\\approx/g, '≈')
    .replace(/\\pm/g, '±').replace(/\\cdot/g, '·').replace(/\\%/g, '%')
    .replace(/_\{([^{}]*)\}/g, '_$1').replace(/\^\{([^{}]*)\}/g, '^$1')
    .replace(/ {2,}/g, ' ');
}

/** What the "What's missing" display shows for each state. 'nothing' shows no box;
 *  'omitted' (no line at all) is a distinct state and is never shown as "nothing missing". */
export function missingDisplay(status: MissingStatus, text: string | null): { show: boolean; title: string; body: string } {
  if (status === 'stated') return { show: true, title: 'What the retrieved passages don’t contain', body: text ?? '' };
  if (status === 'omitted') return { show: true, title: 'What’s missing: not specified by the model', body: 'The answer did not say whether the retrieved passages lack any of the information. Check the passages yourself.' };
  return { show: false, title: '', body: '' };
}

/** The retrieved-passages section starts collapsed only when the answer itself names missing
 *  information. No model call or relevance score is used; 'omitted' and 'nothing' stay open. */
export function collapsedByDefault(status: MissingStatus): boolean {
  return status === 'stated';
}

/** App v1.7: the original-PDF view is offered only when the answer clearly says that nothing
 *  is missing. When the answer reports missing information, when the "What's missing" line is
 *  absent ('omitted') or when it is contradictory or unclear (for example "Nothing, but …"),
 *  the PDF button and highlighting are off, so passages are not shown in the PDF as though they
 *  support the answer. An omitted line is never read as "nothing is missing". Interface only:
 *  retrieval, model inputs and extraction B are unchanged. */
export function pdfViewAllowed(status: MissingStatus, text: string | null): boolean {
  if (status !== 'nothing') return false;
  const t = (text ?? '').toLowerCase().replace(/[*_`"'‘’“”]/g, '').replace(/\s+/g, ' ').trim().replace(/[.!]+$/, '').trim();
  const m = /^nothing(?:\s*[-–—:,.;]\s*|\s+|$)(.*)$/.exec(t);
  if (!m) return false;
  // what may follow "Nothing": only phrases that confirm the passages answer the question (the v1
  // format is "Nothing - the passages answer the question."); anything else counts as unclear
  return CONFIRMS_NOTHING.test(m[1].trim());
}

const CONFIRMS_NOTHING = /^(?:|(?:is )?missing(?: from (?:the|these) (?:retrieved )?passages)?|(?:the|these) (?:retrieved )?passages (?:fully |fully and directly |directly )?answer (?:the|this) question|(?:the )?question (?:is )?(?:fully )?answered(?: fully)?|(?:the|these) (?:retrieved )?passages contain all (?:the )?(?:needed |required )?information)$/;

export function passagesToggleLabel(count: number, open: boolean): string {
  if (open) return 'Hide the retrieved passages';
  return `View the ${count} retrieved passage${count === 1 ? '' : 's'}`;
}

/** What the interface says while a question waits. Questions from all testers share one queue. */
export function waitingText(s: { state: string; position?: number; wait_s?: number; retry_number?: number; max_retries?: number } | null,
  mode: 'rag' | 'baseline'): string {
  const working = mode === 'rag' ? 'Retrieving paragraphs and asking the model…' : 'Asking without passages…';
  if (!s || s.state === 'running') return working;
  if (s.state === 'queued') {
    if (!s.position || s.position <= 1) return working;
    const ahead = s.position - 1;
    return `Waiting to answer your question: ${ahead} question${ahead === 1 ? '' : 's'} ahead of yours. PaperLens answers questions from all testers one at a time.`;
  }
  if (s.state === 'waiting_rate_limit') {
    const secs = Math.max(1, Math.round(s.wait_s ?? 0));
    return `Waiting to answer your question: Groq's free limit asked PaperLens to wait about ${secs} second${secs === 1 ? '' : 's'} (retry ${s.retry_number ?? 1} of ${s.max_retries ?? 2}).`;
  }
  return working;
}
