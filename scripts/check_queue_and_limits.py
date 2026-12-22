"""Check of the shared queue and Groq rate-limit handling (app v1.2), against
scripts/ui_test_server.py (simulated Groq replies, no model calls, no API key).
Covers: header classification, retry rules, the daily-allowance message, one request at a time
across testers, the waiting text in the browser, the event log and the run record."""
import asyncio, json, os, sys, threading, time
from datetime import datetime
from pathlib import Path
import requests
APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / 'backend'))
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
BASE = 'http://127.0.0.1:8000'; H = {'X-Access-Code': 'test123'}
PAPER = '5a76d3c6a4ba7e6e2186b1347ca06c27f3e8b44c1d6d21a4cd6a19e3ec1ab9e3'
results = []
def ok(name, cond, detail=''):
    results.append((name, bool(cond))); print('PASS' if cond else 'FAIL', name, detail)
def calls(tag=None):
    if not os.path.exists('/tmp/pl_calls.txt'): return []
    rows = [l.split() for l in open('/tmp/pl_calls.txt')]
    return [r for r in rows if tag is None or (len(r) == 4 and r[1] == tag)]
def ask(q, mode='rag', paper=None, trace=None):
    j = requests.post(f'{BASE}/api/ask', json={'paper_id': paper or PAPER, 'question': q, 'mode': mode}, headers=H).json()
    while j['state'] not in ('done', 'error'):
        if trace is not None: trace.append(j)
        time.sleep(0.3); j = requests.get(f"{BASE}/api/ask/{j['job_id']}", headers=H).json()
    return j

# 1. classification of Groq's headers (unit level)
import importlib; os.environ.setdefault('PAPERLENS_DATA_DIR', str(APP / 'backend' / 'data'))
service = importlib.import_module('service')
c = service.classify_rate_limit({'x-ratelimit-remaining-requests': '0', 'x-ratelimit-remaining-tokens': '5000', 'retry-after': '30'})
ok('remaining requests 0 -> requests_per_day', c['limit'] == 'requests_per_day')
c = service.classify_rate_limit({'X-RateLimit-Remaining-Requests': '40', 'X-RateLimit-Remaining-Tokens': '0', 'Retry-After': '7'})
ok('remaining tokens 0 -> tokens_per_minute (headers in any case)', c['limit'] == 'tokens_per_minute' and c['retry_after_s'] == 7)
ok('both above 0 -> other', service.classify_rate_limit({'x-ratelimit-remaining-requests': '4', 'x-ratelimit-remaining-tokens': '9'})['limit'] == 'other')
ok('reset durations parsed', service.parse_duration('2m59.56s') == 179.56 and service.parse_duration('1h2m3s') == 3723 and service.parse_duration('7.66s') == 7.66)

papers = requests.get(f'{BASE}/api/papers', headers=H).json()
PAPER = next(p['paper_id'] for p in papers if p['title'].startswith('A Neural Pairwise'))
OTHER = next(p['paper_id'] for p in papers if p['title'].startswith('Bitfit'))
ok('job status needs the access code', requests.get(f'{BASE}/api/ask/x', headers={'X-Access-Code': 'wrong'}).status_code == 401)
ok('unknown job gives a clear message', 'ask it again' in requests.get(f'{BASE}/api/ask/doesnotexist', headers=H).json()['error'])

# 2. retry rules
trace = []; j = ask('RATELIMITTEST tokens per minute', trace=trace)
ok('429 then success: answered after 1 retry', j['state'] == 'done' and len(calls('RATELIMITTEST')) == 2)
ok('waiting state reported while Groq asks to wait', any(t['state'] == 'waiting_rate_limit' and t.get('retry_number') == 1 and t.get('limit') == 'tokens_per_minute' for t in trace))
ok('run record keeps the rate-limit event and all attempts', len(j['result']['rate_limit_events']) == 1 and [a['http_status'] for a in j['result']['attempts']] == [429, 200])
t0 = time.time(); j = ask('BUSYTEST keeps failing')
ok('repeated 429: gives up after 2 retries (3 requests)', j['state'] == 'error' and len(calls('BUSYTEST')) == 3 and j['error']['status'] == 429, f"{time.time()-t0:.1f}s")
ok('repeated 429: message asks to try again shortly', 'Please try again in about' in j['error']['message'] and 'did not return' not in j['error']['message'], j['error']['message'])
j = ask('LONGWAITTEST')
ok('retry-after above the 60 s budget: no waiting, 1 request', j['state'] == 'error' and len(calls('LONGWAITTEST')) == 1 and 'about 2 minutes' in j['error']['message'], j['error']['message'])
j = ask('DAILYTEST')
ok('daily allowance used up: 1 request, no retry', j['state'] == 'error' and len(calls('DAILYTEST')) == 1)
ok('daily message differs and gives the reset time', "Today's free Groq allowance" in j['error']['message'] and 'about 2 hours' in j['error']['message'] and j['error']['limit'] == 'requests_per_day', j['error']['message'])

# 3. one request at a time across testers
before = len(calls())
out = {}
def tester(name, paper):
    tr = []; out[name] = (ask(f'SLOWTEST question from {name}', paper=paper, trace=tr), tr)
ths = [threading.Thread(target=tester, args=(n, p)) for n, p in (('A', PAPER), ('B', OTHER), ('C', PAPER))]
for t in ths: t.start(); time.sleep(0.15)
for t in ths: t.join()
slow = calls('SLOWTEST')
spans = sorted((float(s), float(e)) for _, _, s, e in slow)
ok('three testers: all answered', all(out[n][0]['state'] == 'done' for n in 'ABC'))
ok('requests to Groq never overlap', len(spans) == 3 and all(spans[i][1] <= spans[i + 1][0] + 0.001 for i in range(2)), [round(e - s, 1) for s, e in spans])
ok('answered in arrival order', [out[n][0]['result']['question'][-1] for n in sorted('ABC', key=lambda n: out[n][0]['result']['saved_utc'])] == ['A', 'B', 'C'])
ok('later testers saw their place in line', any(t.get('position') == 3 for t in out['C'][1]) and any(t.get('position') == 2 for t in out['B'][1]))
ok('each tester got their own paper and passages', out['B'][0]['result']['paper_id'] == OTHER and out['A'][0]['result']['paper_id'] == PAPER)

# 4. browser: waiting text
from playwright.async_api import async_playwright
async def browser():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg = await b.new_page(viewport={'width': 1440, 'height': 1000})
        await pg.goto(BASE + '/'); await pg.get_by_label('Access code from the researcher').fill('test123')
        await pg.get_by_role('button', name='I understand, continue').click(); await pg.get_by_label('Ask a question about this paper').wait_for()
        blocker = threading.Thread(target=lambda: ask('SLOWTEST from another tester')); blocker.start(); await asyncio.sleep(0.5)
        await pg.get_by_label('Ask a question about this paper').fill('What is the main contribution?'); await pg.keyboard.press('Enter')
        await pg.get_by_text('1 question ahead of yours').wait_for(timeout=5000)
        ok('browser: queue position shown', True, await pg.get_by_test_id('waiting-line').inner_text())
        await pg.screenshot(path=str(APP / 'checks' / 'queue_waiting.png'))
        await pg.get_by_role('heading', name='What is the main contribution?').wait_for(timeout=20000)
        blocker.join()
        await pg.get_by_label('Ask a question about this paper').fill('RATELIMITTEST in the browser'); await pg.keyboard.press('Enter')
        await pg.get_by_text("Groq's free limit asked PaperLens to wait").wait_for(timeout=8000)
        ok('browser: Groq wait shown', True, await pg.get_by_test_id('waiting-line').inner_text())
        await pg.get_by_role('heading', name='RATELIMITTEST in the browser').wait_for(timeout=20000)
        await pg.get_by_label('Ask a question about this paper').fill('DAILYTEST in the browser'); await pg.keyboard.press('Enter')
        await pg.get_by_role('alert').wait_for(timeout=8000); msg = await pg.get_by_role('alert').inner_text()
        ok('browser: daily message shown, not a silent failure', "Today's free Groq allowance" in msg, msg)
        await b.close()
asyncio.run(browser())

# 5. event log names the limit
ev = [json.loads(l) for l in open('/tmp/pl_events.jsonl')]
rl = [e for e in ev if e['event'] == 'rate_limit']
ok('event log: one line per 429 with the limit and remaining counts',
   {e['limit'] for e in rl} >= {'tokens_per_minute', 'requests_per_day', 'other'} and all('remaining_requests_per_day' in e and 'action' in e for e in rl))
ok('event log: give-up and daily actions recorded', {'retry', 'gave_up', 'gave_up_daily'} <= {e['action'] for e in rl})
print(f"\n{sum(r for _, r in results)}/{len(results)} checks passed")
out_file = APP / 'checks' / f"queue_and_limits_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
out_file.write_text(json.dumps({'app': requests.get(f'{BASE}/api/info').json()['app'], 'checks': [{'check': n, 'passed': r} for n, r in results]}, indent=1))
print('Report:', out_file.relative_to(APP))
