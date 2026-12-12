"""The whole props.cash board as the agent sees it, for the "My picks" sub-tab and for chat analysis.

build_agent.py embeds board_entries() in agent.html (DATA.board). The My picks tab (agent_custom.js) and
analyze_picks.py look a pick up there and compare its side with the agent's.
Each entry is one board prop: the agent's side, its confidence after every check (gate, lanes, self-check,
stale data), the signals, and - when it is not a play - why not.
2026-12-12. Standard library only.
"""
from agent import (implied, under_odds_model, live_unders, raw_imp, FORM_EDGE, FORM_L5, FORM_L20,
                   FORM_SKIP, CHANCES_MIN)


def _lane_why(d, p):
    """why an NBA over is not in the Form / Chances lanes (one short line)"""
    odds, h = p.get('odds'), p.get('hit') or {}
    if odds is None:
        return None
    fair = implied(odds)
    if p['market'] == 'Rebounds':
        ch = (((d.get('players') or {}).get(p['player']) or {}).get('adv') or {}).get('rebCh_l10')
        if not ch:
            return 'Chances lane: no rebound-chances data for him'
        return (f'Chances lane: {ch} rebound chances (last 10) = {ch / max(p["line"], 0.5):.1f}x the line; '
                f'needs {CHANCES_MIN}x')
    if p['market'] in FORM_SKIP:
        return f'Form lane skips {p["market"]}'
    if h.get('L10') is None:
        return 'Form lane: no hit-rate data'
    n26 = (p.get('hitN') or {}).get('2026') or 0
    parts = [(h['L10'] / 100, 10)] + ([(h['2026'] / 100, n26)] if h.get('2026') is not None and n26 else [])
    rate = sum(a * b for a, b in parts) / sum(b for _, b in parts)
    bits = [f'hits {rate:.0%} vs {fair:.0%} priced ({(rate - fair) * 100:+.0f} pts; needs +{FORM_EDGE * 100:.0f})']
    if h.get('L20') is not None:
        bits.append(f'L20 {h["L20"]}% ({h["L20"] - fair * 100:+.0f} pts; needs +{FORM_L20 * 100:.0f})')
    if h.get('L5') is not None:
        bits.append(f'L5 {h["L5"]}% (needs {FORM_L5}%)')
    return 'Form lane: ' + ', '.join(bits) + '. Avoid rules (blowout bench, low total, same-position starter out) can also drop it'


def why_not(d, sport, r, p):
    """reasons this prop is not a Strong/Lean play on the agent's side"""
    if r['conf'] in ('Strong', 'Lean'):
        return []
    out = []
    if r.get('demoted'):
        out.append(f'{sport.upper()} {r["side"].lower()}s are losing money in the agent\'s replay right now, so they show as Watch only')
    if r.get('stale'):
        out.append('the props.cash data is stale, so plays show as Watch only')
    if r['conf'] == 'Watch' and (r.get('demoted') or r.get('stale')):
        return out
    sig, sgn = r['signals'], 1 if r['side'] == 'Over' else -1
    if sig['arch'][1] < 3:
        out.append('fewer than 3 same-type players have faced this defense in this market, so the matchup core isn\'t used')
    if abs(r['score']) < 0.15:
        out.append(f'overall score {r["score"]:+.2f} is close to zero (needs at least 0.15 either way)')
    if len(r['against']) > 1:
        out.append('more than one signal disagrees')
    if r['side'] == 'Over':
        if not (sig['comps'][1] >= 2 and sig['comps'][0] >= 0.3):
            out.append(f'comps don\'t back the over (comps {sig["comps"][0]:+.2f} over {sig["comps"][1]:g} games; needs +0.30 over 2+)')
        if r['core'] < 0.25:
            out.append(f'matchup core {r["core"]:+.2f} (needs +0.25)')
        if sport == 'nba':
            out.append('NBA overs from the matchup model are Watch at most; NBA plays come from the Form / Chances lanes')
            lw = _lane_why(d, p)
            if lw:
                out.append(lw)
    else:
        if sport == 'nba':
            out.append('the agent doesn\'t play NBA unders (they lost in the replay)')
        elif r['core'] > -0.35:
            out.append(f'matchup core {r["core"]:+.2f} (unders need -0.35 or lower)')
    out += [x for x in r['risks'] if 'listed Out' in x or 'listed Doubtful' in x]
    return out


def board_entries(d, sport, res):
    """compact board rows (res = agent.run(...)[-1] after build_agent's self-check / stale passes)"""
    live = live_unders(d)
    props = {(p['player'], p['market'], p['line']): p for p in d['props']}
    out = []
    for r in res:
        p = props.get((r['player'], r['market'], r['line']))
        if not p:
            continue
        lu = live.get((p['player'], p['market'], p['line']))
        over = p.get('odds')
        under = lu['consensus'] if lu else (under_odds_model(over) if over is not None else None)
        out.append(dict(
            sport=sport, player=r['player'], team=r['team'], pos=r['pos'], arch=r['arch'], opp=r['opp'],
            game=r['game'], kickoff=r['kickoff'], market=r['market'], line=r['line'],
            over=over, under=under, under_est=not lu,
            side=r['side'], conf=r['conf'], lane=r.get('lane'), score=r['score'], core=r['core'],
            agree=r['agree'], against=r['against'], signals=r['signals'],
            arch_sum=r['arch_sum'], pos_sum=r['pos_sum'], comps=r['comps'][:3], comp_games=r['comp_games'][:4],
            arch_games=r['arch_games'][:4], form=r['form'], projection=r['projection'], tdProb=r['tdProb'],
            dvp=r['dvp'], total=r['total'], spread=r['spread'], fav=r['fav'],
            risks=[x for x in r['risks'] if not x.startswith('thin')], teammates_out=r['teammates_out'][:3],
            form_lane=r.get('form_lane'), why=why_not(d, sport, r, p)))
    return out


def verdict(e, side):
    """the agent's take on a pick of `side` ('Over'/'Under') for board entry e -> (code, text)"""
    same = e['side'] == side
    conf = e['conf']
    if same and conf in ('Strong', 'Lean'):
        return 'back', f'Agent backs it ({conf})'
    if same and conf == 'Watch':
        return 'watch', 'Agent likes the same side, Watch only'
    if not same and conf in ('Strong', 'Lean'):
        return 'against', f'Agent is against it: it plays the {e["side"]} ({conf})'
    if abs(e['score']) < 0.15 and not conf:
        return 'none', 'No edge either way'
    if same:
        return 'lean', 'Leans the same way, not a play'
    return 'opp', f'Leans the {e["side"].lower()}' + (' (Watch)' if conf == 'Watch' else ', not a play')
