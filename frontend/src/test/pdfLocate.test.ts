import { describe, expect, it } from 'vitest';
import { acceptable, itemRects, locate, norm, pageWords, type TextItem } from '../lib/pdfLocate';

const item = (str: string, x: number, y: number, width = 100): TextItem => ({ str, transform: [10, 0, 0, 10, x, y], width, height: 10 });

const page: TextItem[] = [
  item('Running header text', 50, 760),
  item('Prior studies used other methods. A bidirectional gated', 50, 700),
  item('recurrent unit (GRU) is applied as our encoder to re-', 50, 688),
  item('place the simple recurrent neural network. Previous', 50, 676),
  item('studies indicate a better performance on language modeling.', 50, 664),
  item('Another forward GRU is used as the decoder.', 50, 640),
];

describe('pdfLocate', () => {
  it('normalises ligatures, accents and punctuation', () => {
    expect(norm('Scientiﬁc')).toBe(norm('scientic'));
    expect(norm('(GRU)')).toBe('gru');
  });
  it('joins a hyphenated line break into one word', () => {
    expect(pageWords(page).map((w) => w.word)).toContain('replace');
  });
  it('finds a passage whose text was changed by extraction', () => {
    const loc = locate('A bidirectional gated recurrent unit (GRU) is applied as our encoder to replace the simple recurrent neural network. Previous studies indicate a better performance on language modeling.', page);
    expect(loc).not.toBeNull();
    expect(loc!.items).toEqual([1, 2, 3, 4]);
    expect(acceptable(loc, false)).toBe(true);
  });
  it('does not highlight a passage that is not on the page', () => {
    const loc = locate('The attention mechanism was firstly introduced by Bahdanau to make the model focus.', page);
    expect(acceptable(loc, false)).toBe(false);
  });
  it('merges the rectangles of one line', () => {
    const r = itemRects([item('one', 50, 700, 40), item('two', 92, 700, 40)], [0, 1]);
    expect(r).toHaveLength(1);
    expect(r[0][0]).toBe(50);
    expect(r[0][2]).toBe(132);
  });
});
