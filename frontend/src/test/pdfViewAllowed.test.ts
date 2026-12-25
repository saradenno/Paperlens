import { describe, expect, it } from 'vitest';
import { pdfViewAllowed } from '@/lib/answer';

describe('pdfViewAllowed (app v1.7)', () => {
  it('allows the PDF view only when the answer clearly says nothing is missing', () => {
    for (const t of ['Nothing', 'Nothing.', 'nothing is missing.', '**Nothing**', '"Nothing."', 'Nothing missing from the retrieved passages.', 'Nothing - the passages answer the question.', 'Nothing – the passages answer the question.', 'Nothing — the passages answer the question.', 'Nothing, question answered fully.'])
      expect(pdfViewAllowed('nothing', t)).toBe(true);
  });
  it('turns the PDF view off when information is missing', () => {
    expect(pdfViewAllowed('stated', 'The passages do not report the cost.')).toBe(false);
  });
  it('never reads an omitted line as nothing missing', () => {
    expect(pdfViewAllowed('omitted', null)).toBe(false);
    expect(pdfViewAllowed(null, null)).toBe(false);
  });
  it('turns the PDF view off when the line is contradictory or unclear', () => {
    for (const t of ['Nothing, but the exact exponent is not given.', 'Nothing. However, the passages do not say which test was used.', 'Nothing much', 'nothing is missing except the value', 'Nothing - the passages answer the question, but not the exact value.', 'Nothing - the passages partly answer the question.', '', null])
      expect(pdfViewAllowed('nothing', t as string | null)).toBe(false);
  });
});
