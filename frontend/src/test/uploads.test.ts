import { describe, expect, it } from 'vitest';
import { isUploadId, pageLabel, toPaper, unusedUploads, uploadPayload, type UploadedPaper } from '../lib/uploads';
import { papersIn } from '../lib/spaces';
import { collapsedByDefault, missingDisplay } from '../lib/answer';
import type { Store } from '../lib/records';

const u: UploadedPaper = { paper_id: 'upload-ab12cd34', title: 'An uploaded paper', filename: 'p.pdf', pages: 11,
  extraction_version: 'B', uploaded_utc: '2026-12-22T22:00:00Z',
  passages: [{ pid: 1, page: 1, pages: [1], text: 'First.' }, { pid: 2, page: 7, pages: [7, 8], text: 'Across a page.' }] };

describe('uploaded papers', () => {
  it('appear as papers marked uploaded', () => {
    expect(toPaper(u)).toMatchObject({ paper_id: 'upload-ab12cd34', uploaded: true, n_paragraphs: 2, pages: 11 });
    expect(isUploadId(u.paper_id)).toBe(true);
    expect(isUploadId('nlpeer/COLING2020/679')).toBe(false);
  });
  it('send their title and passages, with pages, and nothing else', () => {
    const p = uploadPayload(u);
    expect(Object.keys(p).sort()).toEqual(['extraction_version', 'passages', 'title']);
    expect(p.passages[1]).toEqual({ pid: 2, page: 7, pages: [7, 8], text: 'Across a page.' });
  });
  it('label pages', () => {
    expect(pageLabel([7])).toBe('p. 7');
    expect(pageLabel([8, 7])).toBe('pp. 7–8');
    expect(pageLabel(undefined)).toBe('');
  });
  it('are listed in the spaces that hold them', () => {
    const spaces = [{ id: 's1', name: 'S', description: '', paper_ids: ['upload-ab12cd34'], created_utc: '' }];
    expect(papersIn('s1', spaces, [toPaper(u)]).map((p) => p.paper_id)).toEqual(['upload-ab12cd34']);
  });
  it('that no space uses are found for removal', () => {
    const store: Store = { entries: [], feedback: [], uploads: [u], spaces: [{ id: 's1', name: 'S', description: '', paper_ids: [], created_utc: '' }] };
    expect(unusedUploads(store)).toEqual(['upload-ab12cd34']);
  });
  it("show the same What's missing display as PeerQA answers", () => {
    expect(missingDisplay('stated', 'The specific cost per sensor is not stated in the supplied passages.'))
      .toEqual({ show: true, title: 'What the retrieved passages don’t contain', body: 'The specific cost per sensor is not stated in the supplied passages.' });
    expect(missingDisplay('nothing', 'Nothing - the passages answer the question.').show).toBe(false);
    expect(missingDisplay('omitted', null).title).toBe('What’s missing: not specified by the model');
    expect(collapsedByDefault('stated')).toBe(true);
  });
});
