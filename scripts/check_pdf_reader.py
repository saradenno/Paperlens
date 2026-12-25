"""Browser check of the original-PDF reader (app v1.6), against scripts/ui_test_server.py (no model calls).

For each test PDF: upload it in a new space, ask two questions, open every retrieved passage with
"Show in the original PDF" and record whether the reader opened the right page and highlighted the
passage. Also checks the reader after a reload (PDF kept in IndexedDB), the "choose the PDF again"
path after the browser's copy is removed, and the phone layout. Saves screenshots and a JSON report.

Run:  python scripts/ui_test_server.py   (then)   python scripts/check_pdf_reader.py "<folder with the PDFs>"
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright

APP = Path(__file__).resolve().parent.parent
BASE = 'http://127.0.0.1:8000'
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
PDFS = Path(sys.argv[1])
QUESTIONS = ['What method do the authors propose and how is it evaluated?', 'What are the main results and limitations?']
results, checks = {}, []


def ok(name, cond, detail=''):
    checks.append({'check': name, 'pass': bool(cond), 'detail': detail})
    print(('PASS ' if cond else 'FAIL ') + name + (f' — {detail}' if detail else ''))


async def show_latest(pg):
    """After a reload the app opens All PeerQA papers; reopen the most recent run from Recent runs."""
    await pg.get_by_label('Ask a question about this paper').wait_for()
    await pg.get_by_role('button', name='Recent runs').first.click()
    await pg.locator('.dialog-list button').first.click()
    await pg.locator('.answer-body').first.wait_for(timeout=15000)
    if await pg.locator('#passage-list').count() == 0:
        await pg.locator('.passages-toggle .subtle-button').click()


async def open_reader(pg, card):
    await card.get_by_test_id('open-in-pdf').click()
    note = pg.get_by_test_id('pdf-note')
    await note.wait_for(timeout=20000)
    for _ in range(80):
        state = await note.get_attribute('data-highlight')
        if state != 'searching':
            break
        await pg.wait_for_timeout(150)
    return state, int(await note.get_attribute('data-page'))


async def main():
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1440, 'height': 1000})
        pg = await ctx.new_page()
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click()
        await pg.get_by_label('Ask a question about this paper').wait_for()
        for n, pdf in enumerate(sorted(PDFS.glob('*.pdf'))):
            await pg.get_by_role('button', name='Create a space').first.click()
            await pg.get_by_label('Space name').fill(f'Reader test {n + 1}')
            await pg.get_by_role('button', name='Create space').click()
            await pg.get_by_label('Choose a PDF to upload').set_input_files(str(pdf))
            await pg.locator('.space-paper-row').first.wait_for(timeout=90000)
            await pg.get_by_role('button', name='Ask in this space').click()
            rows = []
            for q in QUESTIONS:
                await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
                await pg.get_by_role('heading', name=q).wait_for(timeout=60000)
                await pg.locator('.answer-body').first.wait_for(timeout=60000)
                if await pg.locator('#passage-list').count() == 0:
                    await pg.locator('.passages-toggle .subtle-button').click()
                cards = pg.locator('#passage-list article.passage')
                for i in range(await cards.count()):
                    card = cards.nth(i)
                    pid = await card.get_attribute('data-pid')
                    page_label = await card.locator('.passage-page').inner_text() if await card.locator('.passage-page').count() else ''
                    state, page = await open_reader(pg, card)
                    rows.append({'question': q, 'pid': pid, 'pages': page_label, 'opened_page': page, 'highlight': state,
                                 'rects': await pg.get_by_test_id('pdf-highlight').count()})
                    if len(rows) == 1:
                        await pg.screenshot(path=str(APP / 'checks' / f'pdf_reader_{n + 1}.png'))
                    await pg.get_by_role('button', name='Back to passages').click()
                    await pg.locator('#passage-list').wait_for()
            results[pdf.name] = rows
            found = sum(r['highlight'] == 'found' for r in rows)
            right_page = all(str(r['opened_page']) in r['pages'] for r in rows if r['pages'])
            ok(f'{pdf.name}: reader opened the passage page for every passage', right_page, f'{len(rows)} passages')
            ok(f'{pdf.name}: highlighted passages', found > 0, f'{found} of {len(rows)} found')
        # reload: the PDF copy survives in IndexedDB
        await pg.reload(); await show_latest(pg)
        card = pg.locator('#passage-list article.passage').first
        ok('after a reload the answer and its passages are still shown', await card.count() > 0)
        if await card.count():
            state, _ = await open_reader(pg, card)
            ok('after a reload the reader opens from the browser copy', state in ('found', 'not-found') and await pg.get_by_test_id('pdf-missing').count() == 0)
            await pg.get_by_role('button', name='Back to passages').click()
            # remove the browser copy: the reader asks for the same file and accepts it
            await pg.evaluate("indexedDB.deleteDatabase('paperlens-pdfs')")
            await pg.reload(); await show_latest(pg)
            card = pg.locator('#passage-list article.passage').first
            await card.get_by_test_id('open-in-pdf').click()
            await pg.get_by_test_id('pdf-missing').wait_for(timeout=10000)
            ok('without a browser copy the reader asks for the PDF again', True)
            wrong = sorted(PDFS.glob('*.pdf'))[0]
            await pg.get_by_label('Choose the same PDF again').set_input_files(str(wrong))
            await pg.wait_for_timeout(800)
            ok('a different PDF is refused', await pg.get_by_role('alert').filter(has_text='not the same PDF').count() == 1)
            last = sorted(PDFS.glob('*.pdf'))[-1]
            await pg.get_by_label('Choose the same PDF again').set_input_files(str(last))
            await pg.get_by_test_id('pdf-note').wait_for(timeout=15000)
            ok('the same PDF is accepted and shown', await pg.get_by_test_id('pdf-missing').count() == 0)
            await pg.get_by_role('button', name='Back to passages').click()
        # phone layout
        await pg.set_viewport_size({'width': 390, 'height': 844})
        card = pg.locator('#passage-list article.passage').first
        await open_reader(pg, card)
        await pg.screenshot(path=str(APP / 'checks' / 'pdf_reader_mobile.png'))
        box = await pg.get_by_test_id('pdf-reader').bounding_box()
        ok('phone: the reader fits the screen width', box and box['width'] <= 390 + 1, str(box))
        ok('no page errors', not errors, '; '.join(errors[:3]))
        await b.close()
    total = sum(len(v) for v in results.values()); found = sum(r['highlight'] == 'found' for v in results.values() for r in v)
    summary = {'passages_opened': total, 'highlighted': found, 'not_highlighted': total - found}
    print(json.dumps(summary))
    out = APP / 'checks' / f'pdf_reader_{stamp}.json'
    out.write_text(json.dumps({'summary': summary, 'checks': checks, 'results': results}, indent=1))
    print(f"{sum(c['pass'] for c in checks)}/{len(checks)} checks passed\nReport: {out.relative_to(APP)}")


asyncio.run(main())
