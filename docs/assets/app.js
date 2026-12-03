(function(){
const q=(s)=>document.querySelector(s);
const pct=(n)=>n==null?'-':`${Math.round(Number(n)*100)}%`;
const esc=(v)=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const cls=(p)=>p==null?'':p>=.65?'hot':p>=.5?'mid':'';
const fmtOdd=(n)=>n==null?'-':Number(n).toFixed(2);
const turkeyDate=(value,fallback='')=>{if(!value)return fallback||'';const d=new Date(value);if(Number.isNaN(d.getTime()))return fallback||String(value);const parts=new Intl.DateTimeFormat('tr-TR',{timeZone:'Europe/Istanbul',day:'2-digit',month:'short',year:'numeric',weekday:'short',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(d);const get=(t)=>parts.find(p=>p.type===t)?.value||'';return `${get('day')} ${get('month')} ${get('year')} ${get('weekday')} • ${get('hour')}:${get('minute')} (TSİ)`;};
const statsPage=location.pathname.includes('/statistics/');
const dataUrl=statsPage?'../data/site.json':'data/site.json';

async function load(){
 try{
  const r=await fetch(dataUrl,{cache:'no-store'});
  if(!r.ok)throw new Error('data');
  const d=await r.json();
  renderMeta(d);
  if(q('#matches'))renderMatches(d.matches||[]);
  if(q('#bulletin-stats'))renderStats(d);
 }catch(e){
  const m=q('#matches');if(m)m.innerHTML='<div class="card empty">Veri dosyası yüklenemedi.</div>';
  const t=q('#match-stats');if(t)t.innerHTML='<tr><td colspan="9" class="empty">İstatistik verisi yüklenemedi.</td></tr>';
 }
}

function renderMeta(d){
 const u=q('#updated-at');
 if(u)u.textContent=d.generated_at?`Son güncelleme: ${turkeyDate(d.generated_at)}`:'Güncelleme zamanı bilinmiyor';
 const n=q('#mode-note');
 if(n){
  const source=d.source==='iddaa.com'?'iddaa.com maç önü bülteni':'veri kaynağı';
  n.innerHTML=`<div class="source-note">Kaynak: <strong>${esc(source)}</strong>. Yüzdeler normalize edilmiş piyasa olasılıkları ve eksik yarı marketlerinde istatistiksel model birleşimidir.</div>`;
 }
}

function renderMatches(ms){
 if(!ms.length){q('#matches').innerHTML='<div class="card empty">Yaklaşan maç bulunamadı.</div>';return}
 q('#matches').innerHTML=ms.map(m=>{
  const odds=m.iddaa_odds||{};
  return `<article class="card">
   <div class="match-top"><div><div class="league-tag">${esc(m.league||'Futbol')}</div><div class="date">${esc(turkeyDate(m.kickoff,m.kickoff_label))}</div></div><div class="badge">${esc(m.model_label||'Tahmin')}</div></div>
   <div class="teams"><div class="team">${esc(m.home_team)}</div><div class="vs">VS</div><div class="team">${esc(m.away_team)}</div></div>
   <div class="prob-row">
    <div class="prob"><span>1 <small>${fmtOdd(odds['1'])}</small></span><strong>${pct(m.home_win)}</strong></div>
    <div class="prob"><span>X <small>${fmtOdd(odds['X'])}</small></span><strong>${pct(m.draw)}</strong></div>
    <div class="prob"><span>2 <small>${fmtOdd(odds['2'])}</small></span><strong>${pct(m.away_win)}</strong></div>
   </div>
   <div class="featured-prob ${cls(m.over_2_5)}"><div><div class="label">2,5 Üst Gol Olasılığı</div><div class="hint">İddaa Üst oranı: ${fmtOdd(odds.over_2_5)}</div></div><div class="value">${pct(m.over_2_5)}</div></div>
   <div class="kg-grid">
    <div class="kg ${cls(m.first_half_btts)}"><div class="label">İlk Yarı KG Var</div><div class="value">${pct(m.first_half_btts)}</div></div>
    <div class="kg ${cls(m.second_half_btts)}"><div class="label">2. Yarı KG Var</div><div class="value">${pct(m.second_half_btts)}</div></div>
   </div>
   <div class="confidence"><span>Skor tahmini</span><strong>${esc(m.predicted_score||'-')}</strong></div>
   <div class="confidence"><span>Veri güveni</span><strong>${pct(m.confidence)}</strong></div>
   <div class="meter"><i style="width:${m.confidence==null?'0%':pct(m.confidence)}"></i></div>
  </article>`;
 }).join('');
}

function renderStats(d){
 const b=d.bulletin||{};
 q('#bulletin-stats').innerHTML=[
  ['Bülten Maçı',b.matches],
  ['Lig',b.leagues],
  ['Ort. 2,5 Üst',pct(b.over_2_5_avg)],
  ['Ort. 2Y KG',pct(b.second_half_btts_avg)]
 ].map(([k,v])=>`<div class="stat"><div class="n">${esc(v??'-')}</div><div class="k">${esc(k)}</div></div>`).join('');

 const rows=d.matches||[];
 q('#match-stats').innerHTML=rows.length?rows.map(m=>`<tr>
  <td><strong>${esc(m.league||'-')}</strong></td>
  <td>${esc(m.home_team)}<br><span class="muted">vs ${esc(m.away_team)}</span></td>
  <td>${esc(turkeyDate(m.kickoff))}</td>
  <td>${pct(m.home_win)}</td>
  <td>${pct(m.draw)}</td>
  <td>${pct(m.away_win)}</td>
  <td><span class="pill">${pct(m.over_2_5)}</span></td>
  <td>${pct(m.first_half_btts)}</td>
  <td>${pct(m.second_half_btts)}</td>
 </tr>`).join(''):'<tr><td colspan="9" class="empty">Bülten maçı bulunamadı.</td></tr>';
}
load();
})();