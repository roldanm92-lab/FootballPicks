"""Run the betting agent over a list of picks you supply (instead of the whole board).

Usage:
  python agent/analyze_picks.py picks.json            # picks from a file
  python agent/analyze_picks.py - < picks.json        # or stdin
  options: --index PATH (page with the embedded props.cash data; default: download the live
           index.html from GitHub), --json OUT (also write full results as JSON)

picks.json is a list of objects:
  {"player": "Toumani Camara", "market": "Rebounds", "line": 5.5, "side": "Over",
   "odds": -115, "sport": "nba"}
  odds and sport are optional. Market names accept common shorthand (pts, reb, PRA, rec yds, ...).

For each pick the agent's usual rules run on that exact player/market/line/price:
the signals (archetype, position, comps vs the defense, form, projection, DvP), the gate
(Strong / Lean / Watch / no play) and the self-check (play types losing in the replay are Watch).
The verdict says whether the agent backs the pick, is neutral on it, or leans the other way.
Standard library only.
"""
import os, re, json, sys, tempfile, argparse, difflib, copy, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = 'https://raw.githubusercontent.com/roldanm92-lab/FootballPicks/main/index.html'
SOURCES = {'nfl': 'EMBEDDED_PROPS', 'nba': 'EMBEDDED_NBA_PROPS'}

ALIASES = {
    # NBA
    'pts': 'Points', 'points': 'Points', 'reb': 'Rebounds', 'rebs': 'Rebounds', 'rebounds': 'Rebounds',
    'ast': 'Assists', 'asts': 'Assists', 'assists': 'Assists', '3pm': '3-Pointers', '3pt': '3-Pointers',
    'threes': '3-Pointers', '3s': '3-Pointers', '3-pointers': '3-Pointers', '3 pointers': '3-Pointers',
    'pra': 'Pts + Reb + Ast', 'p+r+a': 'Pts + Reb + Ast', 'pts+reb+ast': 'Pts + Reb + Ast',
    'pr': 'Pts + Reb', 'p+r': 'Pts + Reb', 'pts+reb': 'Pts + Reb', 'pa': 'Pts + Ast', 'p+a': 'Pts + Ast',
    'pts+ast': 'Pts + Ast', 'ra': 'Reb + Ast', 'r+a': 'Reb + Ast', 'reb+ast': 'Reb + Ast',
    'stl': 'Steals', 'steals': 'Steals', 'blk': 'Blocks', 'blocks': 'Blocks', 'to': 'Turnovers',
    'turnovers': 'Turnovers', 'stocks': 'Steals + Blocks', 'stl+blk': 'Steals + Blocks',
    'dd': 'Double Double', 'double double': 'Double Double',
    # NFL
    'pass yds': 'Pass Yards', 'passing yards': 'Pass Yards', 'pass yards': 'Pass Yards',
    'rush yds': 'Rush Yards', 'rushing yards': 'Rush Yards', 'rush yards': 'Rush Yards',
    'rec yds': 'Receiving Yards', 'receiving yards': 'Receiving Yards', 'rec yards': 'Receiving Yards',
    'rec': 'Receptions', 'recs': 'Receptions', 'receptions': 'Receptions', 'catches': 'Receptions',
    'atd': 'Anytime TD', 'anytime td': 'Anytime TD', 'anytime touchdown': 'Anytime TD', 'td': 'Anytime TD',
    'pass td': 'Pass TD', 'pass tds': 'Pass TD', 'passing tds': 'Pass TD', 'completions': 'Pass Completions',
    'comp': 'Pass Completions', 'attempts': 'Pass Attempts', 'pass att': 'Pass Attempts',
    'rush att': 'Rush Attempts', 'carries': 'Rush Attempts', 'rush+rec yds': 'Rush + Rec Yards',
    'rush + rec yds': 'Rush + Rec Yards', 'scrimmage yards': 'Rush + Rec Yards',
    'pass+rush yds': 'Pass + Rush Yards', 'ints': 'Interceptions Thrown', 'int': 'Interceptions Thrown',
    'targets': 'Targets', 'longest reception': 'Longest Reception', 'longest rush': 'Longest Rush',
    'tackles': 'Tackles', 'tackles+assists': 'Tackles + Assists',
}

def load_index(path):
    if path:
        return open(path, encoding='utf-8').read()
    with urllib.request.urlopen(LIVE, timeout=120) as r:
        return r.read().decode('utf-8')

def extract(html, name):
    m = re.search(r'window\.' + name + r'\s*=\s*(.*?);\s*\n', html)
    return json.loads(m.group(1)) if m else None

def canon_market(m, markets):
    k = re.sub(r'\s+', ' ', str(m).strip().lower()).replace(' + ', '+')
    for cand in (k, k.replace('+', ' + ')):
        if cand in ALIASES:
            return ALIASES[cand]
    for mk in markets:
        if mk.lower() == str(m).strip().lower():
            return mk
    close = difflib.get_close_matches(str(m).strip().lower(), [x.lower() for x in markets], 1, 0.75)
    return next((mk for mk in markets if close and mk.lower() == close[0]), str(m).strip())

def side_of(s):
    s = str(s).strip().lower()
    return 'Over' if s in ('o', 'over', 'more', 'yes', 'higher') else ('Under' if s in ('u', 'under', 'less', 'no', 'lower') else None)

def pay(o):
    return o / 100 if o > 0 else 100 / -o

def season_roi(agent, backtest):
    """same replay ROI the page's self-check uses, per (sport, over/under)"""
    core = lambda x: (3 * x['arch'][0] + 1.5 * x['pos'][0] + 2 * x['comps'][0]) / 6.5 if x['na'] >= 3 else 0
    out = {}
    for sp in SOURCES:
        res = backtest.bt(sp)
        for kind in ('over', 'under'):
            n = u = 0
            for x in res:
                c, r = core(x), x['r']
                if kind == 'over' and c >= 0.25 and r['odds'] <= 200 and x['comps'][1] >= 2 and x['comps'][0] >= 0.3:
                    win, o = r['hit'], r['odds']
                elif kind == 'under' and c <= -0.35 and -250 <= r['odds'] <= 150:
                    win, o = (1 - r['hit']) if r['res'] != r['line'] else 0, agent.under_odds_model(r['odds'])
                else:
                    continue
                n += 1; u += pay(o) if win else -1
            out[(sp, kind)] = (n, u / n if n else 0.0)
    return out

class Board:
    def __init__(self, agent, sport, d):
        self.agent, self.sport, self.d = agent, sport, d
        self.rows = agent.build_rows(d)
        self.arch = agent.build_archetypes(d, sport)
        self.comps = agent.build_comps(self.rows, self.arch, agent.defense_tiers(self.rows))
        self.markets = sorted({p['market'] for p in d['props']})
        self.names = {}
        for p in d['props']:
            self.names.setdefault(agent.norm(p['player']), p['player'])
        for n in d.get('players', {}):
            self.names.setdefault(agent.norm(n), n)

    def find_player(self, name):
        n = self.agent.norm(name)
        if n in self.names:
            return self.names[n]
        toks = n.split()
        if toks:  # "J. Brunson", "Brunson"
            last = [k for k in self.names if k.split()[-1:] == toks[-1:]]
            if len(toks) > 1:
                last = [k for k in last if k[0] == toks[0][0]] or last
            if len(last) == 1:
                return self.names[last[0]]
        close = difflib.get_close_matches(n, list(self.names), 1, 0.82)
        return self.names[close[0]] if close else None

def evaluate_pick(agent, board, pick, roi):
    sport, d = board.sport, board.d
    player = board.find_player(pick['player'])
    mkt = canon_market(pick.get('market', ''), board.markets)
    side = side_of(pick.get('side', 'Over'))
    line = pick.get('line')
    odds = pick.get('odds')
    base = dict(input=pick, sport=sport, player=player or pick['player'], market=mkt, line=line, side=side)
    if not player:
        return dict(base, verdict='NOT FOUND', why=f'{pick["player"]} is not in the {sport.upper()} props.cash data.')
    same = [p for p in d['props'] if p['player'] == player and p['market'] == mkt]
    notes = []
    if same:
        prop = copy.deepcopy(min(same, key=lambda p: abs((p['line'] or 0) - (line if line is not None else p['line']))))
        if line is not None and prop['line'] != line:
            notes.append(f'props.cash line is {prop["line"]}; evaluated at your {line} '
                         f'(form hit rates are still at {prop["line"]})')
            prop['line'] = line
        elif line is None:
            line = prop['line']
    else:
        pl = d.get('players', {}).get(player)
        if not pl or not pl.get('opp'):
            mk = sorted({p['market'] for p in d['props'] if p['player'] == player})
            return dict(base, verdict='NOT FOUND',
                        why=f'No {mkt} prop for {player} on the board' + (f' (has: {", ".join(mk)})' if mk else '') + '.')
        if line is None:
            return dict(base, verdict='NOT FOUND', why=f'No {mkt} prop for {player} on the board, and no line given.')
        prop = dict(player=player, team=pl['team'], pos=pl['pos'], opp=pl['opp'], game=pl['game'], market=mkt,
                    line=line, side='O', odds=None, hit={}, hitN={}, projection=None, tdProb=None, dvp=None)
        notes.append(f'{mkt} is not on the props.cash board for {player}: defense signals only (no form/projection/DvP)')
    # price: user's odds for their side; the other side priced the agent's usual way
    over_odds = prop.get('odds')
    under_override = None
    if odds is not None:
        if side == 'Over':
            over_odds = odds
        else:
            under_override = odds
            if over_odds is None:  # back out an over price from the under (model is symmetric enough)
                over_odds = -odds if abs(odds) >= 100 else -110
    if over_odds is None:
        over_odds = -110; notes.append('no price given or on the board: assumed -110')
    prop['odds'] = over_odds
    dd = dict(d, props=[prop])
    orig = agent.live_unders
    def lu(data):
        live = orig(data)
        if under_override is not None:
            live = dict(live); live[(player, mkt, line)] = dict(consensus=under_override, best=under_override, best_book='yours')
        return live
    agent.live_unders = lu
    try:
        res = agent.evaluate(dd, sport, board.rows, board.arch, board.comps)
    finally:
        agent.live_unders = orig
    if not res:
        return dict(base, verdict='NOT EVALUATED', why=f'{mkt} is a market the agent skips.')
    r = res[0]
    conf = r['conf']
    if conf in ('Strong', 'Lean'):
        n, roi_v = roi.get((sport, 'over' if r['side'] == 'Over' else 'under'), (0, -1))
        if n < 30 or roi_v < 0:
            conf = 'Watch'; notes.append(f'self-check: {sport.upper()} {r["side"].lower()}s are {roi_v:+.1%} over {n} '
                                         f'bets in the replay, so the agent shows this as Watch only')
    # why it did or didn't pass the gate
    sgn = 1 if r['side'] == 'Over' else -1
    sig = r['signals']
    gate = []
    if sig['arch'][1] < 3:
        gate.append('fewer than 3 same-archetype games vs this defense (core score not used)')
    if abs(r['score']) < 0.15:
        gate.append(f'overall score {r["score"]:+.2f} is too close to zero (needs ±0.15)')
    if len(r['against']) > 1:
        gate.append('signals against: ' + ', '.join(r['against']))
    if r['side'] == 'Over':
        if not (sig['comps'][1] >= 2 and sig['comps'][0] >= 0.3):
            gate.append(f'comps don\'t back it (comps {sig["comps"][0]:+.2f} on {sig["comps"][1]:.0f} games; needs +0.30 on 2+)')
        if r['core'] < 0.25:
            gate.append(f'core {r["core"]:+.2f} below +0.25')
        if sport == 'nba' and not gate:
            gate.append('NBA overs are capped at Watch')
    else:
        if sport == 'nba':
            gate.append('the agent doesn\'t play NBA unders')
        elif r['core'] > -0.35:
            gate.append(f'core {r["core"]:+.2f} not at or below -0.35')
    gate += [x for x in r['risks'] if 'listed Out' in x or 'listed Doubtful' in x]
    if r['conf'] in ('Strong', 'Lean'):  # passed the gate; only the self-check (a note) demoted it
        gate = []
    agrees = r['side'] == side
    if agrees and conf:
        verdict = f'BACKS IT ({conf})'
    elif abs(r['score']) < 0.15 and not conf:
        verdict = 'NO EDGE EITHER WAY'
    elif agrees:
        verdict = 'SAME SIDE, NO PLAY'
    elif conf:
        verdict = f'AGAINST (agent has {r["side"]} {conf})'
    else:
        verdict = f'LEANS {r["side"].upper()}, NO PLAY'
    return dict(base, player=player, line=line, verdict=verdict, agent_side=r['side'], conf=conf,
                score=r['score'], core=r['core'], signals=sig, arch=r['arch'], opp=r['opp'], game=r['game'],
                kickoff=r['kickoff'], odds_used=r['odds'], price_est=r['price_est'],
                arch_sum=r['arch_sum'], pos_sum=r['pos_sum'], comps=r['comps'], comp_games=r['comp_games'],
                form=r['form'], projection=r['projection'], dvp=r['dvp'], risks=r['risks'],
                teammates_out=r['teammates_out'], gate=[] if conf in ('Strong', 'Lean') else gate, notes=notes)

def fmt_sum(s):
    if not s['n']:
        return 'no games'
    return f'{s["overs"]}/{s["n"]} over ({s["rate"]:.0%} vs {s["imp"]:.0%} priced), median {s["med"]:+}'

def report(results, scraped):
    L = [f'Data: NFL scraped {scraped.get("nfl")}, NBA scraped {scraped.get("nba")}', '']
    for i, r in enumerate(results, 1):
        head = f'{i}. {r["player"]} {r["side"] or "?"} {r["line"]} {r["market"]} ({r["sport"].upper()}) -> {r["verdict"]}'
        L.append(head)
        if 'score' not in r:
            L.append('   ' + r['why']); L.append(''); continue
        s = r['signals']
        L.append(f'   vs {r["opp"]} | {r["kickoff"]} | archetype {r["arch"] or "unknown"} | price {r["odds_used"]}'
                 + (' (est.)' if r['price_est'] else ''))
        L.append(f'   score {r["score"]:+.2f}, core {r["core"]:+.2f} | ' +
                 ', '.join(f'{k} {v[0]:+.2f}' + (f' (n={v[1]:g})' if k in ('arch', 'pos', 'comps') else '')
                           for k, v in s.items() if v[1]))
        L.append(f'   same archetype vs {r["opp"]}: {fmt_sum(r["arch_sum"])}')
        L.append(f'   same position vs {r["opp"]}: {fmt_sum(r["pos_sum"])}')
        if r['comp_games']:
            L.append('   comps vs this defense: ' + '; '.join(f'{a} {b}->{c} {o}' for a, b, c, o in r['comp_games']))
        f = r['form']
        if f.get('L10') is not None or f.get('season') is not None:
            L.append(f'   form: L10 {f.get("L10")}% , season {f.get("season")}% (n={f.get("n")}), L10 avg {f.get("l10avg")}'
                     + (f' | projection {r["projection"]}' if r['projection'] is not None else '')
                     + (f' | DvP rank {r["dvp"]}' if r['dvp'] else ''))
        for g in r['gate']:
            L.append('   no play because: ' + g)
        for x in r['risks']:
            if 'listed Out' not in x and 'listed Doubtful' not in x:
                L.append('   risk: ' + x)
        if r['teammates_out']:
            L.append('   teammates out: ' + ', '.join(r['teammates_out']))
        for n in r['notes']:
            L.append('   note: ' + n)
        L.append('')
    return '\n'.join(L)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('picks', help='picks JSON file, or - for stdin')
    ap.add_argument('--index', help='local index.html with the embedded data (default: live site)')
    ap.add_argument('--json', help='write full results here')
    a = ap.parse_args()
    picks = json.load(sys.stdin if a.picks == '-' else open(a.picks))
    html = load_index(a.index)
    data_dir = tempfile.mkdtemp(prefix='agent_data_')
    os.environ['AGENT_DATA_DIR'] = data_dir
    datas = {}
    for sp, name in SOURCES.items():
        d = extract(html, name)
        if d:
            datas[sp] = d
            json.dump(d, open(os.path.join(data_dir, f'{sp}.json'), 'w'))
    sys.path.insert(0, HERE)
    import agent, backtest  # after the data folder is set
    roi = season_roi(agent, backtest)
    boards = {sp: Board(agent, sp, d) for sp, d in datas.items()}
    results = []
    for pk in picks:
        sp = (pk.get('sport') or '').lower()
        order = [sp] if sp in boards else [s for s in ('nba', 'nfl') if s in boards]
        best = None
        for s in order:
            r = evaluate_pick(agent, boards[s], pk, roi)
            if 'score' in r or best is None:
                best = r
            if 'score' in r:
                break
        results.append(best)
    scraped = {sp: d.get('scraped_at') for sp, d in datas.items()}
    print(report(results, scraped))
    if a.json:
        json.dump(dict(scraped=scraped, results=results), open(a.json, 'w'), indent=1)

if __name__ == '__main__':
    main()
