(function(){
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
const kgKeys=['first_half_btts','second_half_btts','btts'],halfKeys=kgKeys.slice(0,2);
function positive(rows,ks){let tp=0,fp=0,fn=0,tn=0;for(const m of rows)for(const k of ks){const x=m.settlement?.checks?.[k];if(typeof x?.actual!=='boolean'||typeof x?.prediction!=='boolean')continue;if(x.prediction){if(x.actual)tp++;else fp++}else{if(x.actual)fn++;else tn++}}const n=tp+fp+fn+tn,p=tp+fp?100*tp/(tp+fp):null,rec=tp+fn?100*tp/(tp+fn):null;return {tp,fp,fn,tn,n,predicted:tp+fp,actual:tp+fn,p,rec,f1:2*tp+fp+fn?100*2*tp/(2*tp+fp+fn):null,base:n?100*(tp+fn)/n:null,lift:tp+fp&&tp+fn?n*tp/((tp+fp)*(tp+fn)):null,c:tp}}
function marketCount(rows,k){return kgKeys.includes(k)?positive(rows,[k]):count(rows,[k])}
const fmt=x=>x==null?'—':'%'+x.toFixed(1).replace('.',',');
const bar=(name,x)=>'<div class="perf-line"><span>'+esc(name)+'</span><div class="perf-track"><div class="perf-fill" style="width:'+(x.p??0)+'%"></div></div><small>'+fmt(x.p)+' · '+x.c+'/'+x.n+'</small></div>';
function label(v,k){return typeof v==='boolean'?(k==='over_2_5'?(v?'Üst':'Alt'):(v?'Var':'Yok')):String(v??'—')}
function cell(m,k){const x=m.settlement?.checks?.[k];if(!x)return '—';if(kgKeys.includes(k)&&typeof x.prediction==='boolean'){if(!x.prediction&&!x.actual)return '<span class="muted">Yok · kapsam dışı</span>';if(!x.prediction&&x.actual)return '<span class="perf-cell perf-bad">Kaçırılan Var</span><br><small>Gerçek: Var</small>';return '<span class="perf-cell '+(x.actual?'perf-ok':'perf-bad')+'">'+(x.actual?'✓ Var':'✗ Var')+'</span><br><small>Gerçek: '+(x.actual?'Var':'Yok')+'</small>'}return '<span class="perf-cell '+(x.correct?'perf-ok':'perf-bad')+'">'+(x.correct?'✓':'✗')+' '+esc(label(x.prediction,k))+'</span><br><small>Gerçek: '+esc(label(x.actual,k))+'</small>'}
const auth=window.FootballAuth;
if(!auth)return;
let loadId=0;
async function load(id){
try{
const d=await auth.bulletin();
if(id!==loadId)return;
q('#perf-updated').hidden=true;
const map=new Map((d.archive||[]).filter(m=>!d.scope_enabled||m.scope_active===true).map(m=>[String(m.match_id),m]));for(const m of d.matches||[])if((!d.scope_enabled||m.scope_active===true)&&Date.parse(m.kickoff)<=Date.now()&&!map.has(String(m.match_id)))map.set(String(m.match_id),m);
const all=[...map.values()].filter(m=>Number.isFinite(Date.parse(m.kickoff))).sort((a,b)=>Date.parse(b.kickoff)-Date.parse(a.kickoff));
const dates=[...new Set(all.map(m=>day(m.kickoff)))].sort().reverse(),leagues=[...new Set(all.map(m=>m.league||'Diğer'))].sort((a,b)=>a.localeCompare(b,'tr'));
q('#perf-date').innerHTML='<option value="">Tüm günler</option>'+dates.map(x=>'<option>'+esc(x)+'</option>').join('');
q('#perf-league').innerHTML='<option value="">Tüm ligler</option>'+leagues.map(x=>'<option>'+esc(x)+'</option>').join('');
q('#perf-date').value='';
function renderValidation(){
 const root=q('#v6-validation-report'), report=d.validation_v6;
 if(!root)return;
 if(!report||report.status!=='tested'){
  root.textContent=report?.reason||'V6 karşılaştırması henüz yayımlanmadı.';
  return;
 }
 const label=key=>names[keys.indexOf(key)]||key;
 const number=value=>typeof value==='number'?value.toFixed(4):'—';
 const pressure=report.pressure?.metric_coverage?.full;
 root.innerHTML='<p>'+esc(report.test_start)+' – '+esc(report.test_end)+' · '+esc(report.test_rows)+' test maçı · '+esc(report.folds?.length)+' zaman dilimi · '+esc(report.source)+'</p>'+
  '<p>'+esc(d.model==='adaptive-football-v6'?'V6 aktif':'V5 referanslı yayın sürümü aktif')+' · '+esc(report.gate?.passed?'Başarı eşikleri karşılandı':'Canlıya geçiş eşikleri karşılanmadı')+'</p>'+
  (report.gate?.failures?.length?'<ul>'+report.gate.failures.map(reason=>'<li>'+esc(reason)+'</li>').join('')+'</ul>':'')+
  (pressure?'<p class="muted">MS veri kapsamı · Korner '+esc(pressure.corners)+' · Şut '+esc(pressure.shots)+' · İsabetli şut '+esc(pressure.shots_on)+' · xG '+esc(pressure.xg)+' · Topa sahip olma '+esc(pressure.possession)+'</p>':'')+
  '<p class="muted">Log Loss ve Brier düşük, PR-AUC yüksek olmalıdır. Seçim ilk test dilimlerinde yapılır ve son dilimde ayrıca sınanır.</p>'+
  '<div class="table-wrap"><table><thead><tr><th>Tahmin</th><th>Model</th><th>Maç</th><th>Log Loss</th><th>Brier</th><th>PR-AUC</th><th>Son dilim Log Loss</th></tr></thead><tbody>'+
  Object.entries(report.markets).flatMap(([key,models])=>Object.entries(models).map(([model,m])=>'<tr><th scope="row">'+esc(label(key))+'</th><td>'+esc(model)+(report.winners?.[key]===model?' · Seçilen aday':'')+'</td><td>'+m.n+'</td><td>'+number(m.log_loss)+'</td><td>'+number(m.brier)+'</td><td>'+number(m.ap)+'</td><td>'+number(report.folds.at(-1)?.markets?.[key]?.[model]?.log_loss)+'</td></tr>')).join('')+'</tbody></table></div>';
}
renderValidation();
function renderMlReport(){
 const root=q('#half-ml-report');if(!root)return;const r=d.half_ml_report;
 if(!r){
  if(d.model==='adaptive-football-v6'){root.hidden=true;const heading=q('#half-ml-heading');if(heading)heading.hidden=true;}
  else root.textContent='KG Var makine öğrenmesi testi henüz yayımlanmadı.';
  return;
 }
 const percent=x=>typeof x==='number'?fmt(x*100):'—',decimal=x=>typeof x==='number'?x.toFixed(3):'—';
 const titles={first_half_btts:'İlk yarı KG Var',second_half_btts:'İkinci yarı KG Var'};
 root.innerHTML='<p class="muted">'+esc(r.version)+' · '+esc(r.historical_matches??0)+' geçmiş maç · '+esc(r.feature_rows??0)+' eğitim/test satırı · '+esc(r.feature_count??0)+' özellik · '+esc(r.competitions??0)+' organizasyon</p>'+(r.pressure?'<p class="muted">Baskı istatistikleri: '+esc(r.pressure.full_matches)+' MS, '+esc(r.pressure.first_half_matches)+' İY, '+esc(r.pressure.second_half_matches)+' 2Y maç · '+(r.pressure_features_enabled?'Baskı özellikleri eğitimde kullanılıyor':'Baskı verisi biriktiriliyor; henüz skor modelinde')+'</p>':'')+'<p class="muted">Kronolojik ayrım: eğitim '+esc(r.split_rows?.train??'—')+' · kalibrasyon '+esc(r.split_rows?.calibration??'—')+' · eşik seçimi '+esc(r.split_rows?.threshold??'—')+' · bağımsız test '+esc(r.split_rows?.test??'—')+' · test başlangıcı '+esc(r.period?.test_start??'—')+'</p>'+Object.entries(titles).map(([k,title])=>{const h=r.halves?.[k];if(!h)return '<p>'+esc(title)+': '+esc(r.reason||'Yetersiz veri')+'</p>';const metrics=[['ML aday',h.candidate],['Sadece skor/form ML',h.score_only_candidate],['Poisson ayarlı eşik',h.poisson_tuned],['Poisson %50',h.poisson_50]].filter(x=>x[1]);return '<h3>'+esc(title)+' · '+(h.active?'ML etkin':'Poisson korunuyor')+'</h3><p class="muted">'+esc(h.reason||'')+(typeof h.precision_lift==='number'?' · KG Var lift: '+h.precision_lift.toFixed(2)+'×':'')+(h.pressure_added_value===true?' · Baskı verisinin ek katkısı doğrulandı':h.pressure_added_value===false?' · Baskı verisinin ek katkısı doğrulanmadı':'')+'</p><div class="table-wrap"><table style="min-width:690px"><thead><tr><th>Model</th><th>Test n</th><th>Var doğru / tahmin</th><th>Precision</th><th>Recall</th><th>F1</th><th>PR-AUC (AP)</th><th>Brier</th><th>Var eşiği</th></tr></thead><tbody>'+metrics.map(([name,m])=>'<tr><td>'+esc(name)+'</td><td>'+m.n+'</td><td>'+m.true_yes+'/'+m.predicted_yes+'</td><td>'+percent(m.precision)+'</td><td>'+percent(m.recall)+'</td><td>'+percent(m.f1)+'</td><td>'+decimal(m.ap)+'</td><td>'+decimal(m.brier)+'</td><td>'+percent(m.threshold)+'</td></tr>').join('')+'</tbody></table></div>'}).join('')+'<p class="muted">Genel tarihsel testtir; günlük filtrelerden bağımsızdır. Precision = doğru Var / Var tahmini, recall = yakalanan Var / gerçekleşen Var. Brier düşük, PR-AUC yüksek olmalıdır. İki model ortak test maçlarında karşılaştırılır. Pozitif sınıf başarısı ve kalibrasyon birlikte iyileşmezse Poisson kullanılır.</p>';
}
renderMlReport();
function render(){const selected=q('#perf-date').value,league=q('#perf-league').value,base=all.filter(m=>!league||(m.league||'Diğer')===league),rows=base.filter(m=>!selected||day(m.kickoff)===selected),eligible=rows.filter(m=>m.model_status==='ready'),finished=eligible.filter(m=>m.settlement?.status==='finished'),waiting=eligible.filter(m=>!['finished','void'].includes(m.settlement?.status)),x=positive(rows,halfKeys);
q('#perf-kpis').innerHTML=[['Arşiv maçı',rows.length],['Sonucu doğrulanan tahminli maç',finished.length],['Sonuç bekleyen tahminli maç',waiting.length],['Yarı KG Var isabeti',fmt(x.p)],['Doğru Var / Var tahmini',x.tp+' / '+x.predicted],['Gerçekleşen Var / yakalanan',x.actual+' / '+x.tp],['Yarı KG Var yakalama (Recall)',fmt(x.rec)]].map(([k,v])=>'<div class="stat"><div class="n">'+esc(v)+'</div><div class="k">'+esc(k)+'</div></div>').join('');
q('#kg-positive-report').innerHTML='<p class="muted">Yalnızca KG Var tahminleri isabet hesabına girer. Gerçekleşip kaçırılan Var sonuçları Recall ve F1 ile ölçülür. Doğru KG Yok sonuçları bu başarıyı yükseltmez.</p><div class="table-wrap"><table class="kg-positive-table"><thead><tr><th>Tahmin</th><th>Maç</th><th>Var tahmini</th><th>Doğru Var</th><th>Yanlış Var</th><th>Gerçekleşen Var</th><th>Kaçırılan Var</th><th>İsabet</th><th>Yakalama</th><th>F1</th><th>Doğal oran</th><th>Lift</th></tr></thead><tbody>'+[...kgKeys.map(k=>[k,positive(rows,[k])]),['half_total',x]].map(([k,v])=>'<tr><th scope="row">'+esc(k==='half_total'?'Yarı KG toplamı':names[keys.indexOf(k)]+' Var')+'</th><td>'+v.n+'</td><td>'+v.predicted+'</td><td class="perf-ok">'+v.tp+'</td><td class="perf-bad">'+v.fp+'</td><td>'+v.actual+'</td><td class="perf-bad">'+v.fn+'</td><td><strong>'+fmt(v.p)+'</strong></td><td>'+fmt(v.rec)+'</td><td>'+fmt(v.f1)+'</td><td>'+fmt(v.base)+'</td><td>'+(v.lift==null?'—':v.lift.toFixed(2)+'×')+'</td></tr>').join('')+'</tbody></table></div><p class="muted">Yarı KG toplamı iki ayrı tahminin toplamıdır, benzersiz maç sayısı değildir. Var tahmini yapılmadıysa isabet — gösterilir.</p>';
q('#perf-markets').innerHTML=keys.map((k,i)=>{const v=marketCount(rows,k);return kgKeys.includes(k)?bar(names[i]+' Var',{p:v.p,c:v.tp,n:v.predicted}):bar(names[i],v)}).join('');
q('#perf-trend').innerHTML=dates.length?dates.slice(0,30).reverse().map(t=>{const v=positive(base.filter(m=>day(m.kickoff)===t),halfKeys);return bar(t,{p:v.p,c:v.tp,n:v.predicted})}).join(''):'Henüz arşiv kaydı yok.';
q('#perf-detail').innerHTML=rows.length?rows.map(m=>'<tr><td><strong>'+esc(m.home_team)+' – '+esc(m.away_team)+'</strong><br><small>'+flagImage(m.league)+' '+esc(m.league)+' · '+esc(day(m.kickoff))+'</small></td><td>'+esc(m.settlement?.status==='finished'?(m.settlement.score+' / '+(m.settlement.half_score||'—')):m.settlement?.status==='void'?'İptal':'Bekleniyor')+(m.model_status!=='ready'?'<br><small>Tahmin yok</small>':'')+'</td>'+keys.map(k=>'<td>'+cell(m,k)+'</td>').join('')+'</tr>').join(''):'<tr><td colspan="9">Henüz kayıt yok.</td></tr>';
}
q('#perf-date').onchange=render;q('#perf-league').onchange=render;render();
}catch(e){
 if(id!==loadId)return;
 const status=q('#perf-updated');
 status.textContent='Performans verisi yüklenemedi.';
 status.hidden=false;
}
}
function onSession(signed){
 const id=++loadId;
 if(signed)load(id);
}
auth.subscribe(onSession);
onSession(auth.signedIn());
})();