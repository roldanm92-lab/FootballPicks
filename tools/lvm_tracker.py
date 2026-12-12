"""Grade the board's "Line vs public" flags for one day.

python3 -I tools/lvm_tracker.py --repo . --date 2026-12-12 --scores ncaab=ncaab.txt --scores nba=nba.txt [--json out.json]

- Reads every commit of index.html made on --date (ET) and keeps the last snapshot of each spread game
  (projections Consensus1 vs Open1, money/bets from the public table, falling back to the sharp table).
  The repo must have history for that day: git fetch --shallow-since=<date-1> origin main
- Same rule as the board (apply_line_vs_money.py): side = team the line moved toward;
  STRONG = move >= 2 and <= 45% of the money on that side; WEAK = move >= 1 and < 50%. Moves > 7 skipped.
- Scores files: lines "Away 70 - Home 65" (CBS scoreboard order), any team naming; matched fuzzily.
- Grades at the moved (consensus) number. Prints a markdown table + summary.
"""
import argparse, json, re, subprocess, difflib, datetime as dt

SPORTS = {'ncaab': 'EMBEDDED_NCAAB', 'nba': 'EMBEDDED_NBA'}
AB = {'st': 'state', 'n': 'north', 's': 'south', 'e': 'east', 'w': 'west', 'c': 'central', 'ga': 'georgia', 'okla': 'oklahoma',
      'miss': 'mississippi', 'ark': 'arkansas', 'tenn': 'tennessee', 'la': 'louisiana', 'ky': 'kentucky', 'fla': 'florida',
      'mt': 'mount', 'so': 'southern', 'chr': 'christian', 'colo': 'colorado', 'wash': 'washington', 'mich': 'michigan',
      'ill': 'illinois', 'ind': 'indiana', 'va': 'virginia', 'unc': 'north carolina', 'md': 'maryland',
      'uncg': 'north carolina greensboro', 'u': '', 'univ': '', 'college': '', 'coll': '', 'the': ''}

def norm(x):
    x = x.lower().replace('&', 'and').replace("'", '')
    x = re.sub(r'[^a-z0-9 ]', ' ', x)
    return ' '.join(t for t in (AB.get(t, t) for t in x.split()) if t)

def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()

def num(v):
    s = str(v if v is not None else '').strip()
    if re.match(r'(?i)^pk', s): return 0.0
    try: return float(re.sub(r'[^0-9.+-]', '', s).lstrip('+'))
    except ValueError: return None

def grab(s, n):
    k = 'window.%s =' % n
    if k not in s: return None
    i = s.index(k) + len(k)
    while s[i].isspace(): i += 1
    try: return json.JSONDecoder().raw_decode(s, i)[0]
    except ValueError: return None

def on_date(gt, D):
    m = re.search(r'(\d{1,2})/(\d{1,2})', str(gt or ''))
    return True if not m else (int(m[1]), int(m[2])) == (D.month, D.day)

def snapshots(repo, D, sport):
    out = {}
    log = subprocess.check_output(['git', '-C', repo, 'log', '--reverse', '--format=%H %ci', '--', 'index.html']).decode().split('\n')
    for line in log:
        if not line or line.split(' ')[1] != str(D): continue
        h = line.split(' ')[0]
        s = subprocess.check_output(['git', '-C', repo, 'show', h + ':index.html']).decode('utf-8', 'ignore')
        d = grab(s, SPORTS[sport])
        if not isinstance(d, dict): continue
        rows = lambda k: [r for r in (d.get(k) or {}).get('rows', []) if isinstance(r, dict) and r.get('Team1')]
        proj = {(r['Team1'], r['Team2']): r for r in rows('projections')}
        pub = {(r['Team1'], r['Team2']): r for r in rows('public')}
        for r in rows('sharp'):
            k = (r['Team1'], r['Team2'])
            if not on_date(r.get('GameTime'), D): continue
            p, u = proj.get(k), pub.get(k)
            if not p: continue
            src = u if (u and num(u.get('MoneyPct1')) is not None) else r
            out[k] = dict(t1=k[0], t2=k[1], time=r.get('GameTime'), open1=num(p.get('Open1') or r.get('Open1')),
                          cur1=num(p.get('Consensus1')), m1=num(src.get('MoneyPct1')), b1=num(src.get('BetPct1')),
                          sharp1=r.get('SharpAction1') == 'Y', sharp2=r.get('SharpAction2') == 'Y', snap=line.split(' ')[2][:5])
    return list(out.values())

def flag(g):
    if g['open1'] is None or g['cur1'] is None or g['m1'] is None: return None
    mv = g['cur1'] - g['open1']
    if abs(mv) < 1 or abs(mv) > 7: return None
    side = 1 if mv < 0 else 2
    money = g['m1'] if side == 1 else 100 - g['m1']
    if money >= 50: return None
    bets = None if g['b1'] is None else (g['b1'] if side == 1 else 100 - g['b1'])
    tier = 'STRONG' if abs(mv) >= 2 and money <= 45 else 'weak'
    return dict(side=side, team=g['t1'] if side == 1 else g['t2'], move=abs(mv), money=money, bets=bets, tier=tier,
                line=g['cur1'] if side == 1 else -g['cur1'])

def load_scores(path):
    out = []
    for l in open(path, encoding='utf-8'):
        m = re.match(r'^\s*(.*?) (\d+) - (.*?) (\d+)\s*$', l)
        if m: out.append((m[1], int(m[2]), m[3], int(m[4])))
    return out

def match(g, scores):
    best = None
    for a, sa, b, sb in scores:
        for t1, s1, t2, s2 in ((a, sa, b, sb), (b, sb, a, sa)):
            sc = min(sim(g['t1'], t1), sim(g['t2'], t2))
            if best is None or sc > best[0]: best = (sc, s1, s2, f'{a} {sa} - {b} {sb}')
    return best if best and best[0] >= 0.62 else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default='.')
    ap.add_argument('--date', default=str(dt.date.today() - dt.timedelta(days=1)))
    ap.add_argument('--scores', action='append', default=[], help='sport=path')
    ap.add_argument('--json')
    a = ap.parse_args()
    D = dt.date.fromisoformat(a.date)
    scores = dict(x.split('=', 1) for x in a.scores)
    allrows = []
    for sport in SPORTS:
        if sport not in scores: continue
        sc = load_scores(scores[sport])
        for g in snapshots(a.repo, D, sport):
            f = flag(g)
            if not f: continue
            m = match(g, sc)
            res = 'no score'
            if m:
                v = (m[1] - m[2]) + g['cur1']
                cover = None if v == 0 else (v > 0) == (f['side'] == 1)
                res = 'push' if cover is None else ('W' if cover else 'L')
            allrows.append(dict(date=a.date, sport=sport, game=f"{g['t1']} vs {g['t2']}", **f, result=res,
                                final=m[3] if m else '', snap=g['snap']))
    print(f"### {a.date}")
    print('| Sport | Tier | Game | Flagged side (line) | Move | Money / bets | Final | Result |')
    print('|---|---|---|---|---|---|---|---|')
    for r in sorted(allrows, key=lambda r: (r['sport'], r['tier'] != 'STRONG')):
        ln = ('+' if r['line'] > 0 else '') + f"{r['line']:g}"
        bt = '' if r['bets'] is None else f" / {r['bets']:g}%"
        print(f"| {r['sport'].upper()} | {r['tier']} | {r['game']} | {r['team']} {ln} | {r['move']:g} | {r['money']:g}%{bt} | {r['final']} | {r['result']} |")
    for sport in SPORTS:
        for tier in ('STRONG', 'weak'):
            rs = [r['result'] for r in allrows if r['sport'] == sport and r['tier'] == tier]
            if rs: print(f"\n{sport.upper()} {tier}: {rs.count('W')}-{rs.count('L')}" + (f" ({rs.count('push')} push)" if 'push' in rs else '') + (f", {rs.count('no score')} without a score" if 'no score' in rs else ''))
    if a.json: json.dump(allrows, open(a.json, 'w'), indent=1)

if __name__ == '__main__':
    main()
