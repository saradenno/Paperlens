"""Browser check of app v1.7: the original-PDF view only when the answer clearly says nothing is missing.

Against scripts/ui_test_server.py (no model calls). Uploads one PDF and checks, per answer type,
whether "Show in the original PDF" buttons appear (also after opening a collapsed section), whether
the disclaimer and the "PDF view is off" note appear, and that an open reader (with an earlier
answer's highlight) closes as soon as a new question is asked. Also checks a PeerQA paper.

Run:  python scripts/ui_test_server.py   (then)   python scripts/check_pdf_controls.py "<path to P17-1054.pdf>"
"""
import asyncio, json, os, sys
from datetime import datetime
from pathlib import Path
from playwright.async_api import async_playwright

APP = Path(__file__).resolve().parent.parent
BASE = 'http://127.0.0.1:8000'
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
PDF = Path(sys.argv[1])
checks = []


def ok(name, cond, detail=''):
    checks.append({'check': name, 'pass': bool(cond), 'detail': detail})
    print(('PASS ' if cond else 'FAIL ') + name + (f' — {detail}' if detail else ''))


async def ask(pg, q):
    await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
    await pg.get_by_role('heading', name=q).wait_for(timeout=60000)
    await pg.locator('.answer-body').first.wait_for(timeout=60000)
    await pg.wait_for_timeout(300)


async def state(pg):
    return {'buttons': await pg.get_by_test_id('open-in-pdf').count(),
            'reader_open': await pg.locator('.pdf-reader').count(),
            'off_note': await pg.get_by_test_id('pdf-off-note').count(),
            'disclaimer': await pg.get_by_test_id('passages-disclaimer').count(),
            'list_open': await pg.locator('#passage-list').count()}


async def expand(pg):
    if await pg.locator('#passage-list').count() == 0:
        await pg.locator('.passages-toggle .subtle-button').click(); await pg.wait_for_timeout(200)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg = await (await b.new_context(viewport={'width': 1440, 'height': 1000})).new_page()
        errors = []; pg.on('pageerror', lambda e: errors.append(str(e)))
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click()
        await pg.get_by_label('Ask a question about this paper').wait_for()
        # PeerQA paper: never a PDF button or note
        await ask(pg, 'What method is used to initialize the word embeddings?')
        s = await state(pg); ok('PeerQA paper: no PDF buttons and no PDF note', s['buttons'] == 0 and s['off_note'] == 0, json.dumps(s))
        await pg.get_by_role('button', name='Create a space').first.click()
        await pg.get_by_label('Space name').fill('PDF controls test')
        await pg.get_by_role('button', name='Create space').click()
        await pg.get_by_label('Choose a PDF to upload').set_input_files(str(PDF))
        await pg.locator('.space-paper-row').first.wait_for(timeout=90000)
        await pg.get_by_role('button', name='Ask in this space').click()
        q1 = 'What encoder and decoder does the model use?'
        await ask(pg, q1)
        s = await state(pg); ok('"Nothing" answer: PDF buttons shown, no note', s['buttons'] == 10 and s['off_note'] == 0, json.dumps(s))
        await pg.get_by_test_id('open-in-pdf').first.click(); await pg.get_by_test_id('pdf-note').wait_for(timeout=20000)
        ok('"Nothing" answer: reader opens', await pg.locator('.pdf-reader').count() == 1)
        # a new question while the reader shows the earlier answer's highlight
        await pg.get_by_label('Ask a question about this paper').fill('PARTLYTEST what are the exact numbers?'); await pg.keyboard.press('Enter')
        await pg.wait_for_timeout(150)
        ok('asking a new question closes the reader at once', await pg.locator('.pdf-reader').count() == 0 and await pg.get_by_test_id('pdf-highlight').count() == 0)
        await pg.get_by_role('heading', name='PARTLYTEST what are the exact numbers?').wait_for(timeout=60000); await pg.wait_for_timeout(300)
        s = await state(pg)
        ok('missing information: collapsed, disclaimer and note, no buttons', s['list_open'] == 0 and s['disclaimer'] == 1 and s['off_note'] == 1 and s['buttons'] == 0 and s['reader_open'] == 0, json.dumps(s))
        await expand(pg); s = await state(pg)
        ok('missing information: after expanding, passages as text but no buttons', s['list_open'] == 1 and s['buttons'] == 0 and await pg.locator('#passage-list article.passage').count() == 10, json.dumps(s))
        await pg.screenshot(path=str(APP / 'checks' / 'pdf_controls_missing.png'))
        for q, label in [('are you my mother?', 'nothing answered'), ('OMITTEST what is the model?', 'omitted line'), ('CONTRATEST what is the value?', 'contradictory "Nothing, but …"')]:
            await ask(pg, q); await expand(pg); s = await state(pg)
            ok(f'{label}: no PDF buttons, note shown', s['buttons'] == 0 and s['off_note'] == 1 and s['reader_open'] == 0, json.dumps(s))
        await pg.screenshot(path=str(APP / 'checks' / 'pdf_controls_contradictory.png'))
        # back to the first answer via Recent runs: buttons return for that answer only
        await pg.get_by_role('button', name='Recent runs').first.click()
        items = pg.locator('.dialog-list button')
        for i in range(await items.count()):
            if q1 in await items.nth(i).inner_text():
                await items.nth(i).click(); break
        await pg.locator('.answer-body').first.wait_for(); await pg.wait_for_timeout(300)
        s = await state(pg); ok('reopened "Nothing" answer: buttons back, no reader left open', s['buttons'] == 10 and s['reader_open'] == 0, json.dumps(s))
        ok('no page errors', not errors, '; '.join(errors[:3]))
        await b.close()
    out = APP / 'checks' / f'pdf_controls_{datetime.now():%Y%m%d-%H%M%S}.json'
    out.write_text(json.dumps({'checks': checks}, indent=1))
    print(f"{sum(c['pass'] for c in checks)}/{len(checks)} passed; {out.name}")

asyncio.run(main())
