// Finding an extracted passage on a page of the original PDF (app v1.6), so the reader can
// highlight it. Pure functions, no PDF library: the reader passes in PDF.js text items.
//
// Extraction B changes some text (lost ligatures such as "scientic", joined hyphenation,
// removed page headers), so an exact search would often fail. Instead the passage's words are
// matched in order against the page's words, allowing small gaps. A passage counts as found on a
// page only when a run of at least MIN_RUN consecutive passage words matches there; otherwise the
// reader says it could not highlight the passage rather than guessing.

export type TextItem = { str: string; transform: number[]; width: number; height: number };
export type PageWord = { word: string; item: number };
export type Located = { items: number[]; matchedItems: number[]; matchedWords: number; passageWords: number; firstWord: number; lastWord: number };

export const MIN_RUN = 4;
const LOOKAHEAD = 6;

/** Lower-case word, with ligature and hyphen differences removed so "fi"/"ﬁ"/"" compare equal. */
export function norm(w: string): string {
  return w.normalize('NFKD').toLowerCase()
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]/g, '')
    .replace(/fi|fl|ff/g, '');
}

export function words(text: string): string[] {
  return text.split(/\s+/).map(norm).filter((w) => w.length >= 2);
}

export function pageWords(items: TextItem[]): PageWord[] {
  const out: PageWord[] = [];
  items.forEach((it, i) => { for (const w of words(it.str)) out.push({ word: w, item: i }); });
  // Hyphenated line breaks ("experi-" + "ment") become one word, as in the extracted text.
  for (let k = out.length - 2; k >= 0; k--) {
    const raw = items[out[k].item].str.trimEnd();
    if (raw.endsWith('-') && out[k].item !== out[k + 1].item) {
      out.splice(k, 2, { word: out[k].word + out[k + 1].word, item: out[k].item }, { word: '', item: out[k + 1].item });
    }
  }
  return out;
}

/** The longest stretch of the passage that matches the page in order; null if no run of MIN_RUN words. */
export function locate(passage: string, items: TextItem[]): Located | null {
  const P = words(passage);
  const W = pageWords(items);
  if (P.length === 0 || W.length === 0) return null;
  let best: Located | null = null;
  const tried = new Set<string>();
  for (let start = 0; start < W.length; start++) {
    // find where a run of MIN_RUN consecutive passage words begins at page word `start`
    for (let p0 = 0; p0 < P.length; p0++) {
      if (W[start].word !== P[p0]) continue;
      let run = 1;
      while (run < MIN_RUN && start + run < W.length && p0 + run < P.length && W[start + run].word === P[p0 + run]) run++;
      if (run < Math.min(MIN_RUN, P.length)) continue;
      const key = `${start}:${p0}`;
      if (tried.has(key)) continue;
      tried.add(key);
      // extend forward, allowing small gaps on either side
      let w = start + run, p = p0 + run, matched = run, lastW = start + run - 1, lastP = p0 + run - 1;
      const hitItems = new Set<number>();
      for (let k = 0; k < run; k++) hitItems.add(W[start + k].item);
      while (p < P.length && w < W.length) {
        let hit = -1;
        for (let d = 0; d <= LOOKAHEAD && w + d < W.length; d++) if (W[w + d].word === P[p]) { hit = w + d; break; }
        if (hit >= 0) { matched++; lastW = hit; lastP = p; w = hit + 1; p++; hitItems.add(W[hit].item); continue; }
        p++;
        if (p - lastP > LOOKAHEAD) {
          // a larger gap (an inline formula, a footnote marker): re-anchor on the next run of
          // MIN_RUN words a little further on, in the same order
          const re = reanchor(P, W, lastP + 1, lastW + 1);
          if (!re) break;
          matched += MIN_RUN; lastW = re.w + MIN_RUN - 1; lastP = re.p + MIN_RUN - 1; w = lastW + 1; p = lastP + 1;
          for (let k = 0; k < MIN_RUN; k++) hitItems.add(W[re.w + k].item);
        }
      }
      const cand: Located = { items: fill(items, [...hitItems].sort((x, y) => x - y)), matchedItems: [...hitItems], matchedWords: matched, passageWords: P.length, firstWord: p0, lastWord: lastP };
      if (!best || cand.matchedWords > best.matchedWords) best = cand;
      break;
    }
  }
  return best;
}

function reanchor(P: string[], W: PageWord[], pFrom: number, wFrom: number): { p: number; w: number } | null {
  for (let p = pFrom; p < Math.min(P.length - MIN_RUN + 1, pFrom + 40); p++) {
    for (let w = wFrom; w < Math.min(W.length - MIN_RUN + 1, wFrom + 120); w++) {
      let k = 0;
      while (k < MIN_RUN && W[w + k].word === P[p + k]) k++;
      if (k === MIN_RUN) return { p, w };
    }
  }
  return null;
}

/** Matched items plus the unmatched items between two matched ones that lie vertically between them
 * (a line whose words differ after extraction), but not items drawn elsewhere on the page. */
function fill(items: TextItem[], hits: number[]): number[] {
  const out = new Set(hits);
  for (let k = 0; k + 1 < hits.length; k++) {
    const a = hits[k], b = hits[k + 1];
    const ya = items[a].transform[5], yb = items[b].transform[5];
    const lo = Math.min(ya, yb) - 2, hi = Math.max(ya, yb) + 2;
    for (let i = a + 1; i < b; i++) { const y = items[i].transform[5]; if (y >= lo && y <= hi) out.add(i); }
  }
  return [...out].sort((x, y) => x - y);
}

/** Whether a located stretch is good enough to highlight: enough of the passage's part on this page. */
export function acceptable(loc: Located | null, multiPage: boolean): boolean {
  if (!loc) return false;
  if (multiPage) return loc.matchedWords >= 8 || loc.matchedWords >= 0.25 * loc.passageWords;
  return loc.matchedWords >= Math.min(8, loc.passageWords) && loc.matchedWords >= 0.5 * loc.passageWords;
}

/** Rectangles (PDF user space) of the given items, merged per line. */
export function itemRects(items: TextItem[], ids: number[]): [number, number, number, number][] {
  const rects = ids.map((i) => items[i]).filter((it) => it && it.str.trim() && it.width > 0).map((it) => {
    const [a, b, , d, x, y] = it.transform;
    const h = it.height || Math.hypot(b, d) || Math.abs(a);
    return [x, y - h * 0.22, x + it.width, y + h * 0.95] as [number, number, number, number];
  });
  const lines: [number, number, number, number][] = [];
  for (const r of rects) {
    const same = lines.find((l) => Math.abs(l[1] - r[1]) < 2 && r[0] <= l[2] + 12 && r[2] >= l[0] - 12);
    if (same) { same[0] = Math.min(same[0], r[0]); same[2] = Math.max(same[2], r[2]); same[1] = Math.min(same[1], r[1]); same[3] = Math.max(same[3], r[3]); }
    else lines.push([...r]);
  }
  return lines;
}
