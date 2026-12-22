"""Browser check of subject spaces (app v1.3; updated for v1.4), against scripts/ui_test_server.py (canned model
replies, no model calls). Checks that spaces only offer their own papers, keep their questions
separate, persist in the browser, keep records when a space is deleted, and make no model request."""
import asyncio, json, os, re
from datetime import datetime
from pathlib import Path
from playwright.async_api import async_playwright
APP = Path(__file__).resolve().parent.parent
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
BASE = 'http://127.0.0.1:8000'
A = 'A Neural Pairwise Ranking Model For Readability Assessment'
results = []
def ok(name, cond, detail=''):
    results.append((name, bool(cond))); print('PASS' if cond else 'FAIL', name, detail)
calls = lambda: sum(1 for _ in open('/tmp/pl_calls.txt')) if os.path.exists('/tmp/pl_calls.txt') else 0

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg = await b.new_page(viewport={'width': 1440, 'height': 800})
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click(); await pg.get_by_label('Ask a question about this paper').wait_for()
        box = await pg.get_by_role('button', name='Open settings and records').bounding_box()
        ok('settings button reachable on an 800 px high screen', box is not None)
        ctx = pg.get_by_test_id('space-context')
        ok('starts in All PeerQA papers', 'All PeerQA papers' in await ctx.inner_text())
        async def ask(q):
            await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
            await pg.get_by_role('heading', name=q).wait_for(timeout=20000)
        async def choose_paper(title):
            await pg.get_by_role('combobox').first.click(); await pg.get_by_role('option', name=title, exact=True).click()
        await choose_paper(A); await ask('Question in all papers?')
        B = next(t['title'] for t in await (await pg.request.get(BASE + '/api/papers', headers={'X-Access-Code': 'test123'})).json() if t['title'].startswith('Bitfit'))
        before = calls()
        # create a space
        await pg.get_by_role('button', name='Create a space').first.click()
        await pg.get_by_label('Space name').fill('  Readability research  ')
        await pg.get_by_label('What are you exploring?').fill('Papers about measuring how hard a text is')
        await pg.get_by_role('button', name='Create space').click()
        await pg.get_by_text('A fresh shelf, just for you.').wait_for()
        ok('new space opens its empty library', True)
        for title in (A, B):
            await pg.wait_for_timeout(300)
            await pg.get_by_label('Add a PeerQA paper').click()
            await pg.get_by_role('option', name=title, exact=True).click()
            await pg.get_by_role('button', name='Add paper').click()
        rows = await pg.locator('.space-paper-row strong').all_inner_texts()
        ok('two papers added, in order', rows == [A, B], rows)
        # app v1.4: the "uploads later" note is replaced by the upload section (checked in check_upload_flow.py)
        ok('space library offers adding PeerQA papers and uploading a scientific paper', await pg.get_by_test_id('upload-section').count() == 1
           and await pg.get_by_text('Uploading one scientific paper of your own is planned').count() == 0)
        await pg.screenshot(path=str(APP / 'checks' / 'spaces_library.png'))
        await pg.get_by_role('button', name='Ask in this space').click(); await pg.wait_for_timeout(300)
        ok('space context shows the space and its rule', 'Readability research' in await ctx.inner_text() and 'one paper per question' in await ctx.inner_text(), await ctx.inner_text())
        await pg.get_by_role('combobox').first.click()
        opts = await pg.get_by_role('option').all_inner_texts(); await pg.keyboard.press('Escape')
        ok('paper picker offers only the space papers', opts == [A, B], opts)
        ok('question from All PeerQA papers not shown in the space', await pg.locator('.conversation', has_text='Question in all papers?').count() == 0)
        ok('creating, adding and opening a space made no model request', calls() == before, f'{before}->{calls()}')
        await choose_paper(A); await ask('Question in the space?')
        ok('space question shown in its sidebar list', await pg.locator('.conversation', has_text='Question in the space?').count() == 1)
        await pg.get_by_role('button', name='All PeerQA papers').first.click(); await pg.wait_for_timeout(300)
        await choose_paper(A); await pg.wait_for_timeout(200)
        ok('All PeerQA papers keeps its own question, not the space one',
           await pg.locator('.conversation', has_text='Question in all papers?').count() == 1 and await pg.locator('.conversation', has_text='Question in the space?').count() == 0)
        await pg.get_by_role('button', name='Readability research').first.click(); await pg.wait_for_timeout(300)
        ok('back in the space, its question and passages return', await pg.get_by_role('heading', name='Question in the space?').count() == 1 and 'Question in the space?' in await pg.get_by_test_id('panel-run').inner_text())
        # removing the selected paper moves the picker to the other paper
        await pg.get_by_role('button', name='View space library').click()
        await pg.get_by_role('button', name=f'Remove {A} from Readability research').click()
        await pg.get_by_role('button', name='Ask in this space').click(); await pg.wait_for_timeout(300)
        ok('removing the selected paper switches to the remaining one', B in await pg.get_by_role('combobox').first.inner_text())
        # empty space
        await pg.get_by_role('button', name='Create a space').first.click(); await pg.get_by_label('Space name').fill('Empty subject'); await pg.get_by_role('button', name='Create space').click()
        await pg.get_by_role('button', name='Ask in this space').click(); await pg.wait_for_timeout(300)
        ok('empty space asks for a first paper and has no question box', await pg.get_by_text('Add your first paper').count() == 1 and await pg.get_by_label('Ask a question about this paper').count() == 0)
        # persistence
        await pg.reload(); await pg.get_by_role('button', name='Readability research').first.wait_for(timeout=15000)
        ok('spaces survive a page reload', await pg.get_by_role('button', name='Empty subject').count() == 1)
        # recent runs name the space
        await pg.get_by_role('button', name='Recent runs').click()
        txt = await pg.get_by_role('dialog').inner_text()
        ok('recent runs name the space of each question', 'Readability research' in txt and 'All PeerQA papers' in txt)
        await pg.keyboard.press('Escape')
        # delete a space: questions stay in records
        await pg.get_by_role('button', name=re.compile(r'^Paper library')).click()
        await pg.get_by_role('button', name='Open Readability research library').click()
        await pg.get_by_role('button', name='Delete this space').click()
        ok('delete asks first and says questions stay', 'question stays in your records' in await pg.get_by_role('dialog').inner_text())
        await pg.get_by_role('button', name='Delete space').click(); await pg.wait_for_timeout(200)
        await pg.keyboard.press('Escape')
        ok('deleted space gone from the sidebar', await pg.get_by_role('button', name='Readability research').count() == 0)
        await pg.get_by_role('button', name='Recent runs').click()
        ok('its question stays in recent runs, marked', 'Deleted space · kept in your records' in await pg.get_by_role('dialog').inner_text())
        await pg.keyboard.press('Escape')
        await pg.get_by_role('button', name='Open settings and records').click()
        async with pg.expect_download() as d: await pg.get_by_role('button', name='Export records (JSON)').click()
        data = json.load(open(await (await d.value).path()))
        sp = next((e for e in data['entries'] if e['question'] == 'Question in the space?'), None)
        ok('export keeps the space question with its space id and all 10 passages', sp and sp.get('space_id') and len(sp['rag']['retrieved']) == 10)
        ok('export lists the remaining spaces', [s['name'] for s in data['spaces']] == ['Empty subject'], [s['name'] for s in data['spaces']])
        ok('only the two questions asked made model requests', calls() == 2, calls())
        await pg.keyboard.press('Escape')
        await pg.set_viewport_size({'width': 420, 'height': 900}); await pg.get_by_role('button', name=re.compile(r'^Paper library')).click(); await pg.wait_for_timeout(300)
        await pg.screenshot(path=str(APP / 'checks' / 'spaces_mobile.png'))
        ok('library opens on a phone-sized screen', await pg.get_by_role('button', name='Open All PeerQA papers library').is_visible())
        ok('no page errors', not errs, errs)
        await b.close()
    print(f"\n{sum(r for _, r in results)}/{len(results)} checks passed")
    out = APP / 'checks' / f"spaces_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps({'app': 'app v1.3', 'checks': [{'check': n, 'passed': r} for n, r in results]}, indent=1))
    print('Report:', out.relative_to(APP))
asyncio.run(main())
