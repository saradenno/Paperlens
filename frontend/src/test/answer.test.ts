import { describe, expect, it } from 'vitest';
import { answerParts, citationIds, collapsedByDefault, missingDisplay, orderedPassages, passagesToggleLabel, readableMath, unknownCitations, waitingText } from '../lib/answer';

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
    expect(missingDisplay('omitted', null).title).toBe('What’s missing: not specified by the model');
    expect(missingDisplay('omitted', null).body).not.toMatch(/nothing/i);
  });
});

describe('retrieved-passages section', () => {
  it('collapses by default only when the answer names missing information', () => {
    expect(collapsedByDefault('stated')).toBe(true);
    expect(collapsedByDefault('nothing')).toBe(false);
    expect(collapsedByDefault('omitted')).toBe(false);
    expect(collapsedByDefault(null)).toBe(false);
  });
  it('uses the actual passage count in the control', () => {
    expect(passagesToggleLabel(10, false)).toBe('View the 10 retrieved passages');
    expect(passagesToggleLabel(1, false)).toBe('View the 1 retrieved passage');
    expect(passagesToggleLabel(7, true)).toBe('Hide the retrieved passages');
  });
});

describe('waiting text', () => {
  it('shows the place in the shared queue', () => {
    expect(waitingText({ state: 'queued', position: 3 }, 'rag')).toBe('Waiting to answer your question: 2 questions ahead of yours. PaperLens answers questions from all testers one at a time.');
    expect(waitingText({ state: 'queued', position: 1 }, 'rag')).toBe('Retrieving paragraphs and asking the model…');
  });
  it('shows a Groq wait with the retry number', () => {
    expect(waitingText({ state: 'waiting_rate_limit', wait_s: 7.4, retry_number: 1, max_retries: 2 }, 'baseline'))
      .toBe("Waiting to answer your question: Groq's free limit asked PaperLens to wait about 7 seconds (retry 1 of 2).");
  });
});
