(async function(){
const q=s=>document.querySelector(s),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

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

const dayFmt=new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Istanbul',year:'numeric',month:'2-digit',day:'2-digit'});
function day(v){return dayFmt.format(new Date(v))}
const keys=['result','over_2_5','first_half_btts','second_half_btts','btts','total_goals','score'],names=['Maç sonucu (1-X-2)','2,5 Üst / Alt','İlk yarı KG','İkinci yarı KG','Maç geneli KG','Toplam gol aralığı','Tam skor'];
function count(rows,ks){let n=0,c=0;for(const m of rows)for(const k of ks){const x=m.settlement?.checks?.[k];if(typeof x?.correct==='boolean'){n++;c+=Number(x.correct)}}return {n,c,p:n?100*c/n:null}}
const fmt=x=>x==null?'—':'%'+x.toFixed(1).replace('.',',');
const bar=(name,x)=>'<div class="perf-line"><span>'+esc(name)+'</span><div class="perf-track"><div class="perf-fill" style="width:'+(x.p??0)+'%"></div></div><small>'+fmt(x.p)+' · '+x.c+'/'+x.n+'</small></div>';
function label(v,k){return typeof v==='boolean'?(k==='over_2_5'?(v?'Üst':'Alt'):(v?'Var':'Yok')):String(v??'—')}
function cell(m,k){const x=m.settlement?.checks?.[k];if(!x)return '—';return '<span class="perf-cell '+(x.correct?'perf-ok':'perf-bad')+'">'+(x.correct?'✓':'✗')+' '+esc(label(x.prediction,k))+'</span><br><small>Gerçek: '+esc(label(x.actual,k))+'</small>'}
try{
const url=new URL('../data/site.json',document.currentScript.src);const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json();
const map=new Map((d.archive||[]).filter(m=>!d.scope_enabled||m.scope_active===true).map(m=>[String(m.match_id),m]));for(const m of d.matches||[])if((!d.scope_enabled||m.scope_active===true)&&Date.parse(m.kickoff)<=Date.now()&&!map.has(String(m.match_id)))map.set(String(m.match_id),m);
const all=[...map.values()].filter(m=>Number.isFinite(Date.parse(m.kickoff))).sort((a,b)=>Date.parse(b.kickoff)-Date.parse(a.kickoff));
const dates=[...new Set(all.map(m=>day(m.kickoff)))].sort().reverse(),leagues=[...new Set(all.map(m=>m.league||'Diğer'))].sort((a,b)=>a.localeCompare(b,'tr'));
q('#perf-updated').textContent='Son veri: '+new Date(d.generated_at).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul'})+' (TSİ)';
q('#perf-date').innerHTML='<option value="">Tüm günler</option>'+dates.map(x=>'<option>'+esc(x)+'</option>').join('');
q('#perf-league').innerHTML='<option value="">Tüm ligler</option>'+leagues.map(x=>'<option>'+esc(x)+'</option>').join('');
if(dates.length)q('#perf-date').value=dates[0];
function renderMlReport(){
 const root=q('#half-ml-report');if(!root)return;const r=d.half_ml_report;
 if(!r){root.textContent='KG Var makine öğrenmesi testi henüz yayımlanmadı.';return}
 const percent=x=>typeof x==='number'?fmt(x*100):'—',decimal=x=>typeof x==='number'?x.toFixed(3):'—';
 const titles={first_half_btts:'İlk yarı KG Var',second_half_btts:'İkinci yarı KG Var'};
 root.innerHTML='<p class="muted">'+esc(r.version)+' · '+esc(r.historical_matches??0)+' geçmiş maç · '+esc(r.feature_rows??0)+' eğitim/test satırı · '+esc(r.feature_count??0)+' özellik · '+esc(r.competitions??0)+' organizasyon</p><p class="muted">Kronolojik ayrım: eğitim '+esc(r.split_rows?.train??'—')+' · kalibrasyon '+esc(r.split_rows?.calibration??'—')+' · eşik seçimi '+esc(r.split_rows?.threshold??'—')+' · bağımsız test '+esc(r.split_rows?.test??'—')+' · test başlangıcı '+esc(r.period?.test_start??'—')+'</p>'+Object.entries(titles).map(([k,title])=>{const h=r.halves?.[k];if(!h)return '<p>'+esc(title)+': '+esc(r.reason||'Yetersiz veri')+'</p>';const metrics=[['ML aday',h.candidate],['Poisson ayarlı eşik',h.poisson_tuned],['Poisson %50',h.poisson_50]].filter(x=>x[1]);return '<h3>'+esc(title)+' · '+(h.active?'ML etkin':'Poisson korunuyor')+'</h3><p class="muted">'+esc(h.reason||'')+'</p><div class="table-wrap"><table style="min-width:690px"><thead><tr><th>Model</th><th>Test n</th><th>Var doğru / tahmin</th><th>Precision</th><th>Recall</th><th>F1</th><th>PR-AUC (AP)</th><th>Brier</th><th>Var eşiği</th></tr></thead><tbody>'+metrics.map(([name,m])=>'<tr><td>'+esc(name)+'</td><td>'+m.n+'</td><td>'+m.true_yes+'/'+m.predicted_yes+'</td><td>'+percent(m.precision)+'</td><td>'+percent(m.recall)+'</td><td>'+percent(m.f1)+'</td><td>'+decimal(m.ap)+'</td><td>'+decimal(m.brier)+'</td><td>'+percent(m.threshold)+'</td></tr>').join('')+'</tbody></table></div>'}).join('')+'<p class="muted">Genel tarihsel testtir; günlük filtrelerden bağımsızdır. Precision = doğru Var / Var tahmini, recall = yakalanan Var / gerçekleşen Var. Brier düşük, PR-AUC yüksek olmalıdır. İki model ortak test maçlarında karşılaştırılır. Pozitif sınıf başarısı ve kalibrasyon birlikte iyileşmezse Poisson kullanılır.</p>';
}
renderMlReport();
function render(){const selected=q('#perf-date').value,league=q('#perf-league').value,base=all.filter(m=>!league||(m.league||'Diğer')===league),rows=base.filter(m=>!selected||day(m.kickoff)===selected),eligible=rows.filter(m=>m.model_status==='ready'),finished=eligible.filter(m=>m.settlement?.status==='finished'),waiting=eligible.filter(m=>!['finished','void'].includes(m.settlement?.status)),x=count(rows,keys.slice(0,6));
q('#perf-kpis').innerHTML=[['Arşiv maçı',rows.length],['Sonucu doğrulanan tahminli maç',finished.length],['Sonuç bekleyen tahminli maç',waiting.length],['Genel başarı',fmt(x.p)],['Doğru / değerlendirilen',x.c+' / '+x.n]].map(([k,v])=>'<div class="stat"><div class="n">'+esc(v)+'</div><div class="k">'+esc(k)+'</div></div>').join('');
q('#perf-markets').innerHTML=keys.map((k,i)=>bar(names[i],count(rows,[k]))).join('');
q('#perf-trend').innerHTML=dates.length?dates.slice(0,30).reverse().map(t=>bar(t,count(base.filter(m=>day(m.kickoff)===t),keys.slice(0,6)))).join(''):'Henüz arşiv kaydı yok.';
q('#perf-detail').innerHTML=rows.length?rows.map(m=>'<tr><td><strong>'+esc(m.home_team)+' – '+esc(m.away_team)+'</strong><br><small>'+flagImage(m.league)+' '+esc(m.league)+' · '+esc(day(m.kickoff))+'</small></td><td>'+esc(m.settlement?.status==='finished'?(m.settlement.score+' / '+(m.settlement.half_score||'—')):m.settlement?.status==='void'?'İptal':'Bekleniyor')+(m.model_status!=='ready'?'<br><small>Tahmin yok</small>':'')+'</td>'+keys.map(k=>'<td>'+cell(m,k)+'</td>').join('')+'</tr>').join(''):'<tr><td colspan="9">Henüz kayıt yok.</td></tr>';
}
q('#perf-date').onchange=render;q('#perf-league').onchange=render;render();
}catch(e){q('#perf-updated').textContent='Performans verisi yüklenemedi.';}
})();