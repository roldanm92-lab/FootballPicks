"""Run the betting agent over a list of picks you supply (chat: "run agent analysis on these picks").

Usage:
  python analyze_picks.py picks.json [--index index.html | --agent agent.html] [--json out.json]
picks.json: a list of {"player": "...", "market": "...", "line": 5.5, "side": "Over", "odds": -115, "sport": "nba"}
  (odds and sport optional; markets accept shorthand: pts, reb, PRA, rec yds, rush yds, atd ...)

Where the agent's read comes from:
  --agent agent.html   use DATA.board from an agent page that already has it (built by build_agent.py 2026-12-12+)
  --index index.html   rebuild the board from that picks page's embedded props.cash data (runs build_agent.py
                       into a temp folder: --no-tab, temp log, nothing pushed)
  neither              download the live index.html from GitHub and rebuild from it
The board is the same one the "My picks" sub-tab uses, so chat and the site give the same answer.
Standard library only.
"""
import os, re, json, sys, tempfile, argparse, difflib, subprocess, unicodedata, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = 'https://raw.githubusercontent.com/roldanm92-lab/FootballPicks/main/index.html'

ALIASES = {
    'pts': 'Points', 'points': 'Points', 'reb': 'Rebounds', 'rebs': 'Rebounds', 'rebounds': 'Rebounds',
    'ast': 'Assists', 'asts': 'Assists', 'assists': 'Assists', '3pm': '3-Pointers', '3pt': '3-Pointers',
    'threes': '3-Pointers', '3s': '3-Pointers', '3-pointers': '3-Pointers', '3 pointers': '3-Pointers',
    'pra': 'Pts + Reb + Ast', 'p+r+a': 'Pts + Reb + Ast', 'pts+reb+ast': 'Pts + Reb + Ast',
    'pr': 'Pts + Reb', 'p+r': 'Pts + Reb', 'pts+reb': 'Pts + Reb', 'pa': 'Pts + Ast', 'p+a': 'Pts + Ast',
    'pts+ast': 'Pts + Ast', 'ra': 'Reb + Ast', 'r+a': 'Reb + Ast', 'reb+ast': 'Reb + Ast',
    'stl': 'Steals', 'steals': 'Steals', 'blk': 'Blocks', 'blocks': 'Blocks', 'to': 'Turnovers',
    'turnovers': 'Turnovers', 'stocks': 'Steals + Blocks', 'stl+blk': 'Steals + Blocks',
    'dd': 'Double Double', 'double double': 'Double Double',
    '1q pts': '1Q Points', '1q points': '1Q Points', '1q reb': '1Q Rebounds', '1q ast': '1Q Assists',
    'pass yds': 'Pass Yards', 'passing yards': 'Pass Yards', 'pass yards': 'Pass Yards',
    'rush yds': 'Rush Yards', 'rushing yards': 'Rush Yards', 'rush yards': 'Rush Yards',
    'rec yds': 'Receiving Yards', 'receiving yards': 'Receiving Yards', 'rec yards': 'Receiving Yards',
    'rec': 'Receptions', 'recs': 'Receptions', 'receptions': 'Receptions', 'catches': 'Receptions',
    'atd': 'Anytime TD', 'anytime td': 'Anytime TD', 'anytime touchdown': 'Anytime TD', 'td': 'Anytime TD',
    'pass td': 'Pass TD', 'pass tds': 'Pass TD', 'passing tds': 'Pass TD', 'completions': 'Pass Completions',
    'attempts': 'Pass Attempts', 'pass att': 'Pass Attempts', 'rush att': 'Rush Attempts', 'carries': 'Rush Attempts',
    'rush+rec yds': 'Rush + Rec Yards', 'rush + rec yds': 'Rush + Rec Yards', 'scrimmage yards': 'Rush + Rec Yards',
    'pass+rush yds': 'Pass + Rush Yards', 'ints': 'Interceptions Thrown', 'int': 'Interceptions Thrown',
    'targets': 'Targets', 'longest reception': 'Longest Reception', 'longest rush': 'Longest Rush',
    'longest pass': 'Longest Pass', 'tackles': 'Tackles', 'tackles+assists': 'Tackles + Assists',
}

def norm(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r"[.'’]", '', s)
    s = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b', '', s)
    return re.sub(r'\s+', ' ', s).strip()

def board_from_agent_page(path):
    for line in open(path, encoding='utf-8'):
        if line.startswith('const DATA = '):
            d = json.loads(line[len('const DATA = '):].rstrip().rstrip(';').replace('<\\/', '</'))
            if 'board' not in d:
                sys.exit(f'{path} has no board data (built before 2026-12-12); use --index instead')
            return d
    sys.exit(f'no data line in {path}')

def build_board(index_path):
    tmp = tempfile.mkdtemp(prefix='agent_pick_')
    out, log = os.path.join(tmp, 'agent.html'), os.path.join(tmp, 'log.json')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'build_agent.py'), '--picks', index_path,
                        '--out', out, '--log', log, '--no-tab'], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit('build_agent.py failed:\n' + r.stdout[-2000:] + r.stderr[-2000:])
    return board_from_agent_page(out)

def side_of(s):
    s = str(s or 'over').strip().lower()
    return 'Under' if s in ('u', 'under', 'less', 'no', 'lower') else 'Over'

def canon_market(m, markets):
    k = re.sub(r'\s+', ' ', str(m or '').strip().lower())
    for cand in (k, k.replace(' + ', '+'), k.replace('+', ' + ')):
        if cand in ALIASES:
            return ALIASES[cand]
    for mk in markets:
        if mk.lower() == k:
            return mk
    close = difflib.get_close_matches(k, [x.lower() for x in markets], 1, 0.7)
    return next((mk for mk in markets if close and mk.lower() == close[0]), str(m or '').strip())

def verdict(e, side):
    same, c = e['side'] == side, e['conf']
    if same and c in ('Strong', 'Lean'):
        return f'AGENT BACKS IT ({c})'
    if same and c == 'Watch':
        return 'SAME SIDE, WATCH ONLY'
    if not same and c in ('Strong', 'Lean'):
        return f'AGENT IS AGAINST IT (plays the {e["side"]}, {c})'
    if abs(e['score']) < 0.15 and not c:
        return 'NO EDGE EITHER WAY'
    if same:
        return 'LEANS THE SAME WAY, NOT A PLAY'
    return f'LEANS THE {e["side"].upper()}' + (' (Watch)' if c == 'Watch' else ', NOT A PLAY')

def find(board, pk):
    sport = (pk.get('sport') or '').lower() or None
    names = {}
    for e in board:
        if not sport or e['sport'] == sport:
            names.setdefault(norm(e['player']), e['player'])
    n = norm(pk.get('player'))
    name = names.get(n)
    if not name:
        toks = n.split()
        last = [k for k in names if toks and k.split()[-1:] == toks[-1:]]
        if len(toks) > 1:
            last = [k for k in last if k[0] == toks[0][0]] or last
        if len(last) == 1:
            name = names[last[0]]
        else:
            close = difflib.get_close_matches(n, list(names), 1, 0.82)
            name = names[close[0]] if close else None
    if not name:
        return None, f'{pk.get("player")} is not on the props.cash board' + (f' ({sport.upper()})' if sport else '')
    es = [e for e in board if e['player'] == name and (not sport or e['sport'] == sport)]
    mk = canon_market(pk.get('market'), sorted({e['market'] for e in es}))
    same = [e for e in es if e['market'] == mk]
    if not same:
        return None, f'no {mk} prop for {name} on the board (has: {", ".join(sorted({e["market"] for e in es}))})'
    line = pk.get('line')
    return min(same, key=lambda e: abs(e['line'] - (line if line is not None else e['line']))), None

def pct(x):
    return '–' if x is None else f'{x:.0%}'

def report(data, picks):
    board = data['board']
    L = [f'Data: NFL scraped {data["scraped"].get("nfl")}, NBA scraped {data["scraped"].get("nba")}; agent built {data.get("built")}', '']
    results = []
    for i, pk in enumerate(picks, 1):
        side = side_of(pk.get('side'))
        e, err = find(board, pk)
        head = f'{i}. {pk.get("player")} {side} {pk.get("line", "")} {pk.get("market", "")}'
        if not e:
            L += [head + ' -> NOT ANALYZED', '   ' + err, '']
            results.append(dict(pick=pk, verdict='NOT ANALYZED', why=err)); continue
        v = verdict(e, side)
        price = e['over'] if side == 'Over' else e['under']
        est = side == 'Under' and e['under_est']
        L.append(f'{i}. {e["player"]} {side} {pk.get("line", e["line"])} {e["market"]} ({e["sport"].upper()}) -> {v}')
        L.append(f'   {e["team"]} vs {e["opp"]} | {e["kickoff"]} | {e["pos"]}, {e["arch"] or "no type"} | agent side {e["side"]}'
                 f'{" (" + e["conf"] + ")" if e["conf"] else ""}{" | lane " + e["lane"] if e.get("lane") else ""}'
                 f' | board price {price}{" est." if est else ""}' + (f', yours {pk["odds"]}' if pk.get('odds') is not None else ''))
        s = e['signals']
        L.append(f'   score {e["score"]:+.2f}, core {e["core"]:+.2f} | ' + ', '.join(
            f'{k} {v_[0]:+.2f}' for k, v_ in s.items() if v_[1]))
        a, ps = e['arch_sum'], e['pos_sum']
        if a['n']:
            L.append(f'   same type vs {e["opp"]}: {a["overs"]}/{a["n"]} over ({pct(a["rate"])} vs {pct(a["imp"])} priced), median {a["med"]:+}')
        if ps['n']:
            L.append(f'   all {e["pos"]}s vs {e["opp"]}: {ps["overs"]}/{ps["n"]} over ({pct(ps["rate"])} vs {pct(ps["imp"])} priced), median {ps["med"]:+}')
        if e['comp_games']:
            L.append('   comps: ' + '; '.join(f'{g[0]} {g[1]}->{g[2]} {g[3]}' for g in e['comp_games']))
        fl = e.get('form_lane')
        if fl:
            L.append(f'   {fl["lane"]} lane: ' + (f'{fl["rebCh"]} reb chances = {fl["chances"]}x line' if fl['lane'] == 'Chances'
                     else f'hits {pct(fl["rate"])} vs {pct(fl["fair"])} priced, L20 {fl["L20"]}%, L5 {fl["L5"]}%'))
        f = e['form']
        L.append(f'   form: L10 {f.get("L10")}%, season {f.get("season")}% ({f.get("n")} gms), L10 avg {f.get("l10avg")}'
                 + (f' | projection {e["projection"]}' if e.get('projection') is not None else '')
                 + (f' | DvP rank {e["dvp"]}' if e.get('dvp') else ''))
        for w in e.get('why') or []:
            L.append('   not a play: ' + w)
        for r in e.get('risks') or []:
            L.append('   risk: ' + r)
        if pk.get('line') is not None and pk['line'] != e['line']:
            L.append(f'   note: board line is {e["line"]}; the read is at that line, yours is {pk["line"]}')
        L.append('')
        results.append(dict(pick=pk, verdict=v, entry=e))
    return '\n'.join(L), results

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('picks', help='picks JSON file, or - for stdin')
    ap.add_argument('--agent', help='agent.html that already has DATA.board')
    ap.add_argument('--index', help='picks page (index.html) with the embedded props.cash data')
    ap.add_argument('--json', help='also write results as JSON')
    a = ap.parse_args()
    picks = json.load(sys.stdin if a.picks == '-' else open(a.picks, encoding='utf-8'))
    if a.agent:
        data = board_from_agent_page(a.agent)
    else:
        idx = a.index
        if not idx:
            idx = os.path.join(tempfile.mkdtemp(prefix='agent_idx_'), 'index.html')
            with urllib.request.urlopen(LIVE, timeout=180) as r, open(idx, 'wb') as f:
                f.write(r.read())
        data = build_board(idx)
    text, results = report(data, picks)
    print(text)
    if a.json:
        json.dump(results, open(a.json, 'w'), indent=1)

if __name__ == '__main__':
    main()
