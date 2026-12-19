import { describe, expect, it } from 'vitest';
import { answerParts, citationIds, missingDisplay, orderedPassages, readableMath, unknownCitations } from '../lib/answer';

const passages = [
  { pid: 'P2', rank: 1, heading: null, text: 'a' },
  { pid: 'P74', rank: 2, heading: null, text: 'b' },
  { pid: 'P9', rank: 3, heading: null, text: 'c' },
];

describe('citations', () => {
  it('recognises both bracket styles and lists IDs once', () => {
    expect(citationIds('A [P74]. B 【P74】. C [P9, P2]')).toEqual(['P74', 'P9', 'P2']);
  });
  it('flags cited IDs that were not supplied', () => {
    expect(unknownCitations('A [P74] and 【P200】', passages)).toEqual(['P200']);
  });
  it('puts cited passages first, then by rank', () => {
    expect(orderedPassages('X [P9]', passages).map((p) => p.pid)).toEqual(['P9', 'P2', 'P74']);
  });
  it('splits an answer into text and citations', () => {
    expect(answerParts('Uniform [P74].')).toEqual([
      { kind: 'text', text: 'Uniform ' }, { kind: 'cite', ids: ['P74'], raw: '[P74]' }, { kind: 'text', text: '.' }]);
  });
  it('does not treat other brackets as citations', () => {
    expect(citationIds('See [1] and 【note】.')).toEqual([]);
  });
});

describe('display helpers', () => {
  it('makes LaTeX ranges readable', () => {
    expect(readableMath('in the range \\([-0.1,\\,0.1]\\)')).toBe('in the range [-0.1, 0.1]');
    expect(readableMath('\\(t_{\\min}\\) = 0.0005')).toBe('t_min = 0.0005');
  });
  it('hides an explicit "nothing missing", shows stated and omitted lines differently', () => {
    expect(missingDisplay('nothing', 'Nothing - the passages answer the question.').show).toBe(false);
    expect(missingDisplay('stated', 'The average word count.')).toMatchObject({ show: true, body: 'The average word count.' });
    expect(missingDisplay('omitted', null).title).toBe('Missing information not stated');
  });
});
