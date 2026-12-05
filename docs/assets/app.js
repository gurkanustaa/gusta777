(function(){
const q=(s)=>document.querySelector(s);
const pct=(n)=>n==null?'-':`${Math.round(Number(n)*100)}%`;
const esc=(v)=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const countryCodes={"england":"gb-eng","ingiltere":"gb-eng","scotland":"gb-sct","iskocya":"gb-sct","wales":"gb-wls","galler":"gb-wls","turkey":"tr","turkiye":"tr","spain":"es","ispanya":"es","italy":"it","italya":"it","germany":"de","almanya":"de","france":"fr","fransa":"fr","netherlands":"nl","hollanda":"nl","portugal":"pt","portekiz":"pt","belgium":"be","belcika":"be","brazil":"br","brezilya":"br","argentina":"ar","arjantin":"ar","austria":"at","avusturya":"at","switzerland":"ch","isvicre":"ch","greece":"gr","yunanistan":"gr","denmark":"dk","danimarka":"dk","norway":"no","norvec":"no","sweden":"se","isvec":"se","finland":"fi","finlandiya":"fi","poland":"pl","polonya":"pl","czech republic":"cz","czechia":"cz","cekya":"cz","croatia":"hr","hirvatistan":"hr","serbia":"rs","sirbistan":"rs","romania":"ro","romanya":"ro","bulgaria":"bg","bulgaristan":"bg","hungary":"hu","macaristan":"hu","slovakia":"sk","slovakya":"sk","slovenia":"si","slovenya":"si","ukraine":"ua","ukrayna":"ua","russia":"ru","rusya":"ru","ireland":"ie","irlanda":"ie","northern ireland":"gb","kuzey irlanda":"gb","usa":"us","abd":"us","mexico":"mx","meksika":"mx","japan":"jp","japonya":"jp","south korea":"kr","guney kore":"kr","china":"cn","cin":"cn","australia":"au","avustralya":"au","saudi arabia":"sa","suudi arabistan":"sa","qatar":"qa","katar":"qa","egypt":"eg","misir":"eg","morocco":"ma","fas":"ma","algeria":"dz","cezayir":"dz","tunisia":"tn","tunus":"tn","colombia":"co","kolombiya":"co","chile":"cl","sili":"cl","uruguay":"uy","peru":"pe","ecuador":"ec","ekvador":"ec","bolivia":"bo","bolivya":"bo","paraguay":"py","venezuela":"ve","iceland":"is","izlanda":"is","israel":"il","israil":"il","cyprus":"cy","kibris":"cy","georgia":"ge","gurcistan":"ge","azerbaijan":"az","azerbaycan":"az","kazakhstan":"kz","kazakistan":"kz","uzbekistan":"uz","ozbekistan":"uz","india":"in","hindistan":"in","indonesia":"id","endonezya":"id","thailand":"th","tayland":"th","vietnam":"vn","malaysia":"my","malezya":"my","singapore":"sg","singapur":"sg","iran":"ir","iraq":"iq","irak":"iq","jordan":"jo","urdun":"jo","lebanon":"lb","lubnan":"lb","oman":"om","umman":"om","bahrain":"bh","bahreyn":"bh","kuwait":"kw","kuveyt":"kw","south africa":"za","guney afrika":"za","nigeria":"ng","nijerya":"ng","kenya":"ke","tanzania":"tz","tanzanya":"tz","rwanda":"rw","ruanda":"rw","ethiopia":"et","etiyopya":"et","myanmar":"mm","honduras":"hn","guatemala":"gt","montenegro":"me","karadag":"me","albania":"al","arnavutluk":"al","malta":"mt","belarus":"by","botswana":"bw","new zealand":"nz","yeni zelanda":"nz","canada":"ca","kanada":"ca","europe":"eu","uefa":"eu","avrupa":"eu","caf":"world","afc":"world","conmebol":"world","concacaf":"world","world":"world","uluslararasi":"world"};
const localFlags=new Set(["gb-eng","gb-sct","tr","es","pt","eu","it","fr","be","de","nl"]);
const flagBase=new URL('flags/',document.currentScript.src);
function flagCode(name){
 const n=String(name||"").toLowerCase().replace(/ı/g,"i").normalize("NFD").replace(/[\u0300-\u036f]/g,"").trim();
 for(const k of Object.keys(countryCodes).sort((a,b)=>b.length-a.length)){if(n===k||n.startsWith(k+" ")||n.startsWith(k+"·"))return countryCodes[k]}
 return "world";
}
function flagImage(name){
 const code=flagCode(name);
 const fallback=new URL('world.svg',flagBase).href;
 const src=code==="world"||localFlags.has(code)?new URL(code+'.svg',flagBase).href:'https://flagcdn.com/'+code+'.svg';
 return '<img class="league-flag-img" src="'+esc(src)+'" alt="" width="24" height="18" loading="lazy" decoding="async" onerror="this.onerror=null;this.src=\''+esc(fallback)+'\'">';
}

function formBadges(h){
 const items=String(h?.form||"").trim().split(/\s+/).filter(x=>["G","B","M"].includes(x)).slice(0,10);
 if(!items.length)return '<div class="form-empty">Form verisi yok</div>';
 const labels={G:"Galibiyet",B:"Beraberlik",M:"Mağlubiyet"};
 return '<div class="form-row" aria-label="Son maçlar, en yeni solda">'+items.map((x,i)=>'<span class="form-badge form-'+x+'" title="'+(i+1)+'. maç: '+labels[x]+'" aria-label="'+labels[x]+'">'+x+'</span>').join("")+'</div>';
}
function leagueLabel(name){return flagImage(name)+'<span>'+esc(name||"Futbol")+'</span>'}

const cls=(p)=>p==null?'':p>=.65?'hot':p>=.5?'mid':'';
const fmtOdd=(n)=>n==null?'-':Number(n).toFixed(2);
const turkeyDate=(value,fallback='')=>{if(!value)return fallback||'';const d=new Date(value);if(Number.isNaN(d.getTime()))return fallback||String(value);const parts=new Intl.DateTimeFormat('tr-TR',{timeZone:'Europe/Istanbul',day:'2-digit',month:'short',year:'numeric',weekday:'short',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(d);const get=(t)=>parts.find(p=>p.type===t)?.value||'';return `${get('day')} ${get('month')} ${get('year')} ${get('weekday')} • ${get('hour')}:${get('minute')} (TSİ)`;};

const dataUrl=new URL('../data/site.json',document.currentScript.src).href;
const tz='Europe/Istanbul';
const dayFmt=new Intl.DateTimeFormat('en-CA',{timeZone:tz,year:'numeric',month:'2-digit',day:'2-digit'});
function dayKey(value){const d=new Date(value);if(!value||!Number.isFinite(d.getTime()))return 'unknown';const p=Object.fromEntries(dayFmt.formatToParts(d).map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day;}
function dayLabel(k){if(k==='unknown')return 'Tarihi bilinmeyen maçlar';const label=new Intl.DateTimeFormat('tr-TR',{timeZone:tz,day:'numeric',month:'long',year:'numeric',weekday:'long'}).format(new Date(k+'T12:00:00Z'));const today=dayKey(new Date());const tomorrow=dayKey(new Date(Date.now()+86400000));return (k===today?'Bugün · ':k===tomorrow?'Yarın · ':'')+label;}
const leagueOf=m=>m.league||'Diğer';
const DOUBLE_THRESHOLD=.70;
function doubleBttsMatch(m){return m.model_status==='ready'&&['first_half_btts','second_half_btts'].every(k=>typeof m[k]==='number'&&Number.isFinite(m[k])&&m[k]>=DOUBLE_THRESHOLD&&m[k]<=1)}

function groupBy(ms,key){const result=new Map();for(const m of ms){const k=key(m);if(!result.has(k))result.set(k,[]);result.get(k).push(m);}return result;}
function groups(ms){const sorted=[...ms].sort((a,b)=>(Date.parse(a.kickoff)||Infinity)-(Date.parse(b.kickoff)||Infinity));return [...groupBy(sorted,m=>dayKey(m.kickoff))].sort(([a],[b])=>document.body.dataset.page==='archive'?b.localeCompare(a):a.localeCompare(b)).map(([day,rows])=>({day,rows}));}
function filters(d){const ms=d.matches||[];const target=q('#matches')||q('#match-stats')?.closest('.table-wrap');if(!target)return;const dates=[...new Set(ms.map(m=>dayKey(m.kickoff)))].sort();const panel=document.createElement('div');panel.className='fixture-filters';panel.innerHTML='<label>Tarih<select id="date-filter"><option value="">Tüm günler</option>'+dates.map(k=>'<option value="'+esc(k)+'">'+esc(dayLabel(k))+' ('+ms.filter(m=>dayKey(m.kickoff)===k).length+')</option>').join('')+'</select></label><label><span class="league-filter-label"><span id="league-filter-flag"></span>Lig</span><select id="league-filter"></select></label><button type="button" id="reset-filters">Tümünü göster</button><span id="filter-count" aria-live="polite"></span>';target.before(panel);const day=q('#date-filter'),league=q('#league-filter');function leagues(){const prev=league.value;const subset=ms.filter(m=>!day.value||dayKey(m.kickoff)===day.value);const names=[...new Set(subset.map(leagueOf))].sort((a,b)=>a.localeCompare(b,'tr'));league.innerHTML='<option value="">Tüm ligler</option>'+names.map(k=>'<option value="'+esc(k)+'">'+esc(k)+' ('+subset.filter(m=>leagueOf(m)===k).length+')</option>').join('');if(names.includes(prev))league.value=prev;}function refresh(){const flag=q('#league-filter-flag');if(flag)flag.innerHTML=league.value?flagImage(league.value):'';const rows=ms.filter(m=>(!day.value||dayKey(m.kickoff)===day.value)&&(!league.value||leagueOf(m)===league.value));q('#filter-count').textContent=rows.length+' / '+ms.length+' maç';if(q('#matches'))renderMatches(rows);if(q('#bulletin-stats'))renderStats(d,rows);}day.addEventListener('change',()=>{leagues();refresh()});league.addEventListener('change',refresh);q('#reset-filters').addEventListener('click',()=>{day.value='';league.value='';leagues();refresh()});leagues();refresh();}


async function load(){
 try{
  const r=await fetch(dataUrl,{cache:'no-store'});
  if(!r.ok)throw new Error('data');
  const d=await r.json();
  renderMeta(d);
  const archivePage=document.body.dataset.page==='archive';
  const doublePage=document.body.dataset.page==='double-btts';
  const all=(d.matches||[]).filter(m=>!d.scope_enabled||m.scope_active===true);
  let lastKey='';
  function sync(){
    const now=Date.now();
    const past=new Map((d.archive||[]).filter(m=>!d.scope_enabled||m.scope_active===true).map(m=>[String(m.match_id),m]));
    for(const m of all)if(Date.parse(m.kickoff)<=now&&!past.has(String(m.match_id)))past.set(String(m.match_id),m);
    const upcoming=all.filter(m=>Date.parse(m.kickoff)>now&&!past.has(String(m.match_id)));
    const rows=archivePage?[...past.values()]:doublePage?upcoming.filter(doubleBttsMatch):upcoming;
    if(doublePage){
      const count=q('#double-btts-count');
      if(count)count.textContent=rows.length+' uygun maç / '+upcoming.length+' yaklaşan maç';
    }
    const key=rows.map(m=>m.match_id).join(',');
    if(key===lastKey&&q('.fixture-filters'))return;
    lastKey=key;
    const oldDay=q('#date-filter')?.value||'',oldLeague=q('#league-filter')?.value||'';
    q('.fixture-filters')?.remove();
    filters({...d,matches:rows});
    const day=q('#date-filter'),league=q('#league-filter');
    if(day&&[...day.options].some(o=>o.value===oldDay)){day.value=oldDay;day.dispatchEvent(new Event('change'));}
    if(league&&[...league.options].some(o=>o.value===oldLeague)){league.value=oldLeague;league.dispatchEvent(new Event('change'));}
  }
  sync();
  setInterval(sync,1000);
 }catch(e){
  const m=q('#matches');if(m)m.innerHTML='<div class="card empty">Veri dosyası yüklenemedi.</div>';
  const c=q('#double-btts-count');if(c)c.textContent='Veri yüklenemedi.';
  const t=q('#match-stats');if(t)t.innerHTML='<tr><td colspan="12" class="empty">İstatistik verisi yüklenemedi.</td></tr>';
 }
}

function renderMeta(d){
 const u=q('#updated-at');
 if(u)u.textContent=d.generated_at?`Son güncelleme: ${turkeyDate(d.generated_at)}`:'Güncelleme zamanı bilinmiyor';

}

function renderMatches(ms){
 const root=q('#matches');root.classList.remove('grid');root.classList.add('fixture-groups');
 if(!ms.length){root.innerHTML='<div class="card empty">'+(document.body.dataset.page==='double-btts'?'Seçilen filtrelerde her iki yarı KG Var olasılığı %70 ve üzeri olan maç bulunmuyor.':'Seçilen kategoride maç bulunamadı.')+'</div>';return}
 root.innerHTML=groups(ms).map(g=>`<section class="fixture-day"><h3 class="day-heading">${esc(dayLabel(g.day))}<span>${g.rows.length} maç</span></h3><div class="grid">${g.rows.map(renderCard).join('')}</div></section>`).join('');
}
function renderHistory(h){if(!h||!h.matches)return '<p class="muted">Doğrulanmış geçmiş maç yok.</p>';return `<div class="history-team"><strong>${esc(h.team)} · ${h.matches}/10 maç</strong><p class="muted">G ${h.wins} · B ${h.draws} · M ${h.losses} | Form: ${esc(h.form)}</p><p class="muted">Ağırlıklı gol: ${h.gf_avg==null?'-':Number(h.gf_avg).toFixed(2)} / ${h.ga_avg==null?'-':Number(h.ga_avg).toFixed(2)} · 2,5 Üst ${pct(h.over_rate)} · MS KG ${pct(h.btts_rate)} · İY KG ${pct(h.fh_rate)} · 2Y KG ${pct(h.sh_rate)}</p><div class="table-wrap"><table class="history-table"><thead><tr><th>Tarih</th><th>Rakip</th><th>Saha</th><th>İY</th><th>MS</th></tr></thead><tbody>${(h.recent||[]).map(r=>`<tr><td>${esc(r.date)}</td><td>${esc(r.opponent)}</td><td>${esc(r.venue)}</td><td>${r.hf==null?'-':esc(r.hf+'-'+r.ha)}</td><td>${esc(r.gf+'-'+r.ga)}</td></tr>`).join('')}</tbody></table></div></div>`;}
function renderGoalMinutes(m){
 const g=m.goal_minutes||{},h=g.home,a=g.away;
 if(!h&&!a)return '<details class="history-details goal-minute-details"><summary>Dakika bazlı gol istatistikleri</summary><p class="muted">Bu organizasyon için dakika verisi henüz mevcut değil.</p></details>';
 const bands=['0-15','16-30','31-45','46-60','61-75','76-90'];
 for(const k of ['91-105','106-120'])if([h,a].some(s=>['for','against'].some(side=>typeof s?.[side]?.[k]==='number'&&s[side][k]>0)))bands.push(k);
 const value=(s,side,k)=>Number.isInteger(s?.[side]?.[k])?s[side][k]:null;
 const max=Math.max(1,...bands.flatMap(k=>[value(h,'for',k),value(h,'against',k),value(a,'for',k),value(a,'against',k)].filter(v=>v!==null)));
 const cell=(s,side,k)=>{const n=value(s,side,k);return n===null?'<td class="goal-minute-missing">—</td>':'<td class="goal-minute-value"><div class="goal-minute-number '+(side==='for'?'goal-for':'goal-against')+'">'+n+'</div><div class="goal-minute-track" aria-hidden="true"><i class="'+(side==='for'?'goal-for-bar':'goal-against-bar')+'" style="width:'+100*n/max+'%"></i></div></td>'};
 const info=s=>s?esc(s.matches+' maç · sezon '+s.season)+' · '+(s.through_date?esc('Veri bitişi: '+s.through_date+' (UTC)'):esc('Kayıt: '+turkeyDate(s.as_of))):'Veri yok';
 return `<details class="history-details goal-minute-details" open><summary>Dakika bazlı gol istatistikleri</summary><p class="muted">Aynı organizasyon ve sezon · tüm sahalar · sezon toplamı (son 10 maç değil)${[h,a].some(s=>s?.reconstructed)?' · Arşiv: maç gününden önceki güne kadar yeniden hesaplanan istatistik':''}</p><div class="goal-minute-wrap"><table class="goal-minute-table"><thead><tr><th rowspan="2" scope="col">Dakika</th><th colspan="2" scope="colgroup">${esc(m.home_team)}</th><th colspan="2" scope="colgroup">${esc(m.away_team)}</th></tr><tr><th class="goal-for" scope="col">Attığı</th><th class="goal-against" scope="col">Yediği</th><th class="goal-for" scope="col">Attığı</th><th class="goal-against" scope="col">Yediği</th></tr></thead><tbody>${bands.map(k=>'<tr><th scope="row">'+k+'′</th>'+cell(h,'for',k)+cell(h,'against',k)+cell(a,'for',k)+cell(a,'against',k)+'</tr>').join('')}</tbody></table></div><div class="goal-minute-meta"><small>${esc(m.home_team)}: ${info(h)}</small><small>${esc(m.away_team)}: ${info(a)}</small></div><p class="muted">Kaynak: API-Football · —: veri eksik. Uzatma aralıkları kaynakta gol varsa gösterilir.</p></details>`;
}
function renderCard(m){
  const odds=m.iddaa_odds||{};const market=m.market||{};const ready=m.model_status==='ready';
  return `<article class="card">
   <div class="match-top"><div><div class="league-tag">${leagueLabel(m.league)}</div><div class="muted">${esc(m.fixture_source||"iddaa.com")}</div><div class="date">${esc(turkeyDate(m.kickoff,m.kickoff_label))}</div></div><div class="badge">${esc(ready?m.model_label:'Yetersiz geçmiş veri')}</div></div>
   ${document.body.dataset.page==='archive'?'<div class="source-note">Başlama saati geçti · Maç önü tahmini</div>':''}
   <div class="teams"><div class="team-block home"><div class="team">${esc(m.home_team)}</div>${formBadges(m.history_home)}</div><div class="vs">VS</div><div class="team-block away"><div class="team">${esc(m.away_team)}</div>${formBadges(m.history_away)}</div></div><div class="form-caption">Son maç formu · en yeni solda · G: Galibiyet · B: Beraberlik · M: Mağlubiyet</div>
   <div class="prob-row">
    <div class="prob"><span>1 <small>${fmtOdd(odds['1'])}</small></span><strong>${pct(m.model_status==='ready'?m.home_win:null)}</strong></div>
    <div class="prob"><span>X <small>${fmtOdd(odds['X'])}</small></span><strong>${pct(m.model_status==='ready'?m.draw:null)}</strong></div>
    <div class="prob"><span>2 <small>${fmtOdd(odds['2'])}</small></span><strong>${pct(m.model_status==='ready'?m.away_win:null)}</strong></div>
   </div>
   <div class="featured-prob ${cls(m.over_2_5)}"><div><div class="label">2,5 Üst Gol Olasılığı</div><div class="hint">İddaa Üst oranı: ${fmtOdd(odds.over_2_5)}</div></div><div class="value">${pct(m.model_status==='ready'?m.over_2_5:null)}</div></div>
   <div class="kg-grid">
    <div class="kg ${cls(m.btts)}"><div class="label">Maç Geneli KG Var</div><div class="value">${pct(ready?m.btts:null)}</div></div>
    <div class="kg ${cls(typeof m.btts==='number'?1-m.btts:null)}"><div class="label">Maç Geneli KG Yok</div><div class="value">${pct(ready&&typeof m.btts==='number'?1-m.btts:null)}</div></div>
   </div>
   <div class="confidence"><span>Beklenen toplam gol</span><strong>${ready&&typeof m.expected_total_goals==='number'?m.expected_total_goals.toFixed(2).replace('.',','):'—'}</strong></div>
   <div class="prob-row" style="grid-template-columns:repeat(4,minmax(0,1fr))">${['0-1','2-3','4-5','6+'].map(k=>`<div class="prob"><span>${k} gol</span><strong>${pct(ready?m.total_goals?.[k]:null)}</strong></div>`).join('')}</div>
   <div class="kg-grid">
    <div class="kg ${cls(m.first_half_btts)}"><div class="label">İlk Yarı KG Var</div><div class="value">${pct(m.model_status==='ready'?m.first_half_btts:null)}</div></div>
    <div class="kg ${cls(m.second_half_btts)}"><div class="label">2. Yarı KG Var</div><div class="value">${pct(m.model_status==='ready'?m.second_half_btts:null)}</div></div>
   </div>
   ${m.half_ml?'<div class="source-note"><strong>KG Var ML · '+esc(m.half_ml.version)+'</strong><br>'+Object.entries(m.half_ml.halves||{}).map(([k,v])=>esc(k==='first_half_btts'?'İY KG':'2Y KG')+': '+pct(v.probability)+' · Var eşiği '+pct(v.threshold)+' · '+(v.yes?'KG Var sinyali':'Var sinyali yok')).join('<br>')+'</div>':''}
   ${renderGoalMinutes(m)}
   <div class="confidence"><span>Skor tahmini</span><strong>${esc(ready?m.predicted_score||'-':'-')}</strong></div>
   <div class="source-note">İddaa piyasa olasılığı: 1 ${pct(market.home_win)} · X ${pct(market.draw)} · 2 ${pct(market.away_win)} · 2,5 Üst ${pct(market.over_2_5)} · İY KG ${pct(market.first_half_btts)} · 2Y KG ${pct(market.second_half_btts)}</div>
   <p class="muted">${esc(ready?'Geçmiş veri: '+m.history_source+' · örneklem '+(m.history_home?.matches||0)+'/'+(m.history_away?.matches||0)+' maç':m.model_reason||'Yeni model verisi henüz yüklenmedi.')}</p>
   <details class="history-details"><summary>${esc(m.model_label||"Son 10 maç ve takım istatistikleri")}</summary><p class="muted">${esc(m.sample_warning||"")}</p><strong>Ev sahibi · ${m.history_tier>1?"Tüm sahalar":"İç saha"}</strong>${renderHistory(m.history_home)}<strong>Deplasman · ${m.history_tier>1?"Tüm sahalar":"Dış saha"}</strong>${renderHistory(m.history_away)}</details>
  </article>`;
}

function renderStats(d,rows){
 const avg=k=>{const v=rows.filter(m=>m.model_status==='ready').map(m=>m[k]).filter(x=>typeof x==='number'&&Number.isFinite(x));return v.length?v.reduce((a,b)=>a+b,0)/v.length:null};
 const b={matches:rows.length,leagues:new Set(rows.map(leagueOf)).size,over_2_5_avg:avg('over_2_5'),second_half_btts_avg:avg('second_half_btts'),btts_avg:avg('btts'),total_avg:avg('expected_total_goals')};
 q('#bulletin-stats').innerHTML=[
  ['Bülten Maçı',b.matches],
  ['Model kapsamı',rows.filter(m=>m.model_status==='ready').length+' / '+rows.length],
  ['Ort. 2,5 Üst',pct(b.over_2_5_avg)],
  ['Ort. 2Y KG',pct(b.second_half_btts_avg)],['Ort. MS KG',pct(b.btts_avg)],['Ort. beklenen gol',b.total_avg==null?'—':b.total_avg.toFixed(2).replace('.',',')]
 ].map(([k,v])=>`<div class="stat"><div class="n">${esc(v??'-')}</div><div class="k">${esc(k)}</div></div>`).join('');

 q('#match-stats').innerHTML=rows.length?groups(rows).map(g=>`<tr class="day-row"><th colspan="12">${esc(dayLabel(g.day))} · ${g.rows.length} maç</th></tr>${g.rows.map(m=>`<tr>
  <td><strong class="league-inline">${leagueLabel(m.league)}</strong></td>
  <td>${esc(m.home_team)}<br><span class="muted">vs ${esc(m.away_team)}</span><br><span class="muted">${esc(m.model_status==='ready'?'Geçmiş: '+m.history_source:'Yetersiz geçmiş veri')}</span></td>
  <td>${esc(turkeyDate(m.kickoff))}</td>
  <td>${pct(m.model_status==='ready'?m.home_win:null)}</td>
  <td>${pct(m.model_status==='ready'?m.draw:null)}</td>
  <td>${pct(m.model_status==='ready'?m.away_win:null)}</td>
  <td><span class="pill">${pct(m.model_status==='ready'?m.over_2_5:null)}</span></td>
  <td>${pct(m.model_status==='ready'?m.btts:null)}</td>
  <td>${m.model_status==='ready'&&typeof m.expected_total_goals==='number'?m.expected_total_goals.toFixed(2).replace('.',','):'—'}</td>
  <td>${m.model_status==='ready'&&m.total_goals?['0-1','2-3','4-5','6+'].map(k=>k+': '+pct(m.total_goals[k])).join(' · '):'—'}</td>
  <td>${pct(m.model_status==='ready'?m.first_half_btts:null)}</td>
  <td>${pct(m.model_status==='ready'?m.second_half_btts:null)}</td>
 </tr>`).join('')}`).join(''):'<tr><td colspan="12" class="empty">Seçilen kategoride maç bulunamadı.</td></tr>';
}
load();
})();