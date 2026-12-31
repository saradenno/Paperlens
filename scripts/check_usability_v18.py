"""Browser check of app v1.8: the usability changes from the user tests and notes per paper.

Against scripts/ui_test_server.py (canned answers, no model calls). Checks, per change: no default
paper and a title search; plain-language details; the closest matching sentence; notes (button,
selected words, margin, flags, My notes, Markdown); multi-category feedback; the "no answer" banner
with open passages and rephrasing; the calm note when the line is left out; upload without a space,
the loading screen, a question kept while it loads, working on while it loads; a long PDF with a
chosen page window; a scan and a broken file; "Show in the original PDF" also for context; a note
from the PDF reader that keeps the page; the space page with tabs and renaming.

Run:  python scripts/ui_test_server.py   (then)   python scripts/check_usability_v18.py <folder with test PDFs>
The folder needs: Deep.pdf (a text PDF of at most 40 pages), Long thesis.pdf (over 40 pages),
Scanned article.pdf (pages without text) and notes.pdf (not a real PDF).
"""
import asyncio, json, os, sys
from datetime import datetime
from pathlib import Path
from playwright.async_api import async_playwright

APP = Path(__file__).resolve().parent.parent
BASE = 'http://127.0.0.1:8000'
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
PDFS = Path(sys.argv[1])
SHOTS = Path(os.environ.get('SHOTS', '/tmp/v18_shots')); SHOTS.mkdir(exist_ok=True)
checks = []


def ok(name, cond, detail=''):
    checks.append({'check': name, 'pass': bool(cond), 'detail': detail})
    print(('PASS ' if cond else 'FAIL ') + name + (f' — {detail}' if detail else ''))


async def ask(pg, q):
    await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
    await pg.get_by_role('heading', name=q).first.wait_for(timeout=60000)
    await pg.locator('.answer-body').first.wait_for(timeout=60000)
    await pg.wait_for_timeout(300)


async def select_words(pg, pid, words):
    """Selects words in a passage as a reader would, then releases the mouse."""
    await pg.locator(f'.passage-text[data-pid="{pid}"]').scroll_into_view_if_needed()
    await pg.evaluate('''([pid, words]) => {
      const box = document.querySelector(`.passage-text[data-pid="${pid}"]`);
      const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
      let n; while ((n = walker.nextNode())) { const i = n.textContent.indexOf(words); if (i >= 0) {
        const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + words.length);
        const s = getSelection(); s.removeAllRanges(); s.addRange(r); break; } }
      document.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
    }''', [pid, words])
    await pg.wait_for_timeout(150)


async def upload(pg, name):
    await pg.locator('.upload-start').click()
    await pg.get_by_test_id('upload-zone').wait_for()
    await pg.get_by_label('Choose a PDF to upload').set_input_files(str(PDFS / name))


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1440, 'height': 1000})
        await ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=BASE)
        pg = await ctx.new_page()
        errors = []; pg.on('pageerror', lambda e: errors.append(str(e)))
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click()

        # 8. no paper chosen at the start, with a search box
        await pg.get_by_test_id('paper-chooser').wait_for()
        ok('8: no paper is chosen at the start', await pg.get_by_test_id('paper-header').count() == 0)
        ok('8: the question box waits for a paper', await pg.get_by_label('Ask a question about this paper').is_disabled())
        await pg.get_by_label('Search papers by title').fill('amr')
        rows = pg.locator('.paper-chooser .paper-row')
        ok('8: the search finds one paper', await rows.count() == 1, str(await rows.count()))
        # 10. titles as the paper writes them
        title = await rows.first.locator('strong').inner_text()
        ok('10: title shown with the paper’s own capitals', title == 'A Human Evaluation of AMR-to-English Generation Systems', title)
        await rows.first.locator('.paper-row-open').click()
        await pg.get_by_test_id('paper-header').wait_for()
        ok('10: paragraph count with an explanation', await pg.locator('[data-testid=paper-header] .tip-button').count() == 1)
        ok('6: "Papers in this space" is a clear button', await pg.get_by_test_id('papers-in-space').is_visible())
        await pg.screenshot(path=str(SHOTS / '01_paper_chosen.png'))

        # 7. closest matching sentence; 10. technical details folded, what PaperLens knows
        await ask(pg, 'HIGHLIGHTTEST which annotators took part?')
        auto = pg.get_by_test_id('auto-sentence')
        ok('7: the closest matching sentence is marked in the cited passage', await auto.count() >= 1, str(await auto.count()))
        ok('7: it is labelled as automatic', 'automatic' in (await auto.first.inner_text()) if await auto.count() else False)
        ok('10: technical details are folded away', await pg.get_by_test_id('tech-details').count() == 1 and not await pg.get_by_test_id('tech-details').evaluate('d => d.open'))
        ok('10: a line says what PaperLens can and cannot know', await pg.get_by_test_id('know-note').is_visible())
        ok('2: a PeerQA passage says it has no PDF', await pg.get_by_test_id('no-pdf').count() >= 1)
        ok('1: no banner or note when nothing is missing', await pg.get_by_test_id('missing-box').count() == 0 and await pg.get_by_test_id('missing-omitted').count() == 0)

        # 12. notes: button, selected words, margin, flags
        first = pg.locator('.passage').first
        pid = await first.get_attribute('data-pid')
        await first.get_by_test_id('add-note').click()
        panel = pg.get_by_test_id('notes-panel')
        await panel.wait_for()
        await pg.keyboard.type('Read this again before the methods chapter.')
        ok('12: "Add note" opens a note in the margin', await panel.locator('.note-slip').count() == 1)
        ok('12: the note is a flag on the paper’s edge', await panel.locator('.edge-flag').count() == 1)
        second = await pg.locator('.passage').nth(1).get_attribute('data-pid')
        text = await pg.locator(f'.passage-text[data-pid="{second}"]').inner_text()
        words = ' '.join(text.replace('\n', ' ').split()[3:7])
        await select_words(pg, second, words)
        bar = pg.locator('.selection-bar')
        ok('12: selecting words offers Useful, Doubt and Idea', await bar.count() == 1 and await bar.locator('button').count() == 3)
        if await bar.count():
            await bar.get_by_role('button', name='Doubt').click()
        await pg.wait_for_timeout(200)
        ok('12: the selected words are underlined as a Doubt note', await pg.locator('.evidence-panel .note-mark.kind-doubt').count() >= 1)
        ok('12: two notes in the margin, two flags', await panel.locator('.note-slip').count() == 2 and await panel.locator('.edge-flag').count() == 2)
        await panel.locator('.note-slip').nth(1).hover(); await pg.wait_for_timeout(150)
        ok('12: a thread links a note to its words (wide screen)', await pg.locator('.note-thread path').count() == 1)
        await pg.screenshot(path=str(SHOTS / '02_notes_margin.png'))
        await pg.get_by_label('Write a note about the whole paper').fill('Compare with the BLEU paper.')
        await pg.keyboard.press('Enter')
        ok('12: a note about the whole paper', await panel.locator('.note-slip').count() == 3)

        # 9. feedback with more than one problem
        await pg.get_by_role('button', name='Report a problem with the answer with passages').click()
        form = pg.get_by_test_id('feedback-form')
        ok('9: the four new problems are offered', await form.locator('input[type=checkbox]').count() == 8)
        await form.get_by_label('Wrong', exact=True).check(); await form.get_by_label('Claim stronger than the passage').check()
        await form.get_by_role('button', name='Save feedback').click()
        await pg.locator('.feedback-notice').wait_for()
        ok('9: two problems saved', '2 problems' in await pg.locator('.feedback-notice').inner_text())
        logged = [json.loads(l) for l in open('/tmp/pl_events.jsonl') if '"feedback"' in l]
        ok('9: the server records both categories', logged and logged[-1]['category'] == 'wrong,overstated', logged[-1]['category'] if logged else '')

        # 1. the "no answer" state
        q = 'How old was the mother of the first author?'
        await ask(pg, q)
        banner = pg.get_by_test_id('missing-box')
        ok('1: an amber banner above the answer', await banner.count() == 1 and 'not (fully) answered' in await banner.inner_text())
        ok('1: the banner shows the sections that were checked', await banner.locator('.banner-chips span').count() >= 1)
        ok('1: the passages stay open, labelled as checked', await pg.locator('#passage-list .passage').count() == 10 and await pg.get_by_role('heading', name='Passages that were checked').count() == 1)
        await pg.screenshot(path=str(SHOTS / '03_no_answer.png'))
        await pg.get_by_test_id('rephrase').click()
        ok('1: "Rephrase question" puts the question back to edit', await pg.get_by_label('Ask a question about this paper').input_value() == q)
        await ask(pg, 'OMITTEST what is the main finding?')
        ok('1: a calm grey note when the model leaves the line out', await pg.get_by_test_id('missing-omitted').count() == 1 and await pg.get_by_test_id('missing-box').count() == 0)

        # 12. My notes: search, filters, Markdown
        await pg.get_by_role('button', name='My notes').click()
        page = pg.get_by_test_id('notes-page')
        await page.wait_for()
        md = await page.locator('#notes-md').inner_text()
        ok('12: My notes groups notes per paper with a big edge', await page.locator('.notes-group').count() == 1 and await page.locator('.edge-big .edge-flag').count() == 2)
        ok('12: the Markdown export has the title and paragraph IDs', md.startswith('# A Human Evaluation of AMR-to-English') and f'**{pid}**' in md, md[:120])
        await page.get_by_role('group', name='Filter notes').get_by_role('button', name='Doubt').click()
        ok('12: the Doubt filter', await page.locator('.note-slip').count() == 1)
        await page.get_by_role('group', name='Filter notes').get_by_role('button', name='All', exact=True).click()
        await page.get_by_label('Search your notes').fill('bleu')
        ok('12: search in notes', await page.locator('.note-slip').count() == 1)
        await page.get_by_label('Search your notes').fill('')
        await page.get_by_role('button', name='Copy Markdown').click()
        clip = await pg.evaluate('navigator.clipboard.readText()')
        ok('12: Copy Markdown', clip.startswith('# A Human Evaluation'))
        await pg.screenshot(path=str(SHOTS / '04_my_notes.png'), full_page=True)
        await page.locator('.note-slip').first.get_by_label('Delete note').click()
        ok('12: delete with undo', await page.locator('.note-slip').count() == 2 and await pg.locator('.toast').count() == 1)
        await pg.locator('.toast button').click()
        ok('12: undo brings the note back', await page.locator('.note-slip').count() == 3)

        # 3. upload without a space first, the loading screen, a question kept
        await pg.locator('.sidebar nav').get_by_role('button', name='Spaces').click()
        ok('3: the spaces page offers upload at the top, no space needed', 'don’t need a space first' in await pg.get_by_test_id('upload-banner').inner_text())
        await upload(pg, 'Deep.pdf')
        dlg = pg.get_by_test_id('upload-dialog')
        await dlg.locator('.scene-sheet').wait_for(timeout=20000)
        ok('4: the loading screen shows the lens reading the paper', await dlg.locator('.scene-lens').count() == 1)
        await dlg.get_by_label('What do you want to find out first?').fill('What datasets were used?')
        await pg.screenshot(path=str(SHOTS / '05_loading.png'))
        await dlg.get_by_role('button', name='Ask a question about this paper').wait_for(timeout=90000)
        status = await dlg.locator('.scene-status').inner_text()
        ok('4: the edge is full of the real paragraphs', 'paragraphs are searchable' in status, status)
        ok('4: the question is waiting', 'What datasets were used?' in await dlg.inner_text())
        await pg.screenshot(path=str(SHOTS / '06_ready.png'))
        await dlg.get_by_role('button', name='Ask a question about this paper').click()
        await pg.get_by_test_id('paper-header').wait_for()
        ok('3: the paper went into a new space "My papers"', 'My papers' in await pg.get_by_test_id('space-context').inner_text())
        ok('4: the waiting question is in the question box', await pg.get_by_label('Ask a question about this paper').input_value() == 'What datasets were used?')

        # 2. "Show in the original PDF" at the top, also when information is missing
        await ask(pg, 'What datasets were used?')
        ok('2: every passage offers the original PDF', await pg.get_by_test_id('open-in-pdf').count() == 10)
        ok('2: no context label when nothing is missing', await pg.get_by_test_id('context-label').count() == 0)
        await ask(pg, 'How old was the mother of the first author?')
        ok('2: the PDF is still offered when information is missing', await pg.get_by_test_id('open-in-pdf').count() == 10)
        ok('2: each passage is labelled "shown for context"', await pg.get_by_test_id('context-label').count() == 10)
        # 11. a note from the PDF reader keeps the page
        await pg.get_by_test_id('open-in-pdf').first.click()
        note = pg.get_by_test_id('pdf-note')
        await note.wait_for(timeout=20000)
        ok('2: the reader is labelled "shown for context"', await pg.get_by_test_id('reader-context').count() == 1)
        start = int(await note.get_attribute('data-page'))
        await pg.get_by_label('Next page').click(); await pg.wait_for_timeout(400)
        moved = int(await note.get_attribute('data-page'))
        await pg.locator('.pdf-reader-header').get_by_role('button', name='Add note').click()
        await pg.get_by_label('Add a note to').fill('Check this table against Table 4.')
        await pg.get_by_role('button', name='Save note').click(); await pg.wait_for_timeout(500)
        after = int(await note.get_attribute('data-page'))
        ok('11: the PDF stays on the same page after adding a note', moved == start + 1 and after == moved, f'{start} -> {moved} -> {after}')
        await pg.screenshot(path=str(SHOTS / '07_reader_note.png'))
        await pg.get_by_role('button', name='Back to passages').click()

        # 5. a long PDF: choose the pages
        await upload(pg, 'Long thesis.pdf')
        await dlg.get_by_role('button', name='Last 40 pages').wait_for(timeout=20000)
        ok('5: a long PDF gets a choice of pages', 'reads up to 40' in await dlg.inner_text())
        await dlg.get_by_role('button', name='Last 40 pages').click()
        await pg.screenshot(path=str(SHOTS / '08_page_window.png'))
        await dlg.get_by_role('button', name='Read pages 16 to 55').click()
        await dlg.get_by_role('button', name='Ask a question about this paper').wait_for(timeout=120000)
        ok('5: the chosen pages were read', 'from pages 16 to 55 of 55' in await dlg.inner_text())
        await dlg.get_by_role('button', name='Ask a question about this paper').click()
        ok('5: the paper says which pages were read', 'Only pages 16 to 55 of 55 were read' in await pg.get_by_test_id('paper-header').inner_text())

        # 5. scans and broken files
        await upload(pg, 'Scanned article.pdf')
        await dlg.get_by_role('heading', name='PaperLens can’t find any text in this PDF').wait_for(timeout=60000)
        ok('5: a scan gets its own explanation', 'text recognition (OCR)' in await dlg.inner_text())
        await pg.screenshot(path=str(SHOTS / '09_scan.png'))
        await dlg.get_by_role('button', name='Choose another file').click()
        await dlg.get_by_label('Choose a PDF to upload').set_input_files(str(PDFS / 'notes.pdf'))
        await dlg.get_by_role('heading', name='This PDF can’t be opened').wait_for(timeout=20000)
        ok('5: a damaged file gets its own explanation', True)
        await dlg.get_by_role('button', name='Close', exact=True).first.click()

        # 4. keep working while it loads
        await upload(pg, 'Deep.pdf')
        await dlg.get_by_role('button', name='Keep working while it loads').click()
        ok('4: a small pill shows the upload while you work', await pg.get_by_test_id('upload-progress-pill').count() == 1)
        await pg.locator('.toast').get_by_role('button', name='Ask a question').wait_for(timeout=90000)
        ok('4: a message says when the paper is ready', 'is ready' in await pg.locator('.toast').inner_text())

        # 6. the space page: papers, notes tab, add another paper, rename
        await pg.get_by_test_id('papers-in-space').click()
        sp = pg.get_by_test_id('space-page')
        await sp.wait_for()
        ok('6: tabs for papers and notes in this space', await sp.get_by_role('tab').count() == 2 and 'Papers in this space (3)' in await sp.get_by_role('tab').first.inner_text())
        ok('6: "Add another paper" is a clear button', await sp.get_by_test_id('add-another-paper').is_visible())
        await sp.get_by_role('button', name='Rename').click()
        await pg.get_by_label('Name', exact=True).fill('Keyphrases')
        await pg.get_by_role('button', name='Rename', exact=True).last.click()
        ok('6: renaming a space', 'Keyphrases' in await sp.locator('h1').inner_text())
        await pg.screenshot(path=str(SHOTS / '10_space_page.png'))

        # smaller screens
        await pg.set_viewport_size({'width': 1280, 'height': 900})
        await sp.locator('.paper-row-open').first.click()
        await pg.get_by_test_id('paper-header').wait_for()
        await pg.evaluate('window.scrollTo(0, 0)'); await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(SHOTS / '11_1280.png'))
        await pg.set_viewport_size({'width': 390, 'height': 844})
        await pg.screenshot(path=str(SHOTS / '12_mobile.png'), full_page=True)

        ok('no errors in the page', not errors, '; '.join(errors)[:300])
        await b.close()
    calls = sum(1 for _ in open('/tmp/pl_calls.txt')) if os.path.exists('/tmp/pl_calls.txt') else 0
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    out = APP / 'checks' / f'usability_v18_{stamp}.json'
    out.write_text(json.dumps({'app': 'app v1.8', 'run': stamp, 'replaced_model_calls': calls, 'real_model_calls': 0,
                               'passed': sum(c['pass'] for c in checks), 'total': len(checks), 'checks': checks}, indent=1))
    print(f"{sum(c['pass'] for c in checks)}/{len(checks)} passed; {calls} canned replies, 0 real model calls -> {out}")


asyncio.run(main())
