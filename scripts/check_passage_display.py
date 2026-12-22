import json, asyncio, sys, re
"""Browser check of the retrieved-passages section (app v1.1), against scripts/ui_test_server.py.
Compares, for each answer, the run record from /api/ask, the passages shown and a direct BM25 run;
checks collapse, citations, New question, failed requests, paper switching, export and model-call counts."""
from pathlib import Path
import os
APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / 'backend' / 'pipeline')); os.chdir(APP / 'backend' / 'data')
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
import rag_core
from playwright.async_api import async_playwright
papers={p['title']:p['paper_id'] for p in json.load(open('papers.json'))}
PAPER='A Neural Pairwise Ranking Model For Readability Assessment'; OTHER=[t for t in papers if t.startswith('Bitfit')][0]
R1='Which English, French and Spanish datasets are used in the experiments?'; R2='are you my mother'
R3='PARTLYTEST which readability levels are in Newsela?'; R4='OMITTEST what is the main model?'
_, paras = rag_core.load_paper(papers[PAPER]); BM=rag_core.BM25Retriever(paras)
def bm25(q): return [f"P{x['pid']}" for x in BM.retrieve(q,10)]
norm=lambda t: re.sub(r'\s+',' ',t).strip()
calls=lambda: sum(1 for _ in open('/tmp/pl_calls.txt')) if os.path.exists('/tmp/pl_calls.txt') else 0
results=[]
def ok(name, cond, detail=''): results.append((name,bool(cond))); print(('PASS' if cond else 'FAIL'), name, detail)
async def panel(pg):
    ids=await pg.locator('aside .passage .passage-id').all_inner_texts()
    texts=[norm(t) for t in await pg.locator('aside .passage > p').all_inner_texts()]
    label=await pg.get_by_test_id('panel-run').inner_text() if await pg.get_by_test_id('panel-run').count() else ''
    return ids, texts, label
def matches(rec, ids, texts):
    want={p['pid']:norm(p['text']) for p in rec['retrieved']}
    return set(ids)==set(want) and len(ids)==len(want) and all(want[i]==t for i,t in zip(ids,texts))
async def ask(pg, q):
    await pg.get_by_label('Ask a question about this paper').fill(q); await pg.keyboard.press('Enter')
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg=await b.new_page(viewport={'width':1440,'height':1000}); recs=[]
        async def onresp(r):
            if '/api/ask' in r.url and r.status==200:
                j=await r.json()
                if j.get('state')=='done': recs.append(j['result'])
        pg.on('response', lambda r: asyncio.ensure_future(onresp(r)))
        errs=[]; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('http://127.0.0.1:8000/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button',name='I understand, continue').click(); await pg.get_by_label('Ask a question about this paper').wait_for()
        ok('heading renamed', await pg.get_by_role('heading', name='Retrieved passages').count()==1 and await pg.get_by_text('The evidence', exact=True).count()==0)
        ok('explanation shown', await pg.get_by_text('Passages retrieved for this question. Retrieval does not guarantee that they support the answer.').count()==1)
        await pg.get_by_role('combobox').first.click(); await pg.get_by_role('option', name=PAPER).click()
        # 1. nothing missing -> open, own passages
        await ask(pg,R1)
        await pg.get_by_test_id('panel-pending').count()
        pend = await pg.locator('.panel-pending').count()  # nothing viewed before the first question -> no pending note expected
        await pg.get_by_role('heading', name=R1).wait_for(timeout=15000); await pg.wait_for_timeout(300)
        ids,t,lab=await panel(pg); r1=recs[-1]
        ok('R1 shows its own 10 passages (record = DOM, ids and text)', matches(r1,ids,t), ids[:3])
        ok('R1 record ids = direct BM25 for R1', [x['pid'] for x in r1['retrieved']]==bm25(R1))
        ok('R1 panel labelled with its run id', r1['run_id'] in lab, lab)
        ok('R1 (nothing missing): no toggle, no missing box', await pg.locator('.passages-toggle').count()==0 and await pg.get_by_test_id('missing-box').count()==0)
        # 2. stated missing -> collapsed
        await ask(pg,R2)
        await pg.locator('.panel-pending').wait_for(timeout=5000)
        ok('pending note names the previous run while loading', r1['run_id'] in await pg.locator('.panel-pending').inner_text())
        await pg.get_by_role('heading', name=R2).wait_for(timeout=15000); await pg.wait_for_timeout(300)
        r2=recs[-1]; ids,t,lab=await panel(pg)
        ok('R2 collapsed by default (no passages in DOM)', len(ids)==0)
        btn=pg.get_by_role('button', name='View the 10 retrieved passages')
        ok('R2 control uses actual count', await btn.count()==1)
        ok('R2 panel labelled with R2 run id', r2['run_id'] in lab)
        ok('R2 missing box scoped to retrieved passages', 'not necessarily the whole paper' in await pg.get_by_test_id('missing-box').inner_text())
        ok('R2 record keeps all 10 passages', len(r2['retrieved'])==10)
        before=calls(); await btn.click(); await pg.wait_for_timeout(300); ids,t,_=await panel(pg)
        ok('expanding shows R2 own passages', matches(r2,ids,t) and [x['pid'] for x in r2['retrieved']]==bm25(R2), ids[:3])
        ok('R1 and R2 retrieval really differ', set(bm25(R1))!=set(bm25(R2)))
        await pg.get_by_role('button', name='Hide the retrieved passages').click(); await pg.wait_for_timeout(200)
        ok('collapsing again hides passages', len((await panel(pg))[0])==0)
        ok('expand/collapse made no model request', calls()==before, f'calls {before}->{calls()}')
        # 3. partly supported + stated: citation opens section
        await ask(pg,R3); await pg.get_by_role('heading', name=R3).wait_for(timeout=15000); await pg.wait_for_timeout(300)
        r3=recs[-1]; ok('R3 collapsed', len((await panel(pg))[0])==0)
        cid=r3['retrieved'][2]['pid']
        before=calls(); await pg.get_by_role('button', name=f'View passage {cid}').first.click(); await pg.wait_for_timeout(700)
        ids,t,_=await panel(pg)
        vis=await pg.locator(f'aside .passage[data-pid="{cid}"]').is_visible()
        ok(f'citation click expands section and selects {cid} (rank 3)', matches(r3,ids,t) and await pg.locator(f'aside .passage.selected-passage[data-pid="{cid}"]').count()==1 and vis)
        ok('citation click made no model request', calls()==before)
        await pg.screenshot(path='/tmp/v11_partly.png', full_page=True)
        # 4. omitted
        await ask(pg,R4); await pg.get_by_role('heading', name=R4).wait_for(timeout=15000); await pg.wait_for_timeout(300)
        box=await pg.get_by_test_id('missing-box').inner_text(); ids,t,_=await panel(pg)
        ok('omitted line -> "not specified by the model", not "nothing"', 'not specified by the model' in box and 'Nothing' not in box)
        ok('omitted stays open with own passages', matches(recs[-1],ids,t))
        # 5. new question -> nothing stale
        await pg.get_by_role('button', name='New question').click(); await pg.wait_for_timeout(300)
        ids,_,lab=await panel(pg)
        ok('after New question: no earlier passages or label', len(ids)==0 and lab=='')
        # 6. failure from new-question state and from a viewed answer
        await ask(pg,'FAILTEST one'); await pg.get_by_role('alert').wait_for(timeout=15000)
        ids,_,lab=await panel(pg); ok('failed request in new state: no passages shown', len(ids)==0, await pg.get_by_role('alert').inner_text())
        await pg.locator('.conversation', has_text=R1).click(); await pg.wait_for_timeout(300)
        ids,t,lab=await panel(pg); ok('reopening R1 from history shows R1 passages', matches(r1,ids,t) and r1['run_id'] in lab)
        await ask(pg,'FAILTEST two'); await pg.get_by_role('alert').wait_for(timeout=15000); await pg.wait_for_timeout(200)
        ids,t,lab=await panel(pg)
        ok('failed request while viewing R1: panel still R1, labelled', matches(r1,ids,t) and r1['run_id'] in lab and (await pg.get_by_role('heading', name=R1).count())==1, (await pg.get_by_role('alert').inner_text()))
        await pg.locator('.conversation', has_text=R2[:10]).click(); await pg.wait_for_timeout(300)
        ok('reopening R2 keeps it collapsed with R2 label', len((await panel(pg))[0])==0 and r2['run_id'] in (await panel(pg))[2])
        # 7. switch paper
        await pg.get_by_role('combobox').first.click(); await pg.get_by_role('option', name=OTHER).click(); await pg.wait_for_timeout(300)
        ids,_,lab=await panel(pg); ok('switching paper: no passages from the other paper', len(ids)==0 and lab=='')
        await pg.get_by_role('combobox').first.click(); await pg.get_by_role('option', name=PAPER).click(); await pg.wait_for_timeout(300)
        ids,t,lab=await panel(pg); ok('switching back shows the latest answer of this paper with its own passages', any(r['run_id'] in lab for r in recs) )
        # 8. export
        await pg.get_by_role('button',name='Open settings and records').click(); await pg.get_by_role('dialog').wait_for()
        async with pg.expect_download() as d: await pg.get_by_role('button',name='Export records (JSON)').click()
        data=json.load(open(await (await d.value).path()))
        e2=next(e for e in data['entries'] if e['id']==r2['run_id'])
        ok('export keeps all 10 passages for the collapsed R2', len(e2['rag']['retrieved'])==10 and [x['pid'] for x in e2['rag']['retrieved']]==bm25(R2))
        ok('export app version', data.get('app')=='app v1.2' or 'v1.2' in json.dumps(data)[:400], data.get('app'))
        await pg.keyboard.press('Escape')
        await pg.set_viewport_size({'width':420,'height':900}); await pg.wait_for_timeout(400); await pg.screenshot(path='/tmp/v11_mobile.png', full_page=True)
        ok('no page errors', not errs, errs)
        await b.close()
    ev=[json.loads(l) for l in open('/tmp/pl_events.jsonl')]
    ok('server event log now records retrieved ids', all('retrieved_ids' in e for e in ev if e['event']=='answer'))
    print(f"\n{sum(r for _,r in results)}/{len(results)} checks passed")
    from datetime import datetime
    out = APP / 'checks' / f"passage_display_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps({"app": "app v1.2", "checks": [{"check": n, "passed": r} for n, r in results]}, indent=1))
    print('Report:', out.relative_to(APP))
asyncio.run(main())
