"""Build agent.html from the data already embedded in index.html.

Run from anywhere:  python agent/build_agent.py
  1. pulls window.EMBEDDED_PROPS (NFL) and window.EMBEDDED_NBA_PROPS out of index.html
  2. runs the agent (agent.py) and the walk-forward replay (backtest.py)
  3. writes agent.html next to index.html
  4. makes sure index.html has the "Agent" tab (the PC pipeline rebuilds index.html, so this re-adds it)
  5. appends tonight's plays to agent/plays_log.json (for grading later)
Needs only Python 3 standard library.
"""
import os, re, json, sys, tempfile, datetime, argparse, shutil, subprocess
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
INDEX = os.path.join(ROOT, 'index.html')
OUT = os.path.join(ROOT, 'agent.html')
LOG = os.path.join(HERE, 'plays_log.json')
# 2026-12-12: props.cash data older than this (hours) is "stale": a banner shows on agent.html and its
# Strong/Lean plays drop to Watch. Read from ..\alerts.json (stale_hours), default 10.
def stale_hours():
    try:
        return float(json.load(open(os.path.join(ROOT, 'alerts.json'))).get('stale_hours', 10))
    except Exception:
        return 10.0


def age_hours(scraped_at, now):
    try:
        return (now - datetime.datetime.strptime(str(scraped_at)[:16], '%Y-%m-%d %H:%M')).total_seconds() / 3600
    except Exception:
        return None


def kickoff_dt(k, now):
    """'Thu 12/10, 8:00 PM' -> datetime (PC local time); None if it can't be read."""
    m = re.search(r'(\d+)/(\d+),\s*(\d+):(\d+)\s*(AM|PM)', k or '')
    if not m:
        return None
    mo, d, h, mi = int(m[1]), int(m[2]), int(m[3]) % 12 + (12 if m[5] == 'PM' else 0), int(m[4])
    y = now.year + (1 if now.month - mo > 6 else -1 if mo - now.month > 6 else 0)
    try:
        return datetime.datetime(y, mo, d, h, mi)
    except ValueError:
        return None


TAB = ('      <a class="sporttab" href="agent.html" id="agentTab" '
       'title="The betting agent\'s play card" style="text-decoration:none">Agent</a>')

def extract(html, name):
    m = re.search(r'window\.' + name + r'\s*=\s*(.*?);\s*\n', html)
    if not m:
        sys.exit(f'{name} not found in index.html')
    return json.loads(m.group(1))

def ensure_tab(html):
    if 'id="agentTab"' in html:
        return html, False
    anchor = re.search(r'\n[^\n]*id="dailyTab"[^\n]*\n', html)
    if anchor:
        i = anchor.end()
    else:  # no Action Daily tab: put it after the last sport tab
        m = list(re.finditer(r'\n[^\n]*class="sporttab[^"]*" data-sport="[^"]+"[^\n]*\n', html))
        if not m:
            print('warning: tab row not found; Agent tab not added')
            return html, False
        i = m[-1].end()
    return html[:i] + TAB + '\n' + html[i:], True

def expert_picks(html):
    """2026-12-12: every NFL/NBA expert pick on the picks page (Action Network picks + game pages), for the
    Expert picks sub-tab. The page's script matches each pick to a props.cash prop; game picks are ignored there."""
    out, seen = [], set()
    def add(sport, d):
        for key in ('action', 'action_deep'):
            for r in ((d or {}).get(key) or {}).get('rows') or []:
                pick = str(r.get('Pick') or '').strip()
                who = str(r.get('Analyst') or '').strip()
                if not pick or (who, pick) in seen or len(pick) > 80:
                    continue
                seen.add((who, pick))
                val = lambda *ks: next((str(r[k]) for k in ks if r.get(k) not in (None, '', 'None')), '')
                out.append(dict(sport=sport, analyst=who, record=val('AnalystRecord', 'Record'), pick=pick,
                                units=val('Wager', 'Units'), posted=val('Posted'), matchup=val('Matchup', 'GameSlug'),
                                url=val('SourceUrl')))
    m = re.search(r'window\.EMBEDDED\s*=\s*\{[^\n]*?[{,]\s*nfl\s*:\s*', html)
    if m:
        try:
            add('nfl', json.JSONDecoder().raw_decode(html[m.end():])[0])
        except ValueError:
            print('warning: NFL expert picks not readable')
    m = re.search(r'window\.EMBEDDED_NBA\s*=\s*(.*?);\s*\n', html)
    if m:
        try:
            add('nba', json.loads(m.group(1)))
        except ValueError:
            print('warning: NBA expert picks not readable')
    return out

CUSTOM_START, CUSTOM_END = '<!-- agent-custom:start -->', '<!-- agent-custom:end -->'

def ensure_custom(html, js):
    """put (or refresh) the My picks script on the picks page, just before </body>"""
    block = (CUSTOM_START + '\n<script id="agentCustomScript">\n' + js.replace('</', '<\\/') +
             '\nwindow.AgentCustom && window.AgentCustom.hub();\n</script>\n' + CUSTOM_END)
    i, j = html.find(CUSTOM_START), html.find(CUSTOM_END)
    if i >= 0 and j > i:
        new = html[:i] + block + html[j + len(CUSTOM_END):]
    else:
        k = html.rfind('</body>')
        if k < 0:
            print('warning: </body> not found; My picks script not added'); return html, False
        new = html[:k] + block + '\n' + html[k:]
    return new, new != html

REPO = 'roldanm92-lab/FootballPicks'

def git(cmd, token=None, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = (r.stdout or '') + (r.stderr or '')
    if token:
        out = out.replace(token, '***')
    if check and r.returncode != 0:
        shown = ' '.join(c.replace(token, '***') if token else c for c in cmd)
        sys.exit(f'FAILED: {shown}\n{out}')
    return r.returncode, out

def push_page(page, token_file):
    """Push only agent.html (same clone/commit/push pattern as build_picks_html.py)."""
    token = os.environ.get('FOOTBALLPICKS_PAT')
    if not token and token_file and Path(token_file).exists():
        token = Path(token_file).read_text().strip()
    if not token:
        sys.exit('No token: set FOOTBALLPICKS_PAT or pass --token-file')
    d = Path(tempfile.mkdtemp()) / 'repo'
    url = f'https://{token}@github.com/{REPO}.git'
    git(['git', 'clone', '--depth', '1', '-b', 'main', url, str(d)], token)
    shutil.copyfile(page, d / 'agent.html')
    git(['git', '-C', str(d), 'config', 'user.email', 'picks-bot@local'])
    git(['git', '-C', str(d), 'config', 'user.name', 'picks-bot'])
    git(['git', '-C', str(d), 'add', 'agent.html'])
    rc, out = git(['git', '-C', str(d), 'commit', '-m',
                   f'Agent page refresh {datetime.datetime.now():%Y-%m-%d %H:%M}'], check=False)
    if rc != 0 and 'nothing to commit' in out:
        print('agent.html unchanged vs. the live site - nothing to push.'); return
    git(['git', '-C', str(d), 'push', url, 'main'], token)
    print('Pushed agent.html -> https://roldanm92-lab.github.io/FootballPicks/agent.html')

def main():
    global INDEX, OUT, LOG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--picks', default=INDEX, help='page whose embedded data is used (and that gets the Agent tab)')
    ap.add_argument('--out', default=OUT, help='where to write agent.html')
    ap.add_argument('--log', default=LOG, help='plays log (json)')
    ap.add_argument('--no-tab', action='store_true', help="don't add the Agent tab to --picks")
    ap.add_argument('--push', action='store_true', help='push agent.html to GitHub by itself')
    ap.add_argument('--token-file', help='file holding the GitHub token (else env FOOTBALLPICKS_PAT)')
    a = ap.parse_args()
    INDEX, OUT, LOG = a.picks, a.out, a.log
    html = open(INDEX, encoding='utf-8').read()
    data_dir = tempfile.mkdtemp(prefix='agent_data_')
    os.environ['AGENT_DATA_DIR'] = data_dir
    sources = {'nfl': 'EMBEDDED_PROPS', 'nba': 'EMBEDDED_NBA_PROPS'}
    scraped = {}
    for sp, name in sources.items():
        d = extract(html, name)
        scraped[sp] = d.get('scraped_at')
        json.dump(d, open(os.path.join(data_dir, f'{sp}.json'), 'w'))

    sys.path.insert(0, HERE)
    import agent, backtest  # imported after the data folder is set (agent fits the price model on import)
    from agent import under_odds_model

    plays = []
    allres = {}   # every board prop, for the My picks sub-tab (agent_board.py)
    for sp in sources:
        d_sp, *_, res = agent.run(sp, os.path.join(data_dir, f'{sp}.json'))
        allres[sp] = (d_sp, res)
        plays += [r for r in res if r['conf']]

    # replay summary for the trust box
    summary = []
    pay = lambda o: o / 100 if o > 0 else 100 / -o
    core = lambda x: (3 * x['arch'][0] + 1.5 * x['pos'][0] + 2 * x['comps'][0]) / 6.5 if x['na'] >= 3 else 0
    def roi(sel, kind):
        n = u = 0
        for x in sel:
            c, r = core(x), x['r']
            if kind == 'over' and c >= 0.25 and r['odds'] <= 200 and x['comps'][1] >= 2 and x['comps'][0] >= 0.3:
                win, o = r['hit'], r['odds']
            elif kind == 'under' and c <= -0.35 and -250 <= r['odds'] <= 150:
                win, o = (1 - r['hit']) if r['res'] != r['line'] else 0, under_odds_model(r['odds'])
            else:
                continue
            n += 1; u += pay(o) if win else -1
        return n, (u / n if n else 0)
    for sp in sources:
        res = backtest.bt(sp)
        last = max(x['r']['dk'] for x in res)
        cut = (datetime.date(*last) - datetime.timedelta(days=21))
        recent = [x for x in res if datetime.date(*x['r']['dk']) > cut]
        for kind, label in (('over', 'Comps-backed overs'), ('under', 'Unders')):
            if sp == 'nba' and kind == 'under':
                n, r = roi(res, kind)
                if n:
                    summary.append(dict(label='NBA unders (not played)', n=n, roi=r))
                continue
            n, r = roi(res, kind)
            if n:
                summary.append(dict(label=f'{sp.upper()} {label.lower()}, season', n=n, roi=r))
            n, r = roi(recent, kind)
            if n and sp == 'nfl':
                summary.append(dict(label=f'{sp.upper()} {label.lower()}, last 3 weeks', n=n, roi=r))

    summary.append(dict(agent.FORM_BACKTEST))
    if getattr(agent, 'FORM_LIVE', None):
        summary.append(dict(agent.FORM_LIVE))

    # Self-check: a play type whose season replay is losing money is shown as Watch only.
    season_roi = {}
    for sp in sources:
        res = backtest.bt(sp)
        for kind in ('over', 'under'):
            season_roi[(sp, kind)] = roi(res, kind)
    demoted = []
    for p in plays:
        n, r = season_roi.get((p['sport'], 'over' if p['side'] == 'Over' else 'under'), (0, -1))
        if p.get('lane'):
            continue   # the form lane has its own replay (agent.FORM_BACKTEST)
        if p['conf'] in ('Strong', 'Lean') and (n < 30 or r < 0):
            p['conf'] = 'Watch'; p['demoted'] = True
            demoted.append(p)
    for (sp, kind), (n, r) in season_roi.items():
        if n and (n < 30 or r < 0):
            print(f'  {sp.upper()} {kind}s losing in replay ({n} bets, {r:+.1%}): shown as Watch')

    # 2026-12-12: games that already started are dropped (the 12/12 builds still listed Thursday's
    # POR@DAL plays from 12/10 data and logged them again), and plays built on stale data are Watch only.
    now = datetime.datetime.now()
    lim = stale_hours()
    ages = {sp: age_hours(scraped.get(sp), now) for sp in sources}
    before = len(plays)
    plays = [p for p in plays if not ((kickoff_dt(p.get('kickoff'), now) or now) < now)]
    if len(plays) < before:
        print(f'  dropped {before - len(plays)} play(s) for games that already started')
    for sp, age in ages.items():
        if age is not None and age > lim:
            n = 0
            for p in plays:
                if p['sport'] == sp and p['conf'] in ('Strong', 'Lean'):
                    p['conf'] = 'Watch'; p['stale'] = True; n += 1
            print(f'  WARNING: {sp.upper()} props.cash data is {age:.0f} h old (limit {lim:.0f} h): '
                  f'{n} Strong/Lean play(s) shown as Watch, stale banner on the page')

    # 2026-12-12: the whole board (both sports) for the My picks sub-tab, after every check above
    import agent_board
    board = []
    for sp, (d_sp, res) in allres.items():
        board += agent_board.board_entries(d_sp, sp, res)
    custom_js = open(os.path.join(HERE, 'agent_custom.js'), encoding='utf-8').read()

    tpl = open(os.path.join(HERE, 'card_template.html'), encoding='utf-8').read()
    experts = expert_picks(html)
    payload = json.dumps({'plays': plays, 'scraped': scraped, 'summary': summary, 'board': board, 'experts': experts,
                          'ages': ages, 'stale_hours': lim,
                          'built': datetime.datetime.now().strftime('%Y-%m-%d %H:%M')})
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            + tpl.replace('__DATA__', payload.replace('</', '<\\/'))
                 .replace('/*__CUSTOM_JS__*/', custom_js.replace('</', '<\\/')) + '\n</html>\n')
    open(OUT, 'w', encoding='utf-8').write(page)

    html2, added = (html, False) if a.no_tab else ensure_tab(html)
    if not a.no_tab:   # 2026-12-12: "+ Agent" buttons and the My picks sub-tab on the picks page
        html2, injected = ensure_custom(html2, custom_js)
        added = added or injected
    if added:
        open(INDEX, 'w', encoding='utf-8').write(html2)

    # play log (one entry per play per day; grading comes later)
    try:
        log = json.load(open(LOG))
    except (FileNotFoundError, json.JSONDecodeError):
        log = []
    seen = {(e['date'], e['player'], e['market'], e['line'], e['side']) for e in log}
    today = datetime.date.today().isoformat()
    for p in plays:
        k = (today, p['player'], p['market'], p['line'], p['side'])
        if k not in seen:
            log.append(dict(date=today, sport=p['sport'], game=p['game'], kickoff=p['kickoff'], player=p['player'],
                            market=p['market'], line=p['line'], side=p['side'], odds=p['odds'],
                            conf=p['conf'], core=p['core'], lane=p.get('lane'), result=None))
    json.dump(log, open(LOG, 'w'), indent=1)
    if a.push:
        push_page(OUT, a.token_file)

    print(f'agent.html written: {len(plays)} plays; data NFL {scraped["nfl"]}, NBA {scraped["nba"]}; '
          f'tab {"added" if added else "already there"}; log {len(log)} entries')
    for s in summary:
        print(f'  {s["label"]}: {s["n"]} bets, {s["roi"]:+.1%}')

if __name__ == '__main__':
    main()
