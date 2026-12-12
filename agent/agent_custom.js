/* My picks: run the betting agent on props you choose (2026-12-12).
   Used in two places, both written by Betting Agent\build_agent.py:
   - agent.html: a "My picks" sub-tab next to the agent's own plays      -> AgentCustom.page()
   - the picks page (index.html): a "My picks" sub-tab inside the Agent view, plus "+ Agent" buttons
     on expert pick rows that match a props.cash prop                     -> AgentCustom.hub()
   The analysis itself is computed by the PC build (agent_board.py) for every prop on the board and
   embedded in agent.html as DATA.board; this file only looks picks up and explains the agent's take.
   Picks are kept in this browser (localStorage "agent_custom_picks"), shared by both pages. */
(function(){
'use strict';
if (window.AgentCustom) return;
const KEY = 'agent_custom_picks';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtOdds = o => o == null || o === '' ? '' : (+o > 0 ? '+' + (+o) : '' + (+o));
const pct = x => x == null ? '–' : Math.round(x * 100) + '%';
// names and pick text: accents, apostrophes and suffixes dropped; dots between digits kept (38.5);
// other dots dropped (dot=''), or turned into spaces (dot=' ') so "G.Nwawuihe" reads as "g nwawuihe"
const norm = (s, dot) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/(\d)\.(\d)/g, '$1~$2').replace(/\./g, dot || '').replace(/['’]/g, '')
  .replace(/\b(jr|sr|ii|iii|iv|v)\b/g, '').replace(/[^a-z0-9+~ ]/g, ' ').replace(/~/g, '.').replace(/\s+/g, ' ').trim();
const NAMES = {arch:'Archetype vs defense', pos:'Position vs defense', comps:'Comps vs defense', form:'Own hit rate', proj:'Projection', dvp:'Defense rank'};

let DATA = null, BOARD = [], IDX = null, host = null;
function load(){ try { return JSON.parse(localStorage.getItem(KEY) || '[]'); } catch(e) { return []; } }
function save(list){ try { localStorage.setItem(KEY, JSON.stringify(list)); } catch(e) {} }
let picks = load();
window.addEventListener('storage', e => { if (e.key === KEY) { picks = load(); renderPanel(); updateCount(); } });

/* ---------- board index and pick parsing ---------- */
function setData(d){
  DATA = d; BOARD = (d && d.board) || []; XG = null;
  IDX = {byPlayer: new Map(), names: []};
  for (const e of BOARD) {
    const k = e.sport + '|' + norm(e.player);
    if (!IDX.byPlayer.has(k)) { IDX.byPlayer.set(k, []); IDX.names.push({sport: e.sport, name: e.player, n: norm(e.player)}); }
    IDX.byPlayer.get(k).push(e);
  }
  IDX.names.sort((a, b) => b.n.length - a.n.length);
  const last = new Map();
  for (const x of IDX.names) { const l = x.n.split(' ').slice(-1)[0]; last.set(l, (last.get(l) || 0) + 1); }
  IDX.last = last;
}
const entriesFor = (sport, player) => (IDX && IDX.byPlayer.get(sport + '|' + norm(player))) || [];

// market words -> board market names (longest first so combos win)
const MK = [
  ['points rebounds assists','Pts + Reb + Ast'],['pts reb ast','Pts + Reb + Ast'],['pts+reb+ast','Pts + Reb + Ast'],['p+r+a','Pts + Reb + Ast'],['pra','Pts + Reb + Ast'],
  ['points rebounds','Pts + Reb'],['pts+reb','Pts + Reb'],['pts reb','Pts + Reb'],['p+r','Pts + Reb'],
  ['points assists','Pts + Ast'],['pts+ast','Pts + Ast'],['pts ast','Pts + Ast'],['p+a','Pts + Ast'],
  ['rebounds assists','Reb + Ast'],['reb+ast','Reb + Ast'],['reb ast','Reb + Ast'],['r+a','Reb + Ast'],
  ['steals blocks','Steals + Blocks'],['stl+blk','Steals + Blocks'],['stocks','Steals + Blocks'],
  ['three pointers','3-Pointers'],['3 pointers','3-Pointers'],['threes','3-Pointers'],['3pm','3-Pointers'],['3pt','3-Pointers'],['3s','3-Pointers'],
  ['double double','Double Double'],['triple double','Triple Double'],
  ['points','Points'],['pts','Points'],['rebounds','Rebounds'],['rebs','Rebounds'],['reb','Rebounds'],['assists','Assists'],['asts','Assists'],['ast','Assists'],
  ['steals','Steals'],['stl','Steals'],['blocks','Blocks'],['blk','Blocks'],['turnovers','Turnovers'],
  ['rush rec yards','Rush + Rec Yards'],['rush+rec','Rush + Rec Yards'],['rushing receiving yards','Rush + Rec Yards'],['scrimmage yards','Rush + Rec Yards'],
  ['pass rush yards','Pass + Rush Yards'],['pass+rush','Pass + Rush Yards'],
  ['passing yards','Pass Yards'],['pass yards','Pass Yards'],['pass yds','Pass Yards'],
  ['rushing yards','Rush Yards'],['rush yards','Rush Yards'],['rush yds','Rush Yards'],
  ['receiving yards','Receiving Yards'],['rec yards','Receiving Yards'],['rec yds','Receiving Yards'],
  ['passing touchdowns','Pass TD'],['passing tds','Pass TD'],['pass tds','Pass TD'],['pass td','Pass TD'],
  ['pass completions','Pass Completions'],['completions','Pass Completions'],['pass attempts','Pass Attempts'],
  ['rush attempts','Rush Attempts'],['carries','Rush Attempts'],['interceptions','Interceptions Thrown'],['ints','Interceptions Thrown'],
  ['longest reception','Longest Reception'],['longest rush','Longest Rush'],['longest pass','Longest Pass'],
  ['receptions','Receptions'],['catches','Receptions'],['recs','Receptions'],['targets','Targets'],
  ['tackles assists','Tackles + Assists'],['tackles','Tackles'],
  ['anytime touchdown','Anytime TD'],['anytime td','Anytime TD'],['to score','Anytime TD'],['atd','Anytime TD'],['td scorer','Anytime TD'],
  // Action Network shorthand (expert picks: "T.DeVito u29.5 Pass Att", "J.Cook o20.5 Rush Att", "o0.5 Int")
  ['pass att','Pass Attempts'],['pass comp','Pass Completions'],['rush att','Rush Attempts'],['int','Interceptions Thrown'],
  ['longest rec','Longest Reception'],['rec','Receptions'],['3pt made','3-Pointers'],['threes made','3-Pointers'],
  ['pts+rebs+asts','Pts + Reb + Ast'],['pts+rebs','Pts + Reb'],['pts+asts','Pts + Ast'],['rebs+asts','Reb + Ast'],
].sort((a, b) => b[0].length - a[0].length);
function findPlayer(t, sport, t2){
  if (!IDX) return null;
  const cands = IDX.names.filter(x => !sport || x.sport === sport);
  const has = w => (' ' + t + ' ').includes(' ' + w + ' ') || (!!t2 && (' ' + t2 + ' ').includes(' ' + w + ' '));
  let hit = cands.find(x => has(x.n));
  if (hit) return hit;
  hit = cands.find(x => { const p = x.n.split(' '); return p.length > 1 && has(p[0][0] + ' ' + p.slice(1).join(' ')); });
  if (hit) return hit;
  hit = cands.filter(x => { const l = x.n.split(' ').slice(-1)[0]; return l.length >= 5 && IDX.last.get(l) === 1 && has(l); });
  return hit.length === 1 ? hit[0] : null;
}
function parsePick(text, sport){
  const raw = String(text || '');
  // American odds (-110, +220), read first and taken out so they aren't mistaken for the line
  const od = [...raw.matchAll(/[+-]\d{3,4}(?![\d.])/g)].map(m => +m[0]).filter(v => Math.abs(v) >= 100);
  const r2 = raw.replace(/[+-]\d{3,4}(?![\d.])/g, ' ').replace(/(\d)([a-z])/gi, '$1 $2').replace(/\b([ou])(\d)/gi, '$1 $2');
  const t = norm(r2, ' '), t2 = norm(r2);
  const out = {text: raw.trim()};
  const pl = findPlayer(t, sport, t2);
  if (!pl) return out;
  out.sport = pl.sport; out.player = pl.name;
  // drop the name (any spelling) from the text before reading side / line / market
  const parts = pl.n.split(' '), forms = [pl.n, parts[0][0] + ' ' + parts.slice(1).join(' '), parts.slice(-1)[0]];
  let rest = ' ' + t + ' ';
  for (const f of forms) { if (rest.includes(' ' + f + ' ')) { rest = rest.replace(' ' + f + ' ', ' '); break; } }
  let m = /\b(over|under)\b\s*(\d+(?:\.\d+)?)?/.exec(rest) || /(?:^|\s)([ou])\s?(\d+(?:\.\d+)?)\b/.exec(rest);
  if (m) { out.side = m[1][0] === 'o' ? 'Over' : 'Under'; if (m[2]) out.line = +m[2]; }
  if (out.line == null) { const n = /\b(\d+\.5|\d+)\b/.exec(rest); if (n) out.line = +n[1]; }
  if (od.length) out.odds = od[0];
  const es = entriesFor(pl.sport, pl.name);
  const mks = new Set(es.map(e => e.market));
  const q1 = /\b(1 ?q|1 ?st quarter|first quarter|1 ?st qtr|q1)\b/.test(rest);
  // the market words right after "over 24.5" win; then anywhere in the text (rows can also mention other stats)
  const near = m ? ' ' + rest.slice(m.index + m[0].length).trim().split(' ').slice(0, 5).join(' ') + ' ' : '';
  for (let zone of [near, ' ' + rest + ' ']) {
    if (!zone.trim()) continue;
    zone = zone.replace(/ ?\+ ?/g, '+');
    for (const [w, mk] of MK) {
      const name = q1 && mks.has('1Q ' + mk) ? '1Q ' + mk : mk;
      if (zone.includes(' ' + w + ' ') && mks.has(name)) { out.market = name; break; }
    }
    if (out.market) break;
  }
  if (!out.market && out.line != null) { const at = es.filter(e => e.line === out.line); if (at.length === 1) out.market = at[0].market; }
  if (out.market === 'Anytime TD' || out.market === 'Double Double') { out.side = out.side || 'Over'; if (out.line == null) out.line = 0.5; }
  return out;
}
function entryFor(pk){
  const es = entriesFor(pk.sport, pk.player).filter(e => e.market === pk.market);
  if (!es.length) return null;
  return es.reduce((a, b) => Math.abs(b.line - (pk.line ?? b.line)) < Math.abs(a.line - (pk.line ?? a.line)) ? b : a);
}

/* ---------- the agent's take ---------- */
function verdict(e, side){
  const same = e.side === side, c = e.conf;
  if (same && (c === 'Strong' || c === 'Lean')) return ['back', `Agent backs it · ${c}`];
  if (same && c === 'Watch') return ['watch', 'Same side · Watch only'];
  if (!same && (c === 'Strong' || c === 'Lean')) return ['against', `Agent is against it · plays the ${e.side} (${c})`];
  if (Math.abs(e.score) < 0.15 && !c) return ['none', 'No edge either way'];
  if (same) return ['lean', 'Leans the same way · not a play'];
  return ['opp', `Leans the ${e.side.toLowerCase()}` + (c === 'Watch' ? ' · Watch' : ' · not a play')];
}
const kickDate = k => { const m = /(\d+)\/(\d+),\s*(\d+):(\d+)\s*(AM|PM)/.exec(k || ''); if (!m) return null;
  const now = new Date(), mo = +m[1]; const y = now.getFullYear() + (now.getMonth() + 1 - mo > 6 ? 1 : mo - (now.getMonth() + 1) > 6 ? -1 : 0);
  return new Date(y, mo - 1, +m[2], (+m[3] % 12) + (m[5] === 'PM' ? 12 : 0), +m[4]); };
// Everything is stated from the side the user picked: board data counts overs, so for an under pick the
// rates are flipped (went under = didn't go over; pushes count as under) and signals read + = your side.
const sgnTxt = x => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x);
function reasons(e, side){
  side = side || e.side;
  const U = side === 'Under', w = U ? 'under' : 'over', flip = x => U ? 1 - x : x;
  const out = [], a = e.arch_sum || {}, s = e.pos_sum || {}, f = e.form || {}, fl = e.form_lane;
  if (fl && !U) {
    if (fl.lane === 'Chances') out.push(['Chances lane', `${fl.rebCh} rebound chances a game (last 10) = ${fl.chances}x the line of ${e.line}; the price implies ${pct(fl.fair)}.`]);
    else out.push(['Form lane', `Hits ${pct(fl.rate)} (L10 + season), L20 ${fl.L20 ?? '–'}%, L5 ${fl.L5 ?? '–'}%; the price implies ${pct(fl.fair)} → ${Math.round(fl.edge * 100)} pts of edge.`]);
  }
  const med = m => `Median result ${m > 0 ? '+' : ''}${m} vs their line.`;
  if (a.n) out.push(['Same type vs ' + e.opp, `${e.arch} players went ${w} ${U ? a.n - a.overs : a.overs} of ${a.n} (${pct(flip(a.rate))}); the ${w} was priced at ${pct(flip(a.imp))}. ${med(a.med)}`,
    (e.arch_games || []).map(g => `${g[0]} ${g[1]}→${g[2]} (${g[3]})`).join(' · ')]);
  if (s.n) out.push(['All ' + e.pos + 's vs ' + e.opp, `Went ${w} ${U ? s.n - s.overs : s.overs} of ${s.n} (${pct(flip(s.rate))}); the ${w} was priced at ${pct(flip(s.imp))}. ${med(s.med)}`]);
  if ((e.comp_games || []).length) {
    const hits = e.comp_games.filter(g => g[3] === (U ? 'U' : 'O')).length;
    out.push(['Comps vs ' + e.opp, `Closest comps: ${(e.comps || []).map(c => c[0]).join(', ')}. ${hits} of ${e.comp_games.length} of their games here went ${w}.`,
      e.comp_games.map(g => `${g[0]} ${g[1]}→${g[2]} ${g[3]}`).join(' · ')]);
  }
  const hr = x => x == null ? '–' : (U ? 100 - x : x) + '%';
  const ex = e.tdProb != null ? `TD chance ${e.tdProb}%` : (e.projection != null ? `Projection ${e.projection} vs line ${e.line}` : '');
  out.push(['Player & market', `Went ${w} ${e.line}: L10 ${hr(f.L10)}, season ${hr(f.season)} (${f.n ?? 0} gms). L10 avg ${f.l10avg ?? '–'}. ${ex}${ex ? '. ' : ''}Defense rank ${e.dvp ?? '–'} (1 = toughest).`,
    `Game total ${e.total ?? '–'}, spread ${e.fav ?? ''} ${e.spread ?? ''}`]);
  const k = U ? -1 : 1;
  const sg = Object.entries(e.signals || {}).filter(([, v]) => v[1]).map(([n, v]) => `${NAMES[n] || n} ${sgnTxt(+(k * v[0]).toFixed(2))}`);
  if (sg.length) out.push([`Signals (+ = favors the ${w})`, `Score ${sgnTxt(+(k * e.score).toFixed(3))} · matchup core ${sgnTxt(+(k * e.core).toFixed(3))}`, sg.join(' · ')]);
  return out;
}
// why the agent doesn't back the side the user picked
function sideWhy(e, side){
  if (side === e.side) return e.why || [];
  const out = [], w = side.toLowerCase(), sc = Math.abs(e.score).toFixed(2);
  if (e.conf) out.push(`The agent has a ${e.conf} play on the ${e.side.toLowerCase()} here.`);
  else if (Math.abs(e.score) >= 0.15) out.push(`Its signals point to the ${e.side.toLowerCase()} (score ${sc} toward the ${e.side.toLowerCase()}), so it has no case for the ${w}.`);
  else out.push(`Its signals are split (score ${sc}, needs 0.15), so nothing clearly favors the ${w} either.`);
  const sig = e.signals || {}, comps = sig.comps || [0, 0];
  if (side === 'Under') {
    if (e.sport === 'nba') out.push('The agent doesn\'t play NBA unders: they have lost money in its replay.');
    else out.push(`NFL unders need a matchup core of −0.35 or lower (more under); this one is ${sgnTxt(+e.core.toFixed(2))}.`);
  } else {
    if (e.sport === 'nba') out.push('NBA overs come from the Form / Chances lanes, and this prop isn\'t in one.');
    else out.push(`NFL overs need comps backing (+0.30 over 2+ games) and a matchup core of +0.25 or higher; this one has comps ${sgnTxt(+comps[0].toFixed(2))} over ${comps[1]} games, core ${sgnTxt(+e.core.toFixed(2))}.`);
  }
  return out;
}

/* ---------- styles + panel ---------- */
const CSS = `
.ac-tabs{display:flex;gap:6px;margin:0 0 12px;flex-wrap:wrap}
.ac-tabs button{font:inherit;font-weight:600;background:transparent;color:inherit;border:1px solid rgba(128,128,128,.4);border-radius:99px;padding:6px 14px;cursor:pointer}
.ac-tabs button[aria-pressed="true"]{background:#1f6b45;border-color:#1f6b45;color:#fff}
.ac-wrap{display:grid;gap:12px}
.ac-box{border:1px solid rgba(128,128,128,.35);border-radius:8px;padding:12px 14px;display:grid;gap:10px}
.ac-box h3{margin:0;font-size:1rem}
.ac-row{display:flex;flex-wrap:wrap;gap:8px;align-items:end}
.ac-row label{display:grid;gap:3px;font-size:.75rem;text-transform:uppercase;letter-spacing:.05em;opacity:.75}
.ac-row input,.ac-row select,.ac-box textarea{font:inherit;font-size:.95rem;text-transform:none;letter-spacing:0;background:transparent;color:inherit;border:1px solid rgba(128,128,128,.45);border-radius:6px;padding:6px 8px;min-width:0}
.ac-row input[type=number]{width:90px}
.ac-row .ac-player{width:220px;max-width:100%}
.ac-box textarea{width:100%;min-height:70px;box-sizing:border-box;opacity:1}
.ac-btn{font:inherit;font-weight:600;background:transparent;color:inherit;border:1px solid rgba(128,128,128,.5);border-radius:6px;padding:6px 12px;cursor:pointer}
.ac-btn.primary{background:#1f6b45;border-color:#1f6b45;color:#fff}
.ac-msg{font-size:.88rem;opacity:.8}
.ac-card{border:1px solid rgba(128,128,128,.35);border-left-width:4px;border-radius:8px;padding:12px 14px;display:grid;gap:8px;min-width:0}
.ac-card.back{border-left-color:#2e9e62}.ac-card.against{border-left-color:#d0533f}.ac-card.watch,.ac-card.lean{border-left-color:#d79a2b}.ac-card.opp{border-left-color:#c07a6f}.ac-card.none,.ac-card.nf{border-left-color:rgba(128,128,128,.6)}
.ac-top{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:baseline}
.ac-pick{font-weight:700;font-size:1.15rem}
.ac-v{font-size:.78rem;font-weight:700;text-transform:uppercase;letter-spacing:.06em;padding:3px 9px;border-radius:99px;background:rgba(128,128,128,.18)}
.ac-card.back .ac-v{background:rgba(46,158,98,.18);color:#2e9e62}.ac-card.against .ac-v{background:rgba(208,83,63,.18);color:#d0533f}.ac-card.watch .ac-v,.ac-card.lean .ac-v{background:rgba(215,154,43,.2);color:#c58a1f}
.ac-sub{font-size:.88rem;opacity:.75}
.ac-why{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px 16px}
.ac-k{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;opacity:.65}
.ac-g{font-size:.78rem;opacity:.65;overflow-wrap:anywhere;font-family:ui-monospace,monospace}
.ac-no{font-size:.9rem;margin:0;padding-left:18px}
.ac-risk{background:rgba(208,83,63,.14);color:#d0533f;border-radius:6px;padding:6px 10px;font-size:.88rem}
.ac-x{margin-left:auto;font-size:.85rem}
.ac-add{font:600 12px/1.6 system-ui,sans-serif;border:1px solid rgba(128,128,128,.5);background:transparent;color:inherit;border-radius:99px;padding:1px 9px;cursor:pointer;white-space:nowrap;flex:none}
.ac-add.on{background:#1f6b45;border-color:#1f6b45;color:#fff}
.ac-toast{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);background:#1f6b45;color:#fff;padding:9px 16px;border-radius:8px;font:600 14px system-ui,sans-serif;z-index:9999;box-shadow:0 4px 16px rgba(0,0,0,.3);max-width:90vw}
`;
function addCss(){ if (document.getElementById('acCss')) return; const s = document.createElement('style'); s.id = 'acCss'; s.textContent = CSS; document.head.appendChild(s); }
function toast(msg){ const t = document.createElement('div'); t.className = 'ac-toast'; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 2600); }

let panel = null, form = {};
function panelHtml(){
  return `<div class="ac-wrap">
  <div class="ac-box">
    <h3>Add a prop</h3>
    <div class="ac-row">
      <label>Sport<select class="ac-sport"><option value="">Any</option><option value="nba">NBA</option><option value="nfl">NFL</option></select></label>
      <label>Player<input class="ac-player" list="acPlayers" placeholder="Start typing a name" autocomplete="off"></label>
      <label>Market<select class="ac-market"><option value="">—</option></select></label>
      <label>Side<select class="ac-side"><option>Over</option><option>Under</option></select></label>
      <label>Line<input class="ac-line" type="number" step="0.5"></label>
      <label>Odds<input class="ac-odds" type="number" step="1" placeholder="opt."></label>
      <button class="ac-btn primary ac-go">Add to agent</button>
    </div>
    <datalist id="acPlayers"></datalist>
    <details><summary class="ac-msg">Or paste picks, one per line (e.g. "Jalen Brunson over 26.5 points -115")</summary>
      <textarea class="ac-paste" placeholder="Toumani Camara o5.5 reb&#10;Christian McCaffrey under 70.5 rush yds"></textarea>
      <div class="ac-row"><button class="ac-btn ac-pastego">Add these</button></div>
    </details>
    <div class="ac-msg ac-status"></div>
  </div>
  <div class="ac-row"><span class="ac-msg ac-count"></span><button class="ac-btn ac-x ac-clear">Clear all</button></div>
  <div class="ac-list"></div></div>`;
}
function mountPanel(el){
  panel = el; panel.innerHTML = panelHtml();
  const q = c => panel.querySelector(c);
  form = {sport: q('.ac-sport'), player: q('.ac-player'), market: q('.ac-market'), side: q('.ac-side'), line: q('.ac-line'), odds: q('.ac-odds'), status: q('.ac-status')};
  const fillPlayers = () => { q('#acPlayers').innerHTML = (IDX ? IDX.names : []).filter(x => !form.sport.value || x.sport === form.sport.value)
      .map(x => x.name).sort().map(n => `<option value="${esc(n)}">`).join(''); };
  const fillMarkets = () => {
    const sp = form.sport.value, nm = form.player.value;
    let es = sp ? entriesFor(sp, nm) : [...entriesFor('nba', nm), ...entriesFor('nfl', nm)];
    form.market.innerHTML = es.length ? es.map((e, i) => `<option value="${i}">${esc(e.market)} ${e.line}</option>`).join('') : '<option value="">—</option>';
    form.market._es = es; pickMarket();
  };
  const pickMarket = () => { const e = (form.market._es || [])[+form.market.value]; if (e) { form.line.value = e.line; } };
  form.sport.onchange = () => { fillPlayers(); fillMarkets(); };
  form.player.oninput = fillMarkets; form.player.onchange = fillMarkets;
  form.market.onchange = pickMarket;
  q('.ac-go').onclick = () => {
    const e = (form.market._es || [])[+form.market.value];
    if (!e) { form.status.textContent = 'Pick a player and market from the props.cash board first.'; return; }
    addPick({sport: e.sport, player: e.player, market: e.market, side: form.side.value,
             line: form.line.value === '' ? e.line : +form.line.value, odds: form.odds.value === '' ? null : +form.odds.value, src: 'manual'});
    form.status.textContent = `Added ${e.player} ${form.side.value} ${form.line.value} ${e.market}.`;
    form.odds.value = '';
  };
  q('.ac-pastego').onclick = () => {
    const lines = q('.ac-paste').value.split('\n').map(s => s.trim()).filter(Boolean);
    let ok = 0, bad = [];
    for (const l of lines) { const pk = parsePick(l, form.sport.value || null); if (pk.player && pk.market) { addPick(Object.assign(pk, {src: 'pasted'}), true); ok++; } else bad.push(l); }
    renderPanel(); updateCount();
    form.status.textContent = `Added ${ok} of ${lines.length}.` + (bad.length ? ` Not matched to a props.cash prop: ${bad.join(' | ')}` : '');
    if (!bad.length) q('.ac-paste').value = '';
  };
  q('.ac-clear').onclick = () => { if (!picks.length) return; picks = []; save(picks); renderPanel(); updateCount(); };
  panel.addEventListener('click', ev => {
    const b = ev.target.closest('[data-acdel]'); if (!b) return;
    picks = picks.filter(p => p.id !== b.dataset.acdel); save(picks); renderPanel(); updateCount();
  });
  fillPlayers(); renderPanel();
}
function addPick(pk, quiet){
  pk.id = pk.id || (Date.now().toString(36) + Math.random().toString(36).slice(2, 6));
  pk.added = new Date().toISOString();
  picks = picks.filter(p => !(p.sport === pk.sport && p.player === pk.player && p.market === pk.market && p.side === pk.side && p.line === pk.line));
  picks.unshift(pk); save(picks);
  if (!quiet) { renderPanel(); updateCount(); }
}
function stale(only){
  const out = [], lim = (DATA && DATA.stale_hours) || 10;
  for (const sp of only ? [only] : ['nfl', 'nba']) { const m = /(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d)/.exec(((DATA || {}).scraped || {})[sp] || ''); if (!m) continue;
    const h = (new Date() - new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5])) / 36e5; if (h > lim) out.push(`${sp.toUpperCase()} data is ${Math.round(h)} h old`); }
  return out;
}
function card(pk, opt){
  opt = opt || {};
  const e = BOARD.length ? entryFor(pk) : null;
  const label = `${esc(pk.player)} ${pk.side || ''} ${pk.line ?? ''} ${esc(pk.market || '')}`;
  const del = opt.controls != null ? opt.controls : `<button class="ac-btn ac-x" data-acdel="${esc(pk.id)}">Remove</button>`;
  if (!e) return `<article class="ac-card nf"><div class="ac-top"><span class="ac-pick">${label || esc(pk.text)}</span><span class="ac-v">Not on today's board</span>${del}</div>
    <div class="ac-sub">${pk.text && pk.text !== label ? esc(pk.text) + ' · ' : ''}This prop isn't in the latest props.cash data${BOARD.length ? '' : ' (the agent page hasn\'t been rebuilt with board data yet)'}, so the agent can't read it.</div></article>`;
  const [code, vtext] = verdict(e, pk.side);
  const price = pk.side === 'Over' ? e.over : e.under, est = pk.side === 'Under' && e.under_est;
  const notes = [];
  if (pk.line != null && pk.line !== e.line) notes.push(`The agent read is at the board line ${e.line}; yours is ${pk.line}. ` +
    ((pk.side === 'Over') === (pk.line < e.line) ? 'Yours is the easier number.' : 'Yours is the harder number, so the read is less favorable than shown.'));
  if (pk.odds != null && price != null && pk.odds !== price) notes.push(`${opt.head ? 'Their' : 'Your'} price ${fmtOdds(pk.odds)} vs board ${fmtOdds(price)}${est ? ' (estimated)' : ''}.`);
  const k = kickDate(e.kickoff); if (k && k < new Date()) notes.push('This game has started.');
  const st = stale(e.sport); if (st.length) notes.push('Stale data: ' + st.join('; ') + '. Treat the read with caution.');
  const why = sideWhy(e, pk.side);
  return `<article class="ac-card ${code}">
    <div class="ac-top"><span class="ac-pick">${label}</span><span class="ac-v">${esc(vtext)}</span>${e.lane ? `<span class="ac-v">${esc(e.lane)}</span>` : ''}
      <span class="ac-sub">${pk.odds != null ? fmtOdds(pk.odds) + (opt.head ? ' their price' : ' yours') + ' · ' : ''}board ${fmtOdds(price)}${est ? ' est.' : ''}</span>${del}</div>
    ${opt.head || ''}
    <div class="ac-sub">${esc(e.sport.toUpperCase())} · ${esc(e.pos)} · ${esc(e.arch || 'no type')} · ${esc(e.team)} vs ${esc(e.opp)} · ${esc(e.kickoff || '')} · agent's side: <b>${esc(e.side)}</b>${e.conf ? ' (' + esc(e.conf) + ')' : ''}${(e.agree || []).length ? ' · agrees: ' + e.agree.map(x => NAMES[x] || x).join(', ') : ''}</div>
    <div class="ac-why">${reasons(e, pk.side).map(r => `<div><div class="ac-k">${esc(r[0])}</div><div>${esc(r[1])}</div>${r[2] ? `<div class="ac-g">${esc(r[2])}</div>` : ''}</div>`).join('')}</div>
    ${why.length ? `<div><div class="ac-k">Why the agent doesn't back the ${esc((pk.side || '').toLowerCase())}</div><ul class="ac-no">${why.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
    ${(e.risks || []).length ? `<div class="ac-risk">Risk: ${esc(e.risks.join('; '))}</div>` : ''}
    ${(e.teammates_out || []).length ? `<div class="ac-sub">Teammates out: ${esc(e.teammates_out.join(', '))}</div>` : ''}
    ${notes.map(n => `<div class="ac-sub">Note: ${esc(n)}</div>`).join('')}
  </article>`;
}
function renderPanel(){
  if (!panel) return;
  const list = panel.querySelector('.ac-list'); if (!list) return;
  if (!BOARD.length) panel.querySelector('.ac-status').textContent = 'The agent page has no board data yet. It will after the next Run all or button B build.';
  const order = {back: 0, watch: 1, lean: 2, none: 3, opp: 4, against: 5, nf: 6};
  const rows = picks.map(pk => ({pk, c: card(pk)}));
  panel.querySelector('.ac-count').textContent = picks.length ? `${picks.length} pick${picks.length > 1 ? 's' : ''}` : '';
  list.innerHTML = rows.length ? rows.map(r => r.c).join('') : '<p class="ac-msg">No picks yet. Add one above, or tap "+ Agent" on an expert prop pick on the picks page.</p>';
}
let countEls = [];
function updateCount(){ countEls = countEls.filter(el => el.isConnected); for (const el of countEls) el.textContent = picks.length ? ` (${picks.length})` : ''; }
function tabs(onSwitch, mode){
  const bar = document.createElement('div'); bar.className = 'ac-tabs'; bar.setAttribute('role', 'group'); bar.setAttribute('aria-label', 'Agent views');
  const nx = expertGroups().filter(g => !(kickDate(g.e.kickoff) && kickDate(g.e.kickoff) < new Date())).length;
  bar.innerHTML = `<button data-acmode="agent" aria-pressed="${mode === 'agent'}"><span>Agent plays</span></button><button data-acmode="custom" aria-pressed="${mode === 'custom'}"><span>My picks<span class="ac-n"></span></span></button><button data-acmode="experts" aria-pressed="${mode === 'experts'}"><span>Expert picks${nx ? ` (${nx})` : ''}</span></button>`;
  bar.onclick = ev => { const b = ev.target.closest('[data-acmode]'); if (!b) return;
    bar.querySelectorAll('[data-acmode]').forEach(x => x.setAttribute('aria-pressed', x === b)); onSwitch(b.dataset.acmode); };
  countEls.push(bar.querySelector('.ac-n')); updateCount();
  return bar;
}
let MODE = 'agent';
try { MODE = localStorage.getItem('agent_custom_mode') || 'agent'; } catch(e) {}
if (/[?&#]mypicks\b/.test(location.href)) MODE = 'custom';
const setMode = m => { MODE = m; try { localStorage.setItem('agent_custom_mode', m); } catch(e) {} };

/* ---------- Expert picks: every NFL/NBA expert prop pick on the site, read by the agent ---------- */
// DATA.experts comes from build_agent.py (Action Network picks + game pages). Game picks (spreads, totals,
// moneylines) and props not on the props.cash board are left out. The same prop from several experts is one card.
let XG = null, xpanel = null;
const XF = {sport: '', game: '', v: 'all', started: false};
function expertGroups(){
  if (XG) return XG;
  const map = new Map();
  for (const x of (DATA && DATA.experts) || []) {
    const pk = parsePick(x.pick, x.sport);
    if (!pk.player || !pk.market) continue;
    pk.side = pk.side || 'Over';
    const e = entryFor(pk); if (!e) continue;
    const k = keyOf(pk);
    if (!map.has(k)) map.set(k, {pk, e, takers: []});
    map.get(k).takers.push(x);
  }
  XG = [...map.values()];
  return XG;
}
function mountExperts(el){
  xpanel = el;
  el.innerHTML = `<div class="ac-wrap"><div class="ac-row ac-xbar">
      <label>Sport<select class="ac-xsport"><option value="">All</option><option value="nba">NBA</option><option value="nfl">NFL</option></select></label>
      <label>Game<select class="ac-xgame"><option value="">All games</option></select></label>
      <label>Agent says<select class="ac-xv"><option value="all">Everything</option><option value="back">Agent backs it</option><option value="same">Agent on the same side</option><option value="against">Agent leans the other way</option></select></label>
      <label style="flex-direction:row;display:flex;gap:6px;align-items:center;text-transform:none;letter-spacing:0;font-size:.9rem"><input type="checkbox" class="ac-xst"> show started games</label>
    </div><div class="ac-msg ac-xcount"></div><div class="ac-list ac-xlist"></div></div>`;
  el.querySelector('.ac-xsport').onchange = ev => { XF.sport = ev.target.value; renderExperts(); };
  el.querySelector('.ac-xgame').onchange = ev => { XF.game = ev.target.value; renderExperts(); };
  el.querySelector('.ac-xv').onchange = ev => { XF.v = ev.target.value; renderExperts(); };
  el.querySelector('.ac-xst').onchange = ev => { XF.started = ev.target.checked; renderExperts(); };
  el.addEventListener('click', ev => {
    const b = ev.target.closest('[data-acx]'); if (!b) return;
    const g = expertGroups().find(x => keyOf(x.pk) === b.dataset.acx); if (!g) return;
    if (isAdded(g.pk)) { picks = picks.filter(p => keyOf(p) !== keyOf(g.pk)); save(picks); toast('Removed from My picks'); }
    else { addPick(Object.assign({}, g.pk, {src: g.takers.map(t => t.analyst).join(', ').slice(0, 80)}), true); toast('Added to My picks'); }
    renderPanel(); updateCount(); renderExperts();
  });
}
function renderExperts(){
  if (!xpanel) return;
  const list = xpanel.querySelector('.ac-xlist'); if (!list) return;
  const order = {back: 0, watch: 1, lean: 2, none: 3, opp: 4, against: 5};
  const now = new Date();
  let gs = expertGroups().map(g => Object.assign(g, {v: verdict(g.e, g.pk.side)[0]}));
  const all = gs.length;
  const live = g => XF.started || !(kickDate(g.e.kickoff) && kickDate(g.e.kickoff) < now);
  // game list follows the sport filter and the started toggle, sorted by start time
  const games = new Map();
  gs.filter(g => (!XF.sport || g.pk.sport === XF.sport) && live(g)).forEach(g => {
    const c = games.get(g.e.game) || {k: g.e.kickoff, sp: g.pk.sport, n: 0}; c.n++; games.set(g.e.game, c); });
  if (XF.game && !games.has(XF.game)) XF.game = '';
  const kd = k => (kickDate(k) || new Date(8.64e15)).getTime();
  const gsel = xpanel.querySelector('.ac-xgame');
  if (gsel) { gsel.innerHTML = '<option value="">All games</option>' + [...games.entries()].sort((a, b) => kd(a[1].k) - kd(b[1].k) || a[0].localeCompare(b[0]))
      .map(([g, c]) => `<option value="${esc(g)}">${esc(g)} · ${esc((c.k || '').replace(/^\w+ /, ''))} (${c.n})</option>`).join(''); gsel.value = XF.game; }
  gs = gs.filter(g => (!XF.sport || g.pk.sport === XF.sport) && live(g) && (!XF.game || g.e.game === XF.game) &&
    (XF.v === 'all' || (XF.v === 'back' && g.v === 'back') || (XF.v === 'same' && ['back', 'watch', 'lean'].includes(g.v)) || (XF.v === 'against' && ['opp', 'against'].includes(g.v))));
  gs.sort((a, b) => order[a.v] - order[b.v] || b.takers.length - a.takers.length || Math.abs(b.e.score) - Math.abs(a.e.score));
  const nb = gs.filter(g => g.v === 'back').length, na = gs.filter(g => ['opp', 'against'].includes(g.v)).length;
  xpanel.querySelector('.ac-xcount').textContent = all ? `${gs.length} expert prop picks shown · agent backs ${nb} · leans the other way on ${na}. Game picks (spreads, totals) and props not on the props.cash board are left out.` : '';
  if (!(DATA && DATA.experts)) { list.innerHTML = '<p class="ac-msg">No expert picks in this build yet. They appear after the next Run all or button B build.</p>'; return; }
  list.innerHTML = gs.length ? gs.map(g => {
    const t = g.takers, first = t[0];
    const who = t.slice(0, 3).map(x => `<b>${esc(x.analyst)}</b>${x.units ? ' · ' + esc(x.units) : ''}${x.record ? ' · ' + esc(x.record) : ''}${x.posted ? ' · ' + esc(x.posted) : ''}`).join('<br>') + (t.length > 3 ? `<br>+${t.length - 3} more` : '');
    const head = `<div class="ac-sub">${t.length > 1 ? `<span class="ac-v">${t.length} experts</span> ` : ''}${who}${first.pick ? `<br><span class="ac-g">“${esc(first.pick)}”</span>` : ''}</div>`;
    const on = isAdded(g.pk);
    const ctl = `<button class="ac-add ac-x ${on ? 'on' : ''}" data-acx="${esc(keyOf(g.pk))}">${on ? '✓ In My picks' : '+ My picks'}</button>`;
    return card(Object.assign({}, g.pk, {odds: g.pk.odds ?? null}), {controls: ctl, head});
  }).join('') : '<p class="ac-msg">No expert prop picks match these filters.</p>';
}

/* ---------- agent.html ---------- */
function page(data){
  host = 'page'; addCss(); setData(data);
  const wrap = document.querySelector('.wrap'), bar = document.querySelector('.bar'), list = document.getElementById('list'), note = document.querySelector('section.note');
  if (!wrap || !bar || !list) return;
  const box = document.createElement('div'); box.id = 'acPanel';
  const xbox = document.createElement('div'); xbox.id = 'acExperts';
  const apply = () => { const c = MODE !== 'agent'; [bar, list, note].forEach(x => x && (x.style.display = c ? 'none' : ''));
    box.style.display = MODE === 'custom' ? '' : 'none'; xbox.style.display = MODE === 'experts' ? '' : 'none';
    if (MODE === 'custom') renderPanel(); if (MODE === 'experts') renderExperts(); };
  const t = tabs(m => { setMode(m); apply(); }, MODE);
  wrap.insertBefore(t, note || bar); wrap.insertBefore(box, bar); wrap.insertBefore(xbox, bar);
  mountPanel(box); mountExperts(xbox); apply();
  // + Agent on the agent's own plays (the list re-renders on every filter change)
  new MutationObserver(addButtons).observe(list, {childList: true}); addButtons();
}

/* ---------- picks page (Board UI hub) ---------- */
function hub(){
  host = 'hub'; addCss();
  const ready = () => { const H = window.__HUB; return H && H.agent; };
  let tries = 0;
  const wait = setInterval(() => {
    if (ready() || ++tries > 120) { clearInterval(wait); if (ready()) { setData(window.__HUB.agent); start(); } }
  }, 500);
  function start(){
    const av = () => document.getElementById('agentView');
    let box = null;
    const decorateView = () => {
      const root = av(); if (!root) return;
      if (!root.querySelector(':scope > .ac-tabs')) {
        const t = tabs(m => { setMode(m); applyHub(); }, MODE);
        root.insertBefore(t, root.firstChild);
        box = document.createElement('div'); box.className = 'ac-hubpanel'; root.insertBefore(box, t.nextSibling);
        const xb = document.createElement('div'); xb.className = 'ac-hubexperts'; root.insertBefore(xb, box.nextSibling);
        mountPanel(box); mountExperts(xb);
      }
      applyHub();
    };
    const applyHub = () => {
      const root = av(); if (!root) return;
      const c = MODE === 'custom', x = MODE === 'experts', mine = ch => ['ac-tabs', 'ac-hubpanel', 'ac-hubexperts'].some(k => ch.classList.contains(k));
      [...root.children].forEach(ch => { if (!mine(ch)) ch.style.display = (c || x) ? 'none' : ''; });
      const p = root.querySelector(':scope > .ac-hubpanel'); if (p) { p.style.display = c ? '' : 'none'; if (c) { panel = p; renderPanel(); } }
      const q = root.querySelector(':scope > .ac-hubexperts'); if (q) { q.style.display = x ? '' : 'none'; if (x) { xpanel = q; renderExperts(); } }
    };
    let busy = false;
    const obs = new MutationObserver(() => { if (busy) return; busy = true; try { decorateView(); addButtons(); } finally { setTimeout(() => busy = false, 0); } });
    const hook = () => { const root = av(); if (root && !root.dataset.acObs) { root.dataset.acObs = '1'; obs.observe(root, {childList: true}); decorateView(); } };
    hook(); setTimeout(hook, 1500);
    new MutationObserver(() => { hook(); addButtons(); }).observe(document.body, {childList: true, subtree: true});
    addButtons();
  }
}
// "+ Agent" buttons, on every tab: next to each favorite star (game cards, Props Lab, Top Bets, the agent's
// own plays, My bets, UFC...) and on expert pick rows without a star. A button only appears when the row is an
// NFL/NBA player prop on the props.cash board; tapping it again takes the pick back out of My picks.
const STARS = '.pstar, .pl-star, .tb-star, .ui-ag-star, .ufc-star, .star';
const ROWS = '.pickrow, .pl-row2, .pl-top, .tb-card, .pl-card, article, tr, li';
const keyOf = pk => [pk.sport, pk.player, pk.market, pk.side, pk.line].join('|');
const isAdded = pk => picks.some(p => keyOf(p) === keyOf(pk));
function rowText(row){
  const odds = (row.querySelector('.pl-odds, .pl-odds-s, .ui-ag-odds') || {}).textContent || '';
  const nm = row.querySelector('.pl-name');
  if (nm) {   // Props Lab: name, then "Over 24.5 Points" / "O 24.5 Points"
    const bet = row.querySelector('.pl-top-bet b') || nm.nextElementSibling;
    return (nm.childNodes[0] ? nm.childNodes[0].textContent : nm.textContent) + ' ' + (bet ? bet.textContent : '') + ' ' + odds;
  }
  const main = row.querySelector('.ptext, .tb-bet, .ui-ag-pick, .pick');
  return (main ? main.textContent : row.textContent) + ' ' + odds;
}
function makeButton(pk, row){
  const b = document.createElement('button'); b.className = 'ac-add'; b.type = 'button';
  const paint = () => { const on = isAdded(pk); b.classList.toggle('on', on); b.textContent = on ? '✓ Agent' : '+ Agent';
    b.title = (on ? 'Remove ' : 'Add ') + `${pk.player} ${pk.side} ${pk.line ?? ''} ${pk.market}` + (on ? ' from' : ' to') + ' My picks on the Agent tab'; };
  b.onclick = ev => { ev.stopPropagation(); ev.preventDefault();
    if (isAdded(pk)) { picks = picks.filter(p => keyOf(p) !== keyOf(pk)); save(picks); renderPanel(); updateCount(); paint(); toast('Removed from My picks'); return; }
    const who = row.querySelector('.pwho, .tb-why, .pl-sub');
    addPick(Object.assign({}, pk, {src: who ? who.textContent.trim().slice(0, 80) : 'site'})); paint();
    const e = entryFor(pk); toast(`Added to My picks${e ? ' · ' + verdict(e, pk.side)[1] : ''}`); };
  b.addEventListener('mousedown', ev => ev.stopPropagation()); b.addEventListener('touchstart', ev => ev.stopPropagation(), {passive: true});
  paint(); return b;
}
function pickFrom(row){
  const text = rowText(row);
  if (!/\b(over|under|anytime|to score|td|yes)\b|\b[ou]\s?\d/i.test(text)) return null;
  const pk = parsePick(text);
  if (!pk.player || !pk.market) return null;
  pk.side = pk.side || 'Over';
  return entryFor(pk) ? pk : null;
}
let btnTimer = null;
function addButtons(){
  if (!BOARD.length || btnTimer) return;
  btnTimer = setTimeout(() => { btnTimer = null;
    document.querySelectorAll(STARS).forEach(star => {
      if (star.dataset.ac || star.closest('.ac-wrap')) return;
      star.dataset.ac = '1';
      const row = star.closest(ROWS); if (!row || row.dataset.acDone) return;
      const pk = pickFrom(row); if (!pk) return;
      row.dataset.acDone = '1';
      star.insertAdjacentElement('afterend', makeButton(pk, row));
    });
    document.querySelectorAll('.pickrow:not([data-ac-done]):not([data-ac]), #list article.t:not([data-ac])').forEach(row => {
      row.dataset.ac = '1';
      if (row.closest('.ac-wrap')) return;
      const pk = pickFrom(row); if (!pk) return;
      row.dataset.acDone = '1';
      const tx = row.querySelector('.ptext'); if (tx) tx.parentElement.style.minWidth = '0';
      const top = row.querySelector(':scope > .top');
      (top || row).appendChild(makeButton(pk, row));
    });
  }, 150);
}

window.AgentCustom = {page, hub, parsePick, verdict, _setData: setData, _entryFor: entryFor};
})();
