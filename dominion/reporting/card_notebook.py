"""A private, offline card index. Never include local evidence in the published catalog."""

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path

from dominion.analysis.card_knowledge import CARD_KNOWLEDGE, KNOWLEDGE_VERSION
from dominion.reporting.card_metadata import _card_expansion
from dominion.reporting.optimal_coverage import kingdom_cards, STUDIES
from dominion.reporting.strategy_pages import CURATED_STRATEGY_GUIDES


@lru_cache
def catalog():
    cards = {
        c: dict(expansion=_card_expansion(c), guides=[])
        for c in sorted(kingdom_cards())
    }
    guides = {}
    for guide in CURATED_STRATEGY_GUIDES:
        guides[guide.filename] = guide.display_name
        names = set(guide.kingdom_cards)
        for study in STUDIES:
            if study.guide.split("#")[0] == guide.filename:
                names.update(study.purchases)
        for idea in CARD_KNOWLEDGE:
            if idea.guide == guide.filename:
                names.add(idea.card)
        for card in names.intersection(cards):
            cards[card]["guides"].append(guide.filename)
    return cards, guides


def sync_guides(root):
    """Keep local links usable even after removal of the search worktree."""
    folder = root / "guides"
    folder.mkdir(exist_ok=True)
    source = Path(__file__).parent / "curated_strategy_guides"
    for name in catalog()[1]:
        page = source / name
        dest = folder / name
        if page.exists() and (
            not dest.exists() or page.stat().st_mtime_ns > dest.stat().st_mtime_ns
        ):
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(page.read_bytes())
            temp.replace(dest)


def render(records, scores):
    cards, guides = catalog()
    ideas = defaultdict(list)
    for idea in CARD_KNOWLEDGE:
        ideas[idea.card].append(
            dict(
                proposal=idea.proposal,
                prior=idea.confidence,
                evidence=idea.evidence,
                guide=idea.guide,
                results={
                    kind: scores[idea.proposal, kind]
                    for kind in ("Random", "Debt")
                    if (idea.proposal, kind) in scores
                },
            )
        )
    data = dict(
        cards=cards, guides=guides, ideas=ideas, version=KNOWLEDGE_VERSION, runs=records
    )
    return _PAGE.replace(
        "/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    )


_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dominion card notebook</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f7f5ef;color:#173430;font:16px/1.5 system-ui}
main{max-width:1100px;margin:auto;padding:2rem}h1,h2{font: bold 2.2rem/1.15 Georgia,serif;margin:0 0 .6rem}
h3{margin:1.3rem 0 .5rem}a{color:#096451}small,.muted{color:#506661}
header{border-bottom:1px solid #bccbc5;margin-bottom:1rem;padding-bottom:1rem}
.layout{display:grid;grid-template-columns:16rem 1fr;gap:2rem}nav{max-height:66vh;overflow:auto}
aside{align-self:start;position:sticky;top:1rem}input,select{width:100%;padding:.6rem;font:inherit;margin-bottom:.6rem}
nav a{display:block;padding:.36rem .6rem;text-decoration:none}nav a:hover,nav a[aria-current]{background:#185647;color:white;border-radius:.3rem}
section{min-width:0}article{padding:1rem;background:white;border-left:4px solid #bf8533;margin:.8rem 0}
summary{cursor:pointer;font-weight:600}details{margin:.7rem 0}li{margin:.35rem 0}p{margin:.5rem 0}
@media(max-width:680px){main{padding:1rem}.layout{display:block}aside{position:static}nav{max-height:9rem;margin-bottom:1.3rem}}
</style></head><body><main>
<header><h1>Dominion card notebook</h1><div id="counts"></div>
<details><summary>How confidence changes</summary>
<p>Guide confidence records the original judgment. Live confidence measures how the complete plan scores against Big Money in the first round of random searches. It cannot isolate the effect of buying one card. Neither confidence label changes selection.</p>
<p>Each distinct kingdom counts once. We average variants within a run, then runs on the same board. Ties count half. We skip capped screens, earlier library versions, manual boards, targeted matches and later rounds. Debt and ordinary samples stay separate.</p>
<p>Fewer than ten kingdoms is preliminary. After that, a 95% Hoeffding interval entirely above 50% supports the idea. One entirely below weakens it. Otherwise the evidence is inconclusive. These ranges assume independent boards and do not adjust for multiple comparisons or repeated checks.</p>
</details></header>
<div class="layout"><aside><input type="search" id="find" aria-label="Find a card" placeholder="Card or expansion">
<select id="filter" aria-label="Filter cards"><option value="all">All cards</option><option value="ideas">With hypotheses</option><option value="tested">With live evidence</option><option value="guides">With guides</option><option value="missing">Without hypotheses</option></select>
<nav id="list" aria-label="Kingdom cards"></nav></aside><section id="detail" aria-live="polite"></section></div></main>
<script>
const {cards,guides,ideas,version,runs}=/*DATA*/;
const el=id=>document.getElementById(id), pct=x=>(100*x).toFixed(1)+'%';
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const link=(url,label)=>'<a href="'+esc(url)+'">'+esc(label)+'</a>';
const guide=f=>link('guides/'+encodeURIComponent(f),guides[f]);
const names=Object.keys(cards);
const chosen=()=>names.find(n=>encodeURIComponent(n)===location.hash.slice(1).replaceAll('%27',"'"))||'City Quarter';
el('counts').textContent=names.length+' Kingdom cards · '+Object.values(ideas).flat().length+' hypotheses · '+runs.length+' saved searches · Library version '+version;
function menu(){
 const q=el('find').value.toLowerCase(),f=el('filter').value;
 const current=chosen();
 const visible=names.filter(n=>(n+' '+cards[n].expansion).toLowerCase().includes(q)&&
 (f==='all'||f==='ideas'&&ideas[n]||f==='guides'&&cards[n].guides.length||f==='missing'&&!ideas[n]||
 f==='tested'&&ideas[n]?.some(i=>Object.keys(i.results).length)));
 el('list').innerHTML=visible.map(n=>'<a '+(n===current?'aria-current="page"':'')+' href="#'+encodeURIComponent(n)+'">'+esc(n)+'</a>').join('')||'No matching cards';
}
function show(){
 menu();
 const name=chosen(),card=cards[name], available=runs.filter(r=>r.cards.includes(name));
 let out='<small>'+esc(card.expansion)+'</small><h2>'+esc(name)+'</h2>';
 for(const i of ideas[name]||[]){
  out+='<article><strong>'+esc(i.proposal)+'</strong><p>Guide confidence · '+esc(i.prior)+'</p><p>'+esc(i.evidence)+'</p>';
  if(i.guide)out+=guide(i.guide);
  if(!Object.keys(i.results).length)out+='<p>Live confidence · Awaiting eligible screens</p>';
  for(const [kind,s] of Object.entries(i.results)){
   out+='<p><b>'+kind+' · '+s.status+'</b> · '+s.boards+(s.boards===1?' kingdom':' kingdoms')+' · '+pct(s.score)+' score · '+pct(s.low)+'–'+pct(s.high)+'</p>';
  }
  const trials=runs.flatMap(r=>r.tests.filter(t=>t.idea===i.proposal).map(t=>[r,t]));
  if(trials.length)out+='<details><summary>Recorded comparisons · '+trials.length+'</summary>'+trials.map(([r,t])=>'<p>'+link(r.path,r.kind+' '+r.seed)+' · v'+r.version+' · '+esc(t.stage)+' · '+pct(t.score)+' over '+t.games+' games'+(t.capped?' · capped':'')+'<br>'+esc(t.plan)+'</p>').join('')+'</details>';
  out+='</article>';
 }
 if(!ideas[name])out+='<p>No reusable hypothesis recorded yet.</p>';
 if(card.guides.length)out+='<h3>Related guides</h3><ul>'+card.guides.map(f=>'<li>'+guide(f)+'</li>').join('')+'</ul>';
 for(const kind of ['Random','Debt','Manual']){
  const group=available.filter(r=>r.kind===kind);
  if(!group.length)continue;
  out+='<details><summary>'+kind+' searches · targeted in '+group.filter(r=>r.targets.includes(name)).length+' of '+group.length+' plans</summary><p>Purchase priorities can go unbought. These counts include earlier versions.</p>'+group.map(r=>'<p>'+link(r.path,'Seed '+r.seed)+' · '+(r.targets.includes(name)?'Selected':'Skipped')+' · '+(r.version?'v'+r.version:'No library')+'</p>').join('')+'</details>';
 }
 const focused=available.filter(r=>r.target===name);
 if(focused.length){
  const mean=key=>pct(focused.reduce((sum,r)=>sum+r[key].win_share,0)/focused.length);
  out+='<h3>Targeted purchase studies</h3><p>'+focused.length+' runs · '+mean('validation')+' against alternatives · '+mean('omission')+' against omission</p><details><summary>Board results</summary>'+focused.map(r=>'<p>'+link(r.path,'Seed '+r.seed)+' · '+pct(r.validation.win_share)+' / '+pct(r.omission.win_share)+' · bought in '+r.bought+' of '+r.validation.games+' direct games</p>').join('')+'</details>';
 }
 el('detail').innerHTML=out;
}
el('find').oninput=menu;el('filter').onchange=menu;addEventListener('hashchange',show);show();
</script></body></html>"""
