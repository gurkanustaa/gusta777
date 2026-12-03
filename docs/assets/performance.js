(async function(){
const q=s=>document.querySelector(s),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const countryFlags={
"england":"🏴󠁧󠁢󠁥󠁮󠁧󠁿","ingiltere":"🏴󠁧󠁢󠁥󠁮󠁧󠁿","scotland":"🏴󠁧󠁢󠁳󠁣󠁴󠁿","iskocya":"🏴󠁧󠁢󠁳󠁣󠁴󠁿","wales":"🏴󠁧󠁢󠁷󠁬󠁳󠁿","galler":"🏴󠁧󠁢󠁷󠁬󠁳󠁿",
"turkey":"🇹🇷","turkiye":"🇹🇷","spain":"🇪🇸","ispanya":"🇪🇸","italy":"🇮🇹","italya":"🇮🇹","germany":"🇩🇪","almanya":"🇩🇪","france":"🇫🇷","fransa":"🇫🇷","netherlands":"🇳🇱","hollanda":"🇳🇱","portugal":"🇵🇹","portekiz":"🇵🇹","belgium":"🇧🇪","belcika":"🇧🇪","brazil":"🇧🇷","brezilya":"🇧🇷","argentina":"🇦🇷","arjantin":"🇦🇷","austria":"🇦🇹","avusturya":"🇦🇹","switzerland":"🇨🇭","isvicre":"🇨🇭","greece":"🇬🇷","yunanistan":"🇬🇷","denmark":"🇩🇰","danimarka":"🇩🇰","norway":"🇳🇴","norvec":"🇳🇴","sweden":"🇸🇪","isvec":"🇸🇪","finland":"🇫🇮","finlandiya":"🇫🇮","poland":"🇵🇱","polonya":"🇵🇱","czech republic":"🇨🇿","czechia":"🇨🇿","cekya":"🇨🇿","croatia":"🇭🇷","hirvatistan":"🇭🇷","serbia":"🇷🇸","sirbistan":"🇷🇸","romania":"🇷🇴","romanya":"🇷🇴","bulgaria":"🇧🇬","bulgaristan":"🇧🇬","hungary":"🇭🇺","macaristan":"🇭🇺","slovakia":"🇸🇰","slovakya":"🇸🇰","slovenia":"🇸🇮","slovenya":"🇸🇮","ukraine":"🇺🇦","ukrayna":"🇺🇦","russia":"🇷🇺","rusya":"🇷🇺","ireland":"🇮🇪","irlanda":"🇮🇪","northern ireland":"🇬🇧","kuzey irlanda":"🇬🇧","usa":"🇺🇸","abd":"🇺🇸","mexico":"🇲🇽","meksika":"🇲🇽","japan":"🇯🇵","japonya":"🇯🇵","south korea":"🇰🇷","guney kore":"🇰🇷","china":"🇨🇳","cin":"🇨🇳","australia":"🇦🇺","avustralya":"🇦🇺","saudi arabia":"🇸🇦","suudi arabistan":"🇸🇦","qatar":"🇶🇦","katar":"🇶🇦","egypt":"🇪🇬","misir":"🇪🇬","morocco":"🇲🇦","fas":"🇲🇦","algeria":"🇩🇿","cezayir":"🇩🇿","tunisia":"🇹🇳","tunus":"🇹🇳","colombia":"🇨🇴","kolombiya":"🇨🇴","chile":"🇨🇱","sili":"🇨🇱","uruguay":"🇺🇾","peru":"🇵🇪","ecuador":"🇪🇨","ekvador":"🇪🇨","bolivia":"🇧🇴","bolivya":"🇧🇴","paraguay":"🇵🇾","venezuela":"🇻🇪","iceland":"🇮🇸","izlanda":"🇮🇸","israel":"🇮🇱","israil":"🇮🇱","cyprus":"🇨🇾","kibris":"🇨🇾","georgia":"🇬🇪","gurcistan":"🇬🇪","azerbaijan":"🇦🇿","azerbaycan":"🇦🇿","kazakhstan":"🇰🇿","kazakistan":"🇰🇿","uzbekistan":"🇺🇿","ozbekistan":"🇺🇿","india":"🇮🇳","hindistan":"🇮🇳","indonesia":"🇮🇩","endonezya":"🇮🇩","thailand":"🇹🇭","tayland":"🇹🇭","vietnam":"🇻🇳","malaysia":"🇲🇾","malezya":"🇲🇾","singapore":"🇸🇬","singapur":"🇸🇬","iran":"🇮🇷","iraq":"🇮🇶","irak":"🇮🇶","jordan":"🇯🇴","urdun":"🇯🇴","lebanon":"🇱🇧","lubnan":"🇱🇧","oman":"🇴🇲","umman":"🇴🇲","bahrain":"🇧🇭","bahreyn":"🇧🇭","kuwait":"🇰🇼","kuveyt":"🇰🇼","south africa":"🇿🇦","guney afrika":"🇿🇦","nigeria":"🇳🇬","nijerya":"🇳🇬","kenya":"🇰🇪","tanzania":"🇹🇿","tanzanya":"🇹🇿","rwanda":"🇷🇼","ruanda":"🇷🇼","ethiopia":"🇪🇹","etiyopya":"🇪🇹","myanmar":"🇲🇲","honduras":"🇭🇳","guatemala":"🇬🇹","montenegro":"🇲🇪","karadag":"🇲🇪","albania":"🇦🇱","arnavutluk":"🇦🇱","malta":"🇲🇹","belarus":"🇧🇾","botswana":"🇧🇼","new zealand":"🇳🇿","yeni zelanda":"🇳🇿","canada":"🇨🇦","kanada":"🇨🇦","europe":"🇪🇺","uefa":"🇪🇺","avrupa":"🇪🇺","caf":"🌍","afc":"🌏","conmebol":"🌎","concacaf":"🌎","world":"🌐","uluslararasi":"🌐"
};
function leagueFlag(name){
 const n=String(name||"").toLowerCase().replace(/ı/g,"i").normalize("NFD").replace(/[\u0300-\u036f]/g,"").trim();
 for(const k of Object.keys(countryFlags).sort((a,b)=>b.length-a.length)){if(n===k||n.startsWith(k+" ")||n.startsWith(k+"·"))return countryFlags[k]}
 return "🌐";
}

const dayFmt=new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Istanbul',year:'numeric',month:'2-digit',day:'2-digit'});
function day(v){return dayFmt.format(new Date(v))}
const keys=['result','over_2_5','first_half_btts','second_half_btts','score'],names=['Maç sonucu (1-X-2)','2,5 Üst / Alt','İlk yarı KG','İkinci yarı KG','Tam skor'];
function count(rows,ks){let n=0,c=0;for(const m of rows)for(const k of ks){const x=m.settlement?.checks?.[k];if(typeof x?.correct==='boolean'){n++;c+=Number(x.correct)}}return {n,c,p:n?100*c/n:null}}
const fmt=x=>x==null?'—':'%'+x.toFixed(1).replace('.',',');
const bar=(name,x)=>'<div class="perf-line"><span>'+esc(name)+'</span><div class="perf-track"><div class="perf-fill" style="width:'+(x.p??0)+'%"></div></div><small>'+fmt(x.p)+' · '+x.c+'/'+x.n+'</small></div>';
function label(v,k){return typeof v==='boolean'?(k==='over_2_5'?(v?'Üst':'Alt'):(v?'Var':'Yok')):String(v??'—')}
function cell(m,k){const x=m.settlement?.checks?.[k];if(!x)return '—';return '<span class="perf-cell '+(x.correct?'perf-ok':'perf-bad')+'">'+(x.correct?'✓':'✗')+' '+esc(label(x.prediction,k))+'</span><br><small>Gerçek: '+esc(label(x.actual,k))+'</small>'}
try{
const url=new URL('../data/site.json',document.currentScript.src);const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json();
const map=new Map((d.archive||[]).map(m=>[String(m.match_id),m]));for(const m of d.matches||[])if(Date.parse(m.kickoff)<=Date.now()&&!map.has(String(m.match_id)))map.set(String(m.match_id),m);
const all=[...map.values()].filter(m=>Number.isFinite(Date.parse(m.kickoff))).sort((a,b)=>Date.parse(b.kickoff)-Date.parse(a.kickoff));
const dates=[...new Set(all.map(m=>day(m.kickoff)))].sort().reverse(),leagues=[...new Set(all.map(m=>m.league||'Diğer'))].sort((a,b)=>a.localeCompare(b,'tr'));
q('#perf-updated').textContent='Son veri: '+new Date(d.generated_at).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul'})+' (TSİ)';
q('#perf-date').innerHTML='<option value="">Tüm günler</option>'+dates.map(x=>'<option>'+esc(x)+'</option>').join('');
q('#perf-league').innerHTML='<option value="">Tüm ligler</option>'+leagues.map(x=>'<option>'+esc(x)+'</option>').join('');
if(dates.length)q('#perf-date').value=dates[0];
function render(){const selected=q('#perf-date').value,league=q('#perf-league').value,base=all.filter(m=>!league||(m.league||'Diğer')===league),rows=base.filter(m=>!selected||day(m.kickoff)===selected),eligible=rows.filter(m=>m.model_status==='ready'),finished=eligible.filter(m=>m.settlement?.status==='finished'),waiting=eligible.filter(m=>!['finished','void'].includes(m.settlement?.status)),x=count(rows,keys.slice(0,4));
q('#perf-kpis').innerHTML=[['Arşiv maçı',rows.length],['Sonucu doğrulanan tahminli maç',finished.length],['Sonuç bekleyen tahminli maç',waiting.length],['Genel başarı',fmt(x.p)],['Doğru / değerlendirilen',x.c+' / '+x.n]].map(([k,v])=>'<div class="stat"><div class="n">'+esc(v)+'</div><div class="k">'+esc(k)+'</div></div>').join('');
q('#perf-markets').innerHTML=keys.map((k,i)=>bar(names[i],count(rows,[k]))).join('');
q('#perf-trend').innerHTML=dates.length?dates.slice(0,30).reverse().map(t=>bar(t,count(base.filter(m=>day(m.kickoff)===t),keys.slice(0,4)))).join(''):'Henüz arşiv kaydı yok.';
q('#perf-detail').innerHTML=rows.length?rows.map(m=>'<tr><td><strong>'+esc(m.home_team)+' – '+esc(m.away_team)+'</strong><br><small>'+esc(leagueFlag(m.league)+' '+m.league)+' · '+esc(day(m.kickoff))+'</small></td><td>'+esc(m.settlement?.status==='finished'?(m.settlement.score+' / '+(m.settlement.half_score||'—')):m.settlement?.status==='void'?'İptal':'Bekleniyor')+(m.model_status!=='ready'?'<br><small>Tahmin yok</small>':'')+'</td>'+keys.map(k=>'<td>'+cell(m,k)+'</td>').join('')+'</tr>').join(''):'<tr><td colspan="7">Henüz kayıt yok.</td></tr>';
}
q('#perf-date').onchange=render;q('#perf-league').onchange=render;render();
}catch(e){q('#perf-updated').textContent='Performans verisi yüklenemedi.';}
})();