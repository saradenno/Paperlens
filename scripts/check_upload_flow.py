"""Browser and server check of the upload flow (app v1.4), against scripts/ui_test_server.py
(the real backend and frozen v1 pipeline, with canned model replies, so no model call is made).

Checks: the upload section and notice; refusal of a non-PDF and of a scanned PDF; a text-based
scientific PDF becomes an uploaded paper in a space, marked "not evaluated", and is kept in the
browser; questions about it use the same retrieval as upload experiment 1 (version B); the
"What's missing" display for a stated, a "nothing" and an omitted line; page numbers in the
passage panel; the no-passages comparison; "All PeerQA papers" lists PeerQA papers only;
removing the paper removes it from the browser; the server writes no PDF or extracted text to
disk or to its log.

Run:  python scripts/ui_test_server.py   then  python scripts/check_upload_flow.py "<folder with the PDFs>"
"""
import asyncio, glob, io, json, os, sys, tempfile
from datetime import datetime
from pathlib import Path
from playwright.async_api import async_playwright

APP = Path(__file__).resolve().parent.parent
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
BASE = 'http://127.0.0.1:8000'
PDFS = Path(sys.argv[1]).resolve()
PAPER = PDFS / 'soric2026benchmarking.pdf'
TITLE = 'Benchmarking Table Extraction from Heterogeneous Scientific PDF Documents'
U5 = 'How much did API inference cost for GPT-4.1 and Gemini 2.5 Pro?'
U5_IDS = ['P58', 'P44', 'P109', 'P156', 'P65', 'P102', 'P41', 'P91', 'P110', 'P129']  # validation run, version B
SECRET = 'API inference cost a total of 320 USD'  # extracted text that must not reach the server log
results = []
def ok(name, cond, detail=''):
    results.append((name, bool(cond))); print('PASS' if cond else 'FAIL', name, detail)
calls = lambda: sum(1 for _ in open('/tmp/pl_calls.txt')) if os.path.exists('/tmp/pl_calls.txt') else 0


def scanned_pdf(path):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (1240, 1754), 'white'); d = ImageDraw.Draw(im)
    for y in range(200, 1500, 40):
        d.rectangle([150, y, 1090, y + 14], fill='black')  # looks like lines of text, but is an image
    im.save(path, 'PDF')


async def main():
    tmp = Path(tempfile.mkdtemp(prefix='pl_upload_check_'))
    (tmp / 'notes.pdf').write_text('This is a text file, not a PDF.')
    scanned_pdf(tmp / 'scanned.pdf')
    tmp_before = set(glob.glob('/tmp/*'))
    log_before = Path('/tmp/pl_events.jsonl').read_text() if Path('/tmp/pl_events.jsonl').exists() else ''
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg = await b.new_page(viewport={'width': 1440, 'height': 900})
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click(); await pg.get_by_label('Ask a question about this paper').wait_for()
        start_calls = calls()

        await pg.get_by_role('button', name='Create a space').first.click()
        await pg.get_by_label('Space name').fill('My own papers')
        await pg.get_by_role('button', name='Create space').click()
        section = pg.get_by_test_id('upload-section')
        await section.wait_for()
        text = await section.inner_text()
        ok('upload section shown in the space library', 'Upload a scientific paper (PDF)' in text)
        ok('notice: meant for scientific papers, not checked', 'meant for scientific papers' in text and 'does not check' in text)
        ok('notice: processed temporarily, not stored, kept in this browser', 'not stored' in text and 'kept in this browser' in text)
        ok('notice: question, title and passages go to Groq', 'sent to Groq' in text)
        ok('old "planned for a later version" text removed', 'planned for a later version' not in await pg.content())

        file_input = pg.get_by_label('Choose a PDF to upload')
        await file_input.set_input_files(str(tmp / 'notes.pdf'))
        err = pg.get_by_test_id('upload-error'); await err.wait_for(timeout=20000)
        ok('a file that is not a PDF is refused', 'not a PDF' in await err.inner_text(), await err.inner_text())
        await file_input.set_input_files(str(tmp / 'scanned.pdf'))
        await pg.wait_for_function("() => document.querySelector('[data-testid=upload-error]')?.innerText.includes('scanned')", timeout=30000)
        ok('a scanned PDF is refused with a clear message', 'scanned' in await err.inner_text(), await err.inner_text())

        await file_input.set_input_files(str(PAPER))
        await pg.get_by_text(TITLE).first.wait_for(timeout=60000)
        row = await pg.locator('.space-paper-row').first.inner_text()
        ok('uploaded paper listed in the space as not evaluated', TITLE in row and 'Uploaded paper · not evaluated' in row, row.replace('\n', ' '))
        store = json.loads(await pg.evaluate("() => localStorage.getItem('paperlens-records-v1')"))
        ok('uploaded passages kept in the browser', len(store['uploads']) == 1 and len(store['uploads'][0]['passages']) > 100,
           f"{len(store['uploads'][0]['passages'])} passages")
        ok('extraction version B recorded', store['uploads'][0]['extraction_version'] == 'B')
        ok('uploading made no model call', calls() == start_calls)

        await pg.get_by_role('button', name='Ask in this space').click()
        meta = await pg.locator('.paper-meta').inner_text()
        ok('selected paper marked "Uploaded paper · not evaluated"', 'Uploaded paper · not evaluated' in meta, meta)

        async def ask(q):
            await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
            await pg.get_by_role('heading', name=q).wait_for(timeout=30000)
            st = json.loads(await pg.evaluate("() => localStorage.getItem('paperlens-records-v1')"))
            return st['entries'][0]['rag']

        rec = await ask(U5)
        ok('answer labelled "Uploaded paper — not evaluated"', await pg.get_by_test_id('answer-upload-label').count() == 1)
        ok('run record marks source upload, not evaluated', rec.get('source') == 'upload' and rec.get('evaluated') is False)
        ok('same 10 passages as upload experiment 1 (version B)', [x['pid'] for x in rec['retrieved']] == U5_IDS,
           ', '.join(x['pid'] for x in rec['retrieved']))
        ok('same v1 prompt and settings', rec['pipeline'] == 'v1' and rec['settings']['k'] == 10 and rec['settings']['seed'] == 42)
        panel = await pg.locator('.passage-list').inner_text()
        ok('passages show page numbers', 'p. 5' in panel)
        ok('"nothing missing": no What\'s missing box', rec['missing_status'] == 'nothing' and await pg.get_by_test_id('missing-box').count() == 0)

        rec = await ask('Did the authors thank their mother?')
        box = pg.get_by_test_id('missing-box')
        ok('stated missing information: box shown', rec['missing_status'] == 'stated' and await box.count() == 1
           and 'What the retrieved passages don’t contain' in await box.inner_text(), (await box.inner_text()).replace('\n', ' ')[:90])
        ok('stated missing information: passages collapsed', await pg.locator('#passage-list').count() == 0)

        rec = await ask('OMITTEST question about this uploaded paper?')
        ok('omitted line: "not specified by the model"', rec['missing_status'] == 'omitted'
           and 'not specified by the model' in await pg.get_by_test_id('missing-box').inner_text())

        await pg.get_by_role('button', name='Compare with no-passages answer').click()
        await pg.locator('.baseline-card .answer-body').wait_for(timeout=30000)
        st = json.loads(await pg.evaluate("() => localStorage.getItem('paperlens-records-v1')"))
        base = st['entries'][0]['baseline']
        ok('no-passages comparison works for an uploaded paper', base['source'] == 'upload' and base['retrieved'] == []
           and 'not evaluated' in await pg.locator('.baseline-card').inner_text())
        ok('four model calls for four requests', calls() - start_calls == 4, str(calls() - start_calls))

        await pg.reload(); await pg.get_by_label('Ask a question about this paper').wait_for()
        st = json.loads(await pg.evaluate("() => localStorage.getItem('paperlens-records-v1')"))
        ok('uploaded paper still there after reloading', len(st['uploads']) == 1)
        await pg.get_by_role('button', name='All PeerQA papers').first.click()
        await pg.get_by_role('combobox').first.click()
        opts = await pg.get_by_role('option').all_inner_texts()
        ok('"All PeerQA papers" does not list the uploaded paper', TITLE not in opts and len(opts) == 23, f'{len(opts)} options')
        await pg.keyboard.press('Escape')

        await pg.get_by_role('button', name='My own papers').first.click()
        await pg.get_by_role('button', name='View space library').click()
        await pg.get_by_role('button', name=f'Remove {TITLE} from My own papers').click()
        st = json.loads(await pg.evaluate("() => localStorage.getItem('paperlens-records-v1')"))
        ok('removing the paper removes it from the browser; questions stay in the records', st['uploads'] == [] and len(st['entries']) == 3)
        ok('no page errors', not errs, '; '.join(errs))
        await b.close()

    log_after = Path('/tmp/pl_events.jsonl').read_text()[len(log_before):]
    events = [json.loads(l) for l in log_after.splitlines() if l.strip()]
    ok('server log has upload events with counts only', any(e['event'] == 'upload' and e.get('ok') for e in events)
       and all(set(e) <= {'event', 'ok', 'bytes', 'pages', 'passages', 'extraction_version', 'kind'} for e in events if e['event'] == 'upload'))
    ok('server log holds no extracted text or title', SECRET not in log_after and TITLE not in log_after)
    new = sorted(set(glob.glob('/tmp/*')) - tmp_before - {str(tmp)})
    ok('server wrote no new files to /tmp', not new, ', '.join(new))
    passed = sum(c for _, c in results)
    print(f'\n{passed} of {len(results)} checks passed.')
    out = APP / 'checks' / f"upload_flow_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps([{'check': n, 'passed': c} for n, c in results], indent=1))
    print('Report:', out.relative_to(APP))


asyncio.run(main())
