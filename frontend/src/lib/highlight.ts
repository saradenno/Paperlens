// The closest matching sentence in a cited passage (app v1.8). Display only, in the browser: no
// model call and no change to retrieval. It marks the sentence (or two) in a cited passage that
// shares the most words and numbers with the claim that cites it. A shared word is not proof of
// support, so the interface labels it as automatic and asks the reader to check the whole passage.
import { answerParts } from './answer';

const STOP = new Set(('a an the of in on at to for and or but so is are was were be been by with from as that this these ' +
  'those it its their our we they not no all only each than which who whom had has have more most into about between').split(' '));

/** Content words and numbers, lower case; a plural "s" is dropped so "annotators" matches "annotator". */
export function contentWords(s: string): Set<string> {
  const found = s.toLowerCase().match(/\d[\d.,]*%?|[a-z][a-z-]+/g) ?? [];
  return new Set(found.map((w) => (/^\d/.test(w) ? w.replace(/[.,]+$/, '') : w.replace(/s$/, ''))).filter((w) => !STOP.has(w)));
}

/** Sentences with their start and end offsets in the text. "et al." does not end a sentence. */
export function sentenceSpans(text: string): { start: number; end: number; text: string }[] {
  const spans: { start: number; end: number; text: string }[] = [];
  const re = /(?<=[.!?;])(?<!al\.)\s+(?=[A-Za-z(\[])/g;
  let start = 0;
  for (const m of text.matchAll(re)) {
    spans.push({ start, end: m.index!, text: text.slice(start, m.index) });
    start = m.index! + m[0].length;
  }
  if (start < text.length) spans.push({ start, end: text.length, text: text.slice(start) });
  return spans.filter((s) => s.text.trim());
}

/** The sentence (or two near-equal sentences) of a passage that best match a claim; numbers count double.
 *  A sentence needs at least two shared words or one shared number. */
export function closestSentences(claim: string, text: string): { start: number; end: number }[] {
  const c = contentWords(claim);
  const scored = sentenceSpans(text).map((s) => {
    let nums = 0, words = 0;
    for (const w of contentWords(s.text)) if (c.has(w)) { if (/^\d/.test(w)) nums++; else words++; }
    return { ...s, score: words + 2 * nums, ok: words >= 2 || nums >= 1 };
  }).filter((s) => s.ok).sort((a, b) => b.score - a.score || a.start - b.start);
  if (!scored.length) return [];
  return scored.slice(0, 2).filter((s, i) => i === 0 || s.score >= scored[0].score * 0.85)
    .map(({ start, end }) => ({ start, end })).sort((a, b) => a.start - b.start);
}

/** For each cited paragraph ID, the answer sentences that cite it. */
export function claimsByPassage(answer: string): Map<string, string[]> {
  const out = new Map<string, string[]>();
  let since = '', last = '';
  for (const part of answerParts(answer)) {
    if (part.kind === 'text') { since += part.text; continue; }
    const sentences = since.split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter(Boolean);
    let claim = (sentences[sentences.length - 1] ?? '').replace(/^[,;:.\s]+/, '');
    if (claim.split(/\s+/).filter(Boolean).length < 3) claim = last;  // [P1] [P2]: the same claim
    for (const id of part.ids) if (claim) out.set(id, [...(out.get(id) ?? []), claim]);
    last = claim; since = '';
  }
  return out;
}

/** Character ranges to mark as the closest sentence in one cited passage. */
export function autoRanges(answer: string, pid: string, text: string): { start: number; end: number }[] {
  const claims = claimsByPassage(answer).get(pid) ?? [];
  const ranges = claims.flatMap((c) => closestSentences(c, text));
  const seen = new Set<number>();
  return ranges.filter((r) => !seen.has(r.start) && seen.add(r.start)).sort((a, b) => a.start - b.start);
}

export type Piece = { text: string; auto: boolean; autoStart: boolean; notes: string[] };

/** Splits a passage into pieces for display: inside or outside an automatic sentence, and covered
 *  by which of the reader's own marks (note IDs). Marks are found by their quoted text. */
export function passagePieces(text: string, auto: { start: number; end: number }[], marks: { id: string; quote: string }[]): Piece[] {
  const markRanges = marks.map((m) => ({ id: m.id, start: m.quote ? text.indexOf(m.quote) : -1, len: m.quote.length }))
    .filter((m) => m.start >= 0 && m.len > 0).map((m) => ({ id: m.id, start: m.start, end: m.start + m.len }));
  const cuts = new Set<number>([0, text.length]);
  for (const r of [...auto, ...markRanges]) { cuts.add(r.start); cuts.add(r.end); }
  const points = [...cuts].sort((a, b) => a - b);
  const pieces: Piece[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i], b = points[i + 1];
    if (a === b) continue;
    const inAuto = auto.find((r) => r.start <= a && b <= r.end);
    pieces.push({ text: text.slice(a, b), auto: Boolean(inAuto), autoStart: Boolean(inAuto && inAuto.start === a),
      notes: markRanges.filter((r) => r.start <= a && b <= r.end).map((r) => r.id) });
  }
  return pieces;
}
