import { describe, expect, it } from 'vitest';
import { autoRanges, claimsByPassage, closestSentences, passagePieces, sentenceSpans } from '../lib/highlight';
import { edgeLength, expandToWords, filterNotes, makeNote, notesMarkdown, sortNotes } from '../lib/notes';
import { displayTitle } from '../lib/titles';
import { partRead } from '../lib/uploads';
import { renameSpace, createSpace } from '../lib/spaces';

const P39 = 'A total of 335 sentences were excluded. A random sample of 100 of these were used in the survey. ' +
  'Six of the annotators were native English speakers; all were either current or former PhD students.';

describe('closest matching sentence (display only)', () => {
  it('splits sentences with their offsets, and keeps "et al." inside a sentence', () => {
    const s = sentenceSpans('As Smith et al. show, it works. Then it stops.');
    expect(s.map((x) => x.text)).toEqual(['As Smith et al. show, it works.', 'Then it stops.']);
  });
  it('finds the sentence that shares the most words and numbers with the claim', () => {
    const [r] = closestSentences('The survey used a random sample of 100 sentences', P39);
    expect(P39.slice(r.start, r.end)).toBe('A random sample of 100 of these were used in the survey.');
  });
  it('marks nothing when no sentence shares two words or a number', () => {
    expect(closestSentences('Completely unrelated claim about weather', P39)).toEqual([]);
  });
  it('links each citation to the answer sentence before it', () => {
    const c = claimsByPassage('In the pilot all three annotators were native speakers [P33], and in the main evaluation six of nine were [P39].');
    expect(c.get('P33')![0]).toMatch(/^In the pilot/);
    expect(c.get('P39')![0]).toBe('and in the main evaluation six of nine were');
  });
  it('gives ranges for one cited passage, and pieces that keep the text unchanged', () => {
    const answer = 'Six of the nine annotators were native English speakers [P39].';
    const ranges = autoRanges(answer, 'P39', P39);
    expect(ranges).toHaveLength(1);
    const pieces = passagePieces(P39, ranges, [{ id: 'n1', quote: 'native English speakers' }, { id: 'n2', quote: 'not in the text' }]);
    expect(pieces.map((p) => p.text).join('')).toBe(P39);
    expect(pieces.find((p) => p.notes.includes('n1'))?.auto).toBe(true);
    expect(pieces.some((p) => p.notes.includes('n2'))).toBe(false);
    expect(pieces.filter((p) => p.autoStart)).toHaveLength(1);
  });
});

describe('notes per paper', () => {
  it('sorts by paragraph, with whole-paper notes last', () => {
    const a = makeNote({ paper_id: 'x', pid: 'P39' }), b = makeNote({ paper_id: 'x', pid: 'P4' }), c = makeNote({ paper_id: 'x' });
    expect(sortNotes([c, a, b]).map((n) => n.pid)).toEqual(['P4', 'P39', null]);
  });
  it('filters by kind, search text and papers', () => {
    const notes = [makeNote({ paper_id: 'x', kind: 'doubt', text: 'Low agreement' }), makeNote({ paper_id: 'y', kind: 'idea', quote: 'slider without numbers' })];
    expect(filterNotes(notes, 'doubt', '')).toHaveLength(1);
    expect(filterNotes(notes, 'all', 'SLIDER')).toHaveLength(1);
    expect(filterNotes(notes, 'all', '', ['x'])).toHaveLength(1);
  });
  it('exports Markdown grouped per paper with paragraph IDs and quotes', () => {
    const md = notesMarkdown([makeNote({ paper_id: 'x', pid: 'P48', kind: 'doubt', quote: '0.28 for added information', text: 'Very low.' }),
      makeNote({ paper_id: 'x', text: 'Read again.' })], [{ paper_id: 'x', title: 'Paper X' }]);
    expect(md).toBe('# Paper X\n\n- **P48** (doubt): Very low.\n  > 0.28 for added information\n- **Whole paper** (useful): Read again.');
    expect(notesMarkdown([], [])).toBe('No notes to export.');
  });
  it('expands a selection to whole words', () => {
    expect(expandToWords(P39, 'ative English speak')).toBe('native English speakers');
  });
  it('makes the edge as long as the highest paragraph number', () => {
    expect(edgeLength(58, ['P83', null])).toBe(83);
    expect(edgeLength(58, [])).toBe(58);
  });
});

describe('smaller v1.8 helpers', () => {
  it('shows a PeerQA title with the paper’s own capitals, only when it differs in case alone', () => {
    expect(displayTitle('nlpeer/ARR-22/12ea2851de6445bf343d642c6ccc8640bf7a6c28b5fd61d8fbb8d0c1ad1bfa6fc8bf43e3ac82e6b4a76cc9ac8ab5cd0d3e1c2c06a2e8f5b9d4ef0d9a7a76a62', "Why Don'T People Use Character-Level Machine Translation?"))
      .toBe("Why Don'T People Use Character-Level Machine Translation?");  // unknown id: unchanged
    expect(displayTitle('nlpeer/COLING2020/679', 'A Human Evaluation Of Amr-To-English Generation Systems')).toBe('A Human Evaluation of AMR-to-English Generation Systems');
    expect(displayTitle('nlpeer/COLING2020/679', 'Another title')).toBe('Another title');
    expect(displayTitle(undefined, 'Deep Keyphrase Generation')).toBe('Deep Keyphrase Generation');
  });
  it('describes which pages of a long PDF were read', () => {
    expect(partRead({ pages: 40, first_page: 11, pdf_pages: 56 })).toBe('pages 11 to 50 of 56');
    expect(partRead({ pages: 12 })).toBe('');
  });
  it('renames a space, ignoring an empty name', () => {
    const s = [{ ...createSpace('Old', ''), id: 's1' }];
    expect(renameSpace(s, 's1', '  New  ')[0].name).toBe('New');
    expect(renameSpace(s, 's1', '  ')[0].name).toBe('Old');
  });
});
