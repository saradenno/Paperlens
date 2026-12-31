import { describe, expect, it } from 'vitest';
import { ALL, addPaper, createSpace, entriesIn, papersIn, removePaper, spaceName } from '../lib/spaces';
import type { Paper } from '../lib/api';
import type { Entry } from '../lib/records';

const papers: Paper[] = ['a', 'b', 'c'].map((id) => ({ paper_id: id, title: `Paper ${id}`, article_only: false, n_paragraphs: 10 }));

describe('subject spaces', () => {
  it('creates a space with a trimmed, limited name and no papers', () => {
    const s = createSpace('  Readability  ', ' notes ');
    expect(s.name).toBe('Readability'); expect(s.description).toBe('notes'); expect(s.paper_ids).toEqual([]);
    expect(createSpace('x'.repeat(80), '').name.length).toBe(60);
  });
  it('lists only the papers of a space, in the order they were added', () => {
    let spaces = [{ ...createSpace('S', ''), id: 's1' }];
    spaces = addPaper(addPaper(addPaper(spaces, 's1', 'c'), 's1', 'a'), 's1', 'c');
    expect(papersIn('s1', spaces, papers).map((p) => p.paper_id)).toEqual(['c', 'a']);
    expect(papersIn(ALL, spaces, papers)).toHaveLength(3);
    expect(papersIn('missing', spaces, papers)).toEqual([]);
    expect(papersIn('s1', removePaper(spaces, 's1', 'c'), papers).map((p) => p.paper_id)).toEqual(['a']);
  });
  it('keeps questions separate per space and paper; older questions belong to All PeerQA papers', () => {
    const entries = [
      { id: '1', paper_id: 'a', question: 'q' }, { id: '2', paper_id: 'a', space_id: 's1', question: 'q' },
      { id: '3', paper_id: 'b', space_id: 's1', question: 'q' },
    ] as Entry[];
    expect(entriesIn(entries, ALL, 'a').map((e) => e.id)).toEqual(['1']);
    expect(entriesIn(entries, 's1', 'a').map((e) => e.id)).toEqual(['2']);
  });
  it('names deleted spaces', () => {
    expect(spaceName(undefined, [])).toBe('All research papers');
    expect(spaceName('gone', [])).toBe('Deleted space');
  });
});
