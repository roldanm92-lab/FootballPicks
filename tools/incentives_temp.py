"""TEMPORARY player-incentives section on NFL game cards (added 2026-12-27).
Usage: python apply_incentives.py index.html            add / refresh
       python apply_incentives.py index.html --remove   take it off
Edit INC below for a new week. Everything sits between two marker comments."""
import sys, json, re
A='  /* incentives-temp start */\n'; Z='  /* incentives-temp end */\n'
ANCHOR='  // Picks section\n  const sec = document.createElement'
def r(p,t,need,pay,note='',off=0): return dict(p=p,t=t,need=need,pay=pay,note=note,off=off)
INC={'from':'2026-12-27','to':'2026-12-29','games':{
 'CAR|PIT':[r('Tommy Tremble','CAR','8 catches','$250K','50 on the season'),
            r('Tommy Tremble','CAR','73 receiving yards','$250K','500 on the season'),
            r('Jalen Coker','CAR','130 receiving yards','$1M','850 on the season. Added to 2027 salary, not a bonus now')],
 'LAC|MIA':[r('Charlie Kolar','LAC','2 catches','$100K','25 on the season')],
 'BAL|CLE':[r('Justice Hill','BAL','31 rushing yards','$250K','500 on the season'),
            r('Jacoby Brissett','BAL','430 passing yards','$1.4M','3,500 on the season, 3 games left')],
 'NE|NYJ':[r('Hunter Henry','NE','1 catch','$400K','50 on the season'),
           r('Hunter Henry','NE','6 catches','+$400K','55 on the season, $800K total'),
           r('Mack Hollins','NE','9 catches','$300K','47 on the season, 3 games left')],
 'ARI|NO':[r('Tyler Allgeier','ARI','72 rushing yards','$250K','750 on the season')],
 'LV|TEN':[r('Jacob Martin','TEN','Half a sack','$250K','10 on the season')],
 'KC|SF':[r('Kenneth Walker III','KC','13 scrimmage yards','$200K','1,350 on the season'),
          r('Kenneth Walker III','KC','163 scrimmage yards','+$200K','1,500 on the season, $400K total'),
          r('Noah Gray','KC','2 catches','$150K','30 on the season'),
          r('Keenan Allen','SF','8 catches','$250K','70 on the season'),
          r('Deebo Samuel','SF','Scrimmage yards and 2 TDs','$500K each','OUT this week (shoulder)',1)],
 'DAL|JAC':[r('Chris Rodriguez Jr.','JAC','1 rushing TD','$125K','8 on the season. Added to future salary'),
            r('Bhayshul Tuten','JAC','209 rushing yards','No bonus','Milestone only: 1,000 on the season, 3 games left'),
            r('Ryan Flournoy','DAL','8 receiving yards','$500K',"Can't pay: also needed a playoff berth, and Dallas is eliminated",1)],
 'DET|NYG':[r('Isaiah Likely','NYG','1 receiving TD','$250K','10 on the season'),
            r('Isaiah Likely','NYG','7 catches','$250K','80 on the season'),
            r('Isaiah Likely','NYG','67 receiving yards','$250K','850 on the season')],
}}
JS=A+'''  if(sport==='nfl' && g.team1Abbrev && g.team2Abbrev){
    const INC = %s;
    const iAb = a => { a=String(a||'').toUpperCase(); return ({JAX:'JAC',LAR:'LA',WSH:'WAS'})[a] || a; };
    const day = g.date ? g.date.toLocaleDateString('en-CA',{timeZone:'America/New_York'}) : '';
    const rows = (day>=INC.from && day<=INC.to) ? INC.games[[g.team1Abbrev,g.team2Abbrev].map(iAb).sort().join('|')] : null;
    if(rows){
      const el = document.createElement('div');
      el.className = 'prorow pcplays incentives';
      el.style.display = 'block';
      el.innerHTML = `<div class="col"><div class="lbl">Incentives<div class="propnote">Still needed</div></div><div class="val">` +
        rows.map(x=>`<div class="pcrow"${x.off?' style="opacity:.6"':''}><span>${esc(x.p)} <span class="propnote">${esc(x.t)}</span> \u2014 ${esc(x.need)}<div class="propnote">${esc(x.note)}</div></span>` +
          `<span class="hr${x.off||x.pay==='No bonus'?'':' hi'}">${esc(x.pay)}</span></div>`).join('') + `</div></div>`;
      body.appendChild(el);
    }
  }
'''%json.dumps(INC,separators=(',',':')).replace('</','<\\/')+Z
f=sys.argv[1]; s=open(f,encoding='utf-8',newline='').read()
crlf='\r\n' in s[:5000]
fix=(lambda t:t.replace('\n','\r\n')) if crlf else (lambda t:t)
s=re.sub(re.escape(fix(A))+'.*?'+re.escape(fix(Z)),lambda m:'',s,flags=re.S)
if '--remove' not in sys.argv:
    assert s.count(fix(ANCHOR))==1, 'anchor not found once'
    s=s.replace(fix(ANCHOR),fix(JS)+fix(ANCHOR))
open(f,'w',encoding='utf-8',newline='').write(s); print('ok')
