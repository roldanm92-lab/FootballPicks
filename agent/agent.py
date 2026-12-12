"""Betting agent v1 — reasons over props.cash data the way the playbook describes.

Every signal asks the same question: does this beat the PRICE, not a coin flip?
  arch    same-archetype players vs this defense: hit rate minus the odds' implied chance
  pos     same-position players vs this defense: same measure
  comps   players who perform like this one vs similar defenses, against this defense
  form    the player's own hit rate vs tonight's implied chance
  proj    props.cash projection vs the line
  dvp     defense-vs-position rank for the stat
Risks: injury status, teammates out, blowout spread, heavy juice, thin samples.
"""
import os
import re, json, math, statistics, collections, sys
DATA_DIR = os.environ.get('AGENT_DATA_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))

from under_prices import fit_model, under_imp_from_over, raw_imp, to_american, live_unders

# How books price the under given the over, learned from every both-sides book quote in the data
# (NFL + NBA pooled; hold is ~6.5-7.5%). Used to strip the vig and to price unders in the backtest.
_MODEL = []
for _sp in ('nfl', 'nba'):
    try:
        _MODEL += fit_model(json.load(open(os.path.join(DATA_DIR, f'{_sp}.json'))))
    except FileNotFoundError:
        pass
_bins = collections.defaultdict(list)
for _x, _y, _n in _MODEL:
    _bins[_x].append((_y, _n))
UNDER_MODEL = sorted((x, sum(y * n for y, n in v) / sum(n for _, n in v), sum(n for _, n in v)) for x, v in _bins.items())

def under_odds_model(over_odds):
    return to_american(under_imp_from_over(UNDER_MODEL, over_odds))

# ---------- helpers ----------
def norm(name):
    n = re.sub(r"[.'’]", "", name.lower())
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", n)
    return re.sub(r"\s+", " ", n).strip()

def implied(odds):
    """fair (no-vig) chance of the OVER, using the modeled under price as the other side"""
    if odds is None:
        return None
    o = raw_imp(odds)
    return o / (o + under_imp_from_over(UNDER_MODEL, odds))

def date_key(md, season):
    m, d = (int(x) for x in md.split('/'))
    return (season if m >= 7 else season + 1, m, d)

def lean_from(excess, n, k=6):
    """excess = hit rate minus implied chance; scaled to [-1,1], shrunk for small samples"""
    if not n:
        return 0.0
    return max(-1.0, min(1.0, excess / 0.25)) * (n / (n + k))

def margin(res, line):
    return (res - line) / max(abs(line), 1.0)

# ---------- archetypes ----------
NBA_PT = ['PRBallHandler', 'Isolation', 'Transition', 'Spotup', 'OffScreen', 'Handoff',
          'PRRollman', 'Cut', 'OffRebound', 'Postup', 'Misc']

def build_archetypes(d, sport):
    """normalized name -> archetype. props.cash roles first, then a classifier for the rest."""
    arch = {norm(n): r['type'] for n, r in d['roles'].items() if r.get('type')}
    if sport == 'nba':
        # learn each props.cash type's play-type mix, then classify unlabeled players by nearest mix
        cent = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in d['roles'].values():
            if not r.get('type') or not r.get('mix'):
                continue
            v = dict(r['mix'])
            for k in NBA_PT:
                cent[(r['pos'], r['type'])][k].append(v.get(k, 0))
        cent = {k: {pt: statistics.mean(v) for pt, v in vv.items()} for k, vv in cent.items()}
        for name, p in d['players'].items():
            if norm(name) in arch or not p.get('playTypes'):
                continue
            v = {t['type']: t['share'] for t in p['playTypes']}
            cands = [(k, c) for k, c in cent.items() if k[0] == p['pos']] or list(cent.items())
            best = min(cands, key=lambda kc: sum((v.get(pt, 0) - kc[1].get(pt, 0)) ** 2 for pt in NBA_PT))
            arch[norm(name)] = best[0][1]
    if sport == 'nfl':
        lines = collections.defaultdict(list); posof = {}
        for tv in d['teams'].values():
            for pos, mm in tv['vsPosLog'].items():
                for mkt, rows in mm.items():
                    for r in rows:
                        lines[(norm(r[0]), mkt)].append(r[2]); posof[norm(r[0])] = pos
        for p in d['props']:
            lines[(norm(p['player']), p['market'])].append(p['line']); posof.setdefault(norm(p['player']), p['pos'])
        med = lambda p, m: statistics.median(lines[(p, m)]) if lines.get((p, m)) else None
        for p, pos in posof.items():
            if p in arch:
                continue
            if pos == 'TE':
                ry = med(p, 'Receiving Yards')
                if ry is not None:
                    arch[p] = 'Receiving TE' if ry >= 38 else ('Secondary TE' if ry >= 22 else 'Blocking TE')
            elif pos == 'QB':
                rush, py = med(p, 'Rush Yards'), med(p, 'Pass Yards')
                if rush is not None and rush >= 25:
                    arch[p] = 'Dual-threat QB'
                elif py is not None:
                    arch[p] = 'Pocket passer' if py >= 235 else 'Game manager'
    return arch

# ---------- defense logs ----------
def build_rows(d):
    out = []
    for dteam, tv in d['teams'].items():
        for pos, mm in tv['vsPosLog'].items():
            for mkt, rows in mm.items():
                for r in rows:
                    name, res, line, odds, team, md, season, hit = r
                    if res is None or line is None or odds is None:
                        continue
                    out.append(dict(def_=dteam, pos=pos, mkt=mkt, player=norm(name), disp=name, res=res,
                                    line=line, odds=odds, imp=implied(odds), team=team,
                                    dk=date_key(md, season), season=season, hit=1 if res > line else 0))
    return out

def defense_tiers(rows, before=None):
    agg = collections.defaultdict(list)
    for r in rows:
        if before and r['dk'] >= before:
            continue
        agg[(r['def_'], r['pos'], r['mkt'])].append(r['hit'] - r['imp'])
    by_pm = collections.defaultdict(list)
    for (dt, pos, mkt), ms in agg.items():
        if len(ms) >= 3:
            by_pm[(pos, mkt)].append((statistics.mean(ms), dt))
    tiers = {}
    for (pos, mkt), lst in by_pm.items():
        lst.sort(); n = len(lst)
        for i, (_, dt) in enumerate(lst):
            tiers[(dt, pos, mkt)] = 'tough' if i < n / 3 else ('mid' if i < 2 * n / 3 else 'soft')
    return tiers

def build_comps(rows, arch, tiers, before=None):
    """comps = same archetype, similar results vs line against the same TYPES of defense"""
    prof = collections.defaultdict(lambda: collections.defaultdict(list)); pos_of = {}
    for r in rows:
        if before and r['dk'] >= before:
            continue
        t = tiers.get((r['def_'], r['pos'], r['mkt']))
        if t:
            prof[r['player']][(r['mkt'], t)].append(r['hit'] - r['imp'])
            pos_of[r['player']] = r['pos']
    vec = {p: {k: statistics.mean(v) for k, v in pv.items()} for p, pv in prof.items()}
    groups = collections.defaultdict(list)
    for p in vec:
        if p in arch:
            groups[(pos_of[p], arch[p])].append(p)
    comps = {}
    for members in groups.values():
        for p in members:
            scored = []
            for q in members:
                if q == p:
                    continue
                shared = set(vec[p]) & set(vec[q])
                if len(shared) < 4:
                    continue
                dist = math.sqrt(sum((vec[p][k] - vec[q][k]) ** 2 for k in shared) / len(shared))
                scored.append((q, round(1 / (1 + 3 * dist), 3), len(shared)))
            scored.sort(key=lambda x: -x[1])
            comps[p] = scored[:6]
    return comps

def summarize(sel):
    if not sel:
        return dict(n=0, overs=0, rate=None, imp=None, med=None)
    n = len(sel)
    return dict(n=n, overs=sum(r['hit'] for r in sel), rate=round(sum(r['hit'] for r in sel) / n, 3),
                imp=round(statistics.mean(r['imp'] for r in sel), 3),
                med=round(statistics.median(r['res'] - r['line'] for r in sel), 1))

def excess_lean(sel, k=6):
    """season-weighted (this season 1.0, last 0.5) hit rate minus implied chance"""
    if not sel:
        return 0.0, 0
    top = max(r['season'] for r in sel)
    w = [1.0 if r['season'] == top else 0.5 for r in sel]
    ex = sum(wi * (r['hit'] - r['imp']) for wi, r in zip(w, sel)) / sum(w)
    return lean_from(ex, sum(w), k), sum(w)

# ---------- the agent ----------
WEIGHTS = dict(arch=3.0, pos=1.5, comps=2.0, form=1.0, proj=1.5, dvp=0.75)
SKIP_MKTS = {'Sacks', 'Field Goals', 'Kicking Points', 'Extra Points', 'Interceptions', 'Triple Double'}
TD_MKTS = {'Anytime TD', '1Q Anytime TD', 'Double Double'}

def signals_for(sport, prop, rows_by_dpm, arch, comps, before=None):
    name = norm(prop['player']); pos = 'RB' if prop['pos'] == 'FB' else prop['pos']
    mkt, opp = prop['market'], prop['opp']
    pos_rows = [r for r in rows_by_dpm.get((opp, pos, mkt), []) if r['player'] != name
                and (before is None or r['dk'] < before)]
    a = arch.get(name)
    arch_rows = [r for r in pos_rows if a and arch.get(r['player']) == a]
    sig = {'pos': excess_lean(pos_rows), 'arch': excess_lean(arch_rows, 4)}
    cl = comps.get(name, [])
    comp_rows = [(r, s) for q, s, _ in cl for r in pos_rows if r['player'] == q]
    if comp_rows:
        ws = sum(s for _, s in comp_rows)
        ex = sum(s * (r['hit'] - r['imp']) for r, s in comp_rows) / ws
        sig['comps'] = (lean_from(ex, len(comp_rows), 3), len(comp_rows))
    else:
        sig['comps'] = (0.0, 0)
    return sig, a, pos_rows, arch_rows, comp_rows, cl

def evaluate(d, sport, rows, arch, comps):
    games = {g['id']: g for g in d['games']}
    players = d['players']
    live = live_unders(d)
    by = collections.defaultdict(list)
    for r in rows:
        by[(r['def_'], r['pos'], r['mkt'])].append(r)
    out = []
    for p in d['props']:
        mkt, line, odds = p['market'], p['line'], p.get('odds')
        if mkt in SKIP_MKTS or odds is None:
            continue
        imp_over = implied(odds)
        sig, a, pos_rows, arch_rows, comp_rows, cl = signals_for(sport, p, by, arch, comps)
        # own form vs tonight's price
        h = p.get('hit') or {}; n26 = (p.get('hitN') or {}).get('2026', 0) or 0
        parts = [(h.get('L10'), 10), (h.get('2026'), n26)]
        parts = [(r / 100, n) for r, n in parts if r is not None and n]
        if parts:
            rate = sum(r * n for r, n in parts) / sum(n for _, n in parts)
            sig['form'] = (lean_from(rate - imp_over, min(20, sum(n for _, n in parts)), 10), 1)
        else:
            sig['form'] = (0.0, 0)
        if mkt not in TD_MKTS and p.get('projection') is not None:
            sig['proj'] = (max(-1, min(1, (p['projection'] - line) / max(line, 1) * 5)), 1)
        elif p.get('tdProb') is not None:
            sig['proj'] = (max(-1, min(1, (p['tdProb'] / 100 - imp_over) * 4)), 1)
        else:
            sig['proj'] = (0.0, 0)
        if p.get('dvp'):
            n_t = 30 if sport == 'nba' else 32
            sig['dvp'] = ((p['dvp'] - (n_t + 1) / 2) / ((n_t - 1) / 2), 1)
        else:
            sig['dvp'] = (0.0, 0)

        maxs = sum(WEIGHTS[k] for k, v in sig.items() if v[1])
        score = sum(WEIGHTS[k] * v[0] for k, v in sig.items()) / maxs if maxs else 0
        side = 'Over' if score >= 0 else 'Under'
        sgn = 1 if score >= 0 else -1
        agree = [k for k, v in sig.items() if v[1] and v[0] * sgn > 0.05]
        against = [k for k, v in sig.items() if v[1] and v[0] * sgn < -0.15]

        g = games.get(p['game'], {}); pl = players.get(p['player'], {})
        risks = []
        for rr in pl.get('roster') or []:
            if norm(rr[0]) == norm(p['player']) and rr[2] in ('Questionable', 'Doubtful', 'Out'):
                risks.append(f"{p['player']} listed {rr[2]} ({rr[3]})")
        outs = [f"{rr[0]} ({rr[1]}, {rr[2]})" for rr in (pl.get('roster') or [])
                if norm(rr[0]) != norm(p['player']) and rr[2] in ('Out', 'Doubtful')]
        if g.get('spread') is not None and abs(g['spread']) >= (10 if sport == 'nba' else 9.5):
            risks.append(f"big spread ({g['fav']} {g['spread']}): blowout / bench risk")
        if sig['arch'][1] < 3:
            risks.append('thin archetype sample vs this defense')

        # Prices: overs at the scraped over price; unders at the live book consensus when props.cash
        # lists one at this line, else the price modeled from the over (flagged as estimated).
        lu = live.get((p['player'], mkt, line))
        if lu:
            u_price, u_best, u_book, u_est = lu['consensus'], lu['best'], lu['best_book'], False
        else:
            u_price = under_odds_model(odds); u_best, u_book, u_est = u_price, None, True
        if side == 'Over':
            priceable = odds <= (400 if mkt in TD_MKTS else 200)
        else:
            priceable = mkt not in TD_MKTS and -250 <= odds <= 150 and raw_imp(u_price) <= 0.615  # under no worse than -160
        # Gate tuned to the walk-forward replay with real hold (backtest_report.txt):
        #   NFL unders: core <= -0.35 -> +5.7% on 547 bets.
        #   Overs: only when comps agree; core >= 0.25 -> +11.1% (179), >= 0.35 -> +14.8% (124).
        #   NBA: unders lost badly (-44.8% on 48 bets) -> none; comps overs capped at 'Watch'.
        core = (3 * sig['arch'][0] + 1.5 * sig['pos'][0] + 2 * sig['comps'][0]) / 6.5 \
            if sig['arch'][1] >= 3 else 0.0
        comps_agree = sig['comps'][1] >= 2 and sig['comps'][0] * sgn >= 0.3
        conf = None
        if priceable and len(against) <= 1 and score * sgn >= 0.15:
            if side == 'Over' and comps_agree and core >= 0.25:
                conf = 'Watch' if sport == 'nba' else ('Strong' if core >= 0.35 and not against else 'Lean')
            elif side == 'Under' and sport == 'nfl' and core <= -0.35:
                conf = 'Strong' if (comps_agree and not against and not u_est) else 'Lean'
        if any(('listed Out' in r) or ('listed Doubtful' in r) for r in risks):
            conf = None
        if conf == 'Strong' and any('listed Questionable' in r for r in risks):
            conf = 'Lean'

        out.append(dict(
            sport=sport, player=p['player'], team=p['team'], pos=p['pos'], arch=a, opp=p['opp'],
            game=p['game'], kickoff=g.get('kickoff'), market=mkt, line=line, odds=odds if side == 'Over' else u_price, side=side,
            best_odds=odds if side == 'Over' else u_best, best_book=u_book if side == 'Under' else None,
            price_est=(side == 'Under' and u_est),
            score=round(score, 3), core=round(core, 3), conf=conf, agree=agree, against=against,
            signals={k: [round(v[0], 2), round(v[1], 1)] for k, v in sig.items()},
            arch_sum=summarize(arch_rows), pos_sum=summarize(pos_rows),
            comps=[(q, s) for q, s, _ in cl[:4]],
            comp_games=[(r['disp'], r['line'], r['res'], 'O' if r['hit'] else 'U') for r, _ in comp_rows][:6],
            arch_games=[(r['disp'], r['line'], r['res'], f"{r['dk'][1]}/{r['dk'][2]}/{str(r['dk'][0])[2:]}")
                        for r in sorted(arch_rows, key=lambda r: r['dk'], reverse=True)][:8],
            form=dict(L10=h.get('L10'), season=h.get('2026'), n=n26, l10avg=p.get('l10avg')),
            projection=p.get('projection'), tdProb=p.get('tdProb'), dvp=p.get('dvp'),
            total=g.get('total'), spread=g.get('spread'), fav=g.get('fav'),
            teammates_out=outs[:5], risks=risks))
    return out

# ---------- NBA form lane (v1.4, 2026-11-09) ----------
# v1.4: every props.cash field was tested on the snapshot history (see project note nba_form_matchup_backtest_addendum.md).
# Only the L20 hit rate added real value: lane plays whose L20 hit rate also beats the price by 10+ points went
# 199-146, +11.5% (345 bets; to 11/1 +9.4%, 11/2+ +16.4%); lane plays WITHOUT that went -25% in both halves -> dropped.
# Tested, no stable edge (shown on cards as context only): defense rank / splits, matchup rating, projection, H2H,
# last-season hit rate, minutes trend, position ranks, favorability, shot zones, play types, opponent points allowed,
# recent scoring, team records, line vs last meeting, books' no-vig price (vs the modeled one) and best-book price,
# back-to-backs / rest (player and opponent) and home/road hit rates at the line.
# A walk-forward model on all fields together predicted worse than the books' prices.
# Backtest on every pre-game snapshot in the repo history (10/20-11/8, 19,910 graded overs, all overs -8.6%):
#   own hit rate (L10 + season, weighted) beats the no-vig price by 25+ points, L5 >= 60%, healthy, one prop per player,
#   minus three avoid rules, odds <= +200  ->  +5.1% on 424 bets (both halves positive). Unproven: Watch only.
# Tested and NOT used (no edge or not stable): defense rank, soft-defense + boosts (-0.1% on 651), high totals,
# teammate out as a boost (worse: books already move the line), minutes trend, 1+ threes (-15.8%).
FORM_EDGE, FORM_L5, FORM_L20 = 0.25, 60, 0.10
FORM_SKIP = {'Turnovers', '1Q Rebounds', '1Q Assists', 'Steals', 'Blocks', '1Q 3-Pointers', '1Q Pts + Reb + Ast',
             '3-Pointers', 'Double Double', 'Triple Double', 'Rebounds'}   # rebounds go through the Chances lane
# v1.5: rebound overs only when the player's last-10 rebound CHANCES (props.cash feed) are >= 2.4x the line:
# 95-56, +16.5% (151 bets; both halves +). Form lane without rebounds: 169-119, +12.7% (288).
CHANCES_MIN = 2.4
FORM_BACKTEST = dict(label='NBA Form + Chances lanes, backtest 10/20-11/8', n=439, roi=0.140)
# Live record of the lanes' logged plays (plays_log.json graded vs props.cash box scores, 2026-11-27):
#   293-252, -0.1% on 545; 11/9-11/17 -8.7% (272), 11/18-11/25 +8.5% (273). Update when re-graded.
FORM_LIVE = dict(label='NBA Form + Chances lanes, live 11/9-11/25', n=545, roi=-0.001)
POS_GROUP = {'PG': 'G', 'SG': 'G', 'G': 'G', 'SF': 'F', 'PF': 'F', 'F': 'F', 'C': 'C'}

def form_lane(d, res):
    """Tag NBA overs whose own hit rate clearly beats the price (see notes above). Adds lane='Form', conf Watch."""
    games = {g['id']: g for g in d['games']}
    totals = [g['total'] for g in d['games'] if g.get('total')]
    med = statistics.median(totals) if totals else None
    players = d['players']
    mins = lambda n: ((players.get(n) or {}).get('minutes') or {}).get('season') or 0
    cands = {}
    for p in d['props']:
        mkt, odds, h = p['market'], p.get('odds'), p.get('hit') or {}
        roster = (players.get(p['player']) or {}).get('roster') or []
        if odds is None or odds > 200 or any(norm(r[0]) == norm(p['player']) and r[2] in ('Questionable', 'Doubtful', 'Out')
                                             for r in roster):
            continue
        g = games.get(p['game'], {})
        sp = g.get('spread'); team_sp = None if sp is None else (sp if g.get('fav') == p['team'] else -sp)
        if mkt == 'Rebounds':   # ---- Chances lane
            adv = (players.get(p['player']) or {}).get('adv') or {}
            ch = adv.get('rebCh_l10')
            if ch and ch / max(p['line'], 0.5) >= CHANCES_MIN and not (team_sp is not None and abs(team_sp) >= 10 and mins(p['player']) < 24):
                fair = implied(odds)
                k = (p['player'], p['game'])
                score = ch / max(p['line'], 0.5) / 10
                if k not in cands or score > cands[k][1]:
                    tot_rel = (g['total'] - med) if (g.get('total') and med) else None
                    cands[k] = (p, score, None, fair, tot_rel, team_sp, [], 'Chances', round(ch / max(p['line'], 0.5), 2))
            continue
        if mkt in FORM_SKIP or h.get('L10') is None or h.get('L5') is None or h['L5'] < FORM_L5:
            continue
        n26 = (p.get('hitN') or {}).get('2026') or 0
        parts = [(h['L10'] / 100, 10)] + ([(h['2026'] / 100, n26)] if h.get('2026') is not None and n26 else [])
        rate = sum(a * b for a, b in parts) / sum(b for _, b in parts)
        fair = implied(odds); edge = rate - fair
        if edge < FORM_EDGE:
            continue
        if h.get('L20') is None or h['L20'] / 100 - fair < FORM_L20:
            continue   # the hot streak must also show over the last 20
        tot_rel = (g['total'] - med) if (g.get('total') and med) else None
        key_out = [(r[0], r[1]) for r in roster if norm(r[0]) != norm(p['player']) and r[2] in ('Out', 'Doubtful')
                   and mins(r[0]) >= 24]
        # avoid rules (losing in both halves of the backtest)
        if team_sp is not None and abs(team_sp) >= 10 and mins(p['player']) < 24:
            continue   # bench player, likely blowout: -12%
        if mkt in ('Points', 'Pts + Reb + Ast') and tot_rel is not None and tot_rel <= -2:
            continue   # scoring over in a low-total game: -16%
        if any(POS_GROUP.get(pos) == POS_GROUP.get(p['pos']) for _, pos in key_out):
            continue   # same-position starter out: line already bumped, -16%
        k = (p['player'], p['game'])
        if k not in cands or edge > cands[k][1]:
            cands[k] = (p, edge, rate, fair, tot_rel, team_sp, key_out, 'Form', None)
    from datetime import datetime, timedelta, date
    try:
        from zoneinfo import ZoneInfo; ET = ZoneInfo('America/New_York')
    except Exception:
        ET = None
    def gdate(g):
        try:
            t = datetime.fromisoformat(g['time'].replace('Z', '+00:00'))
            return (t.astimezone(ET) if ET else t - timedelta(hours=5)).date()
        except Exception:
            return None
    def ldate(md, ref):
        m, dd = map(int, md.split('/'))
        return date(ref.year if m <= ref.month else ref.year - 1, m, dd)
    def last_game(name, ref):
        lg = ((players.get(name) or {}).get('log') or {}).get('Points') or []
        ds = [ldate(x[0], ref) for x in lg if ldate(x[0], ref) < ref]
        return max(ds) if ds else None
    team_last = {}
    def rest_ctx(p, g):
        # back-to-back / rest days for the player and the opponent (from game logs), home/road hit rate at this line
        gd = gdate(g)
        if not gd:
            return {}
        lp = last_game(p['player'], gd)
        if p['opp'] not in team_last:
            ds = [last_game(n, gd) for n, q in players.items() if q.get('team') == p['opp']]
            ds = [x for x in ds if x]
            team_last[p['opp']] = max(ds) if ds else None
        lo = team_last[p['opp']]
        road = g.get('home') != p['team']
        lg = ((players.get(p['player']) or {}).get('log') or {}).get(p['market']) or []
        same = [x for x in lg if x[2] is not None and x[1].startswith('@') == road]
        return dict(rest=None if not lp else (gd - lp).days - 1, opp_rest=None if not lo else (gd - lo).days - 1,
                    venue='road' if road else 'home', venue_hits=sum(1 for x in same if x[2] > p['line']), venue_n=len(same))
    idx = {(r['player'], r['market'], r['line']): r for r in res}
    tagged = 0
    for p, edge, rate, fair, tot_rel, team_sp, key_out, lane, chances in cands.values():
        r = idx.get((p['player'], p['market'], p['line']))
        if r is None:
            continue
        if r['side'] != 'Over':
            if r['conf']:
                continue   # the main model has a play on the under; leave it
            r.update(side='Over', odds=p['odds'], best_odds=p['odds'], best_book=None, price_est=False, agree=[], against=[])
        r['lane'] = lane if not r['conf'] else 'Comps + ' + lane
        r['conf'] = 'Lean'   # own replay: +11.5% on 345 bets; self-check in build_agent leaves Form plays alone
        pl = players.get(p['player']) or {}
        bk = (pl.get('books') or {}).get(p['market']) or {}
        rows = [b for b in (bk.get('rows') or []) if b[1] is not None] if bk.get('line') == p['line'] else []
        best = max(rows, key=lambda b: b[1]) if rows else None
        if best and best[1] > p['odds']:
            r['best_odds'], r['best_book'] = best[1], best[0]
        adv = pl.get('adv') or {}
        opp_t = (d.get('teams') or {}).get(p['opp']) or {}
        own_t = (d.get('teams') or {}).get(p['team']) or {}
        stat_key = {'Points': 'PTS', 'Rebounds': 'TRB', 'Assists': 'AST', 'Pts + Reb + Ast': 'PRA', 'Pts + Reb': 'PR',
                    'Pts + Ast': 'PA', 'Reb + Ast': 'RA', 'Steals + Blocks': 'SB', '1Q Points': 'Q1PTS'}.get(p['market'])
        ww = [w for w in (pl.get('withWithout') or []) if w.get('status') in ('Out', 'Doubtful')]
        r['form_lane'] = dict(lane=lane, chances=chances, edge=round(edge, 3), rate=None if rate is None else round(rate, 3),
                              fair=round(fair, 3), L5=p['hit'].get('L5'),
                              usage=adv.get('usage_l10'), potAst=adv.get('astOpp_l10'), rebCh=adv.get('rebCh_l10'),
                              fga=adv.get('fga_l10'), tpa=adv.get('tpa_l10'),
                              oppPace=opp_t.get('pace'), ownPace=own_t.get('pace'),
                              oppDefRank=(opp_t.get('defOverall') or {}).get(stat_key, [None, None])[1] if stat_key else None,
                              wo=[[w['teammate'], w.get('gamesWithout'), (w.get('splits') or {}).get(
                                  {'Points': 'Points', 'Rebounds': 'Rebounds', 'Assists': 'Assists'}.get(p['market'], 'Points'))]
                                  for w in ww][:2],
                              L10=p['hit'].get('L10'), L20=p['hit'].get('L20'), H2H=p['hit'].get('H2H'),
                              last_season=p['hit'].get('2025'), matchup=p.get('matchupRating'),
                              minutes=pl.get('minutes'), nbooks=len(rows), **rest_ctx(p, games.get(p['game'], {})),
                              tot_rel=None if tot_rel is None else round(tot_rel, 1), team_spread=team_sp,
                              key_out=[f'{n} ({pos})' for n, pos in key_out])
        tagged += 1
    return tagged

def run(sport, path):
    d = json.load(open(path))
    rows = build_rows(d)
    arch = build_archetypes(d, sport)
    tiers = defense_tiers(rows)
    comps = build_comps(rows, arch, tiers)
    res = evaluate(d, sport, rows, arch, comps)
    if sport == 'nba':
        form_lane(d, res)
    return d, rows, arch, tiers, comps, res

if __name__ == '__main__':
    for sport in sys.argv[1:] or ['nfl', 'nba']:
        d, rows, arch, tiers, comps, res = run(sport, os.path.join(DATA_DIR, f'{sport}.json'))
        plays = [r for r in res if r['conf']]
        cover = sum(1 for p in d['props'] if norm(p['player']) in arch) / len(d['props'])
        print(sport, 'props', len(res), 'plays', len(plays), collections.Counter(r['conf'] for r in plays),
              f'archetype coverage {cover:.0%}', 'players with comps', sum(1 for v in comps.values() if v))
        json.dump(res, open(os.path.join(DATA_DIR, f'{sport}_eval.json'), 'w'), indent=1)
