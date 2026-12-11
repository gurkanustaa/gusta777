(() => {
"use strict";
const auth=window.FootballAuth, $=id=>document.getElementById(id);
if(!auth){$("coupon-message").textContent="Giriş modülü yüklenemedi. Sayfayı yenile.";return;}
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct=v=>new Intl.NumberFormat("tr-TR",{style:"percent",maximumFractionDigits:1}).format(v);
const dt=v=>new Intl.DateTimeFormat("tr-TR",{timeZone:"Europe/Istanbul",dateStyle:"short",timeStyle:"short"}).format(new Date(v));
let session=auth.signedIn(), options=[], filteredOptions=[], busy=false, generation=0;
const couponSort=new Map();
let cachedCoupons=[];
function message(t){$("coupon-message").textContent=t||""}
async function freshness(){try{const activeGeneration=generation,d=await auth.bulletin();if(activeGeneration!==generation)return;const age=(Date.now()-Date.parse(d.generated_at))/3600000;let el=$("coupon-freshness");if(!el){el=document.createElement("p");el.id="coupon-freshness";el.className="muted";$("coupon-message").after(el)}el.textContent=age>6?"Uyarı: Tahmin verisi 6 saatten eski. Son site güncellemesi: "+dt(d.generated_at):"";}catch(e){}}
const rpc=(name,args={})=>auth.rpc(name,args);
function show(){$("coupon-login-notice").hidden=!!session;$("coupon-app").hidden=!session;if(!session){$("coupon-list").replaceChildren();options=[];filteredOptions=[];cachedCoupons=[];couponSort.clear();message("")}}
function optionList(el,values,all){const prev=el.value;el.replaceChildren();if(all)el.add(new Option("Tüm ligler",""));for(const v of values)el.add(new Option(v,v));if([...el.options].some(o=>o.value===prev))el.value=prev;}
function updateLeagues(){optionList($("coupon-league"),[...new Set(options.filter(o=>o.day===$("coupon-date").value).map(o=>o.league))].sort((a,b)=>a.localeCompare(b,"tr")),true);updateCount()}
const checks=()=>[...document.querySelectorAll('input[name="coupon-choice"]')];
const selected=()=>checks().filter(el=>el.checked).map(el=>el.value);
const couponSize=()=>Number($("coupon-size").value);
const scoreAgreement=(size,choices)=>size===5&&choices.length>0&&
 choices.every(choice=>!choice.startsWith("first_half_btts:")&&!choice.startsWith("second_half_btts:"));
function updateCount(){
 const day=$("coupon-date").value,league=$("coupon-league").value,size=couponSize(),choices=selected();
 const count=filteredOptions.filter(o=>o.day===day&&(!league||o.league===league)).reduce((n,o)=>n+Number(o.count),0);
 const rule=scoreAgreement(size,choices)?"Skor uyumu":"En yüksek model olasılığı";
 $("eligible-count").textContent=busy?"Veriler güncelleniyor…":!choices.length?"En az bir tahmin türü seç.":
  count>=size?size+" maç kaydedilecek · "+rule:count+" / "+size+" uygun maç · "+rule;
 $("create-coupon").disabled=busy||!choices.length||count<size;
 for(const el of [...checks(),$("choices-all"),$("choices-none"),$("coupon-date"),$("coupon-league"),$("coupon-size"),...document.querySelectorAll(".coupon-delete")])el.disabled=busy;
}
const names={result:"Maç sonucu",over_2_5:"2,5 gol",first_half_btts:"İY KG",second_half_btts:"2Y KG",btts:"MS KG",total_goals:"Toplam gol"};
const states={correct:"Doğru",wrong:"Yanlış",pending:"Bekliyor",void:"İptal",unavailable:"Yarı skoru eksik"};
function label(d){return (names[d.market]||d.market)+": "+(d.market==="result"?d.selection:d.market==="total_goals"?d.selection+" gol":d.market==="over_2_5"?(d.selection==="yes"?"Üst":"Alt"):(d.selection==="yes"?"Var":"Yok"))}
function sortCouponRows(rows,key="kickoff",direction="asc",predictionLabel=d=>d.market, stateLabel=d=>d.state){
 const text=(a,b)=>String(a??"").localeCompare(String(b??""),"tr",{numeric:true,sensitivity:"base"});
 const time=(a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff);
 const match=(a,b)=>text(a.home_team,b.home_team)||text(a.away_team,b.away_team);
 const tie=(a,b)=>time(a,b)||text(a.league,b.league)||match(a,b)||text(a.match_id,b.match_id);
 const score=s=>typeof s==="string"&&/^\d+-\d+$/.test(s)?s.split("-").map(Number):null;
 const pair=(a,b)=>a[0]-b[0]||a[1]-b[1];
 const selected=rows.slice().sort((a,b)=>Number(b.probability)-Number(a.probability)||time(a,b)||text(a.match_id,b.match_id)).slice(0,10);
 return selected.sort((a,b)=>{
  let cmp=0;
  switch(key){
   case "league":cmp=text(a.league,b.league);break;
   case "match":cmp=match(a,b);break;
   case "probability":cmp=Number(a.probability)-Number(b.probability);break;
   case "prediction":cmp=text(predictionLabel(a),predictionLabel(b));break;
   case "state":cmp=text(stateLabel(a),stateLabel(b));break;
   case "score":{
    const x=score(a.score),y=score(b.score);
    if(!x!==!y)return x?-1:1;
    if(x&&y){cmp=pair(x,y);if(!cmp){const h=score(a.half_score),k=score(b.half_score);if(!h!==!k)return h?-1:1;if(h&&k)cmp=pair(h,k)}}
    break;
   }
   default:cmp=time(a,b);
  }
  return (direction==="desc"?-cmp:cmp)||tie(a,b);
 });
}
const columns=[["match","Maç"],["league","Lig"],["kickoff","TSİ"],["prediction","Tahmin"],["probability","Olasılık"],["score","MS / İY"],["state","Durum"]];
function sortHead(key,title,order){
 const active=order.key===key;
 return '<th scope="col" aria-sort="'+(active?(order.direction==="asc"?"ascending":"descending"):"none")+'"><div class="coupon-sort-head"><span>'+esc(title)+'</span><span class="coupon-sort-arrows">'+["asc","desc"].map(dir=>'<button type="button" class="coupon-sort'+(active&&order.direction===dir?' is-active':'')+'" data-key="'+key+'" data-dir="'+dir+'" aria-label="'+esc(title+(dir==="asc"?" artan sırala":" azalan sırala"))+'" title="'+esc(dir==="asc"?"Artan (ASC)":"Azalan (DESC)")+'" aria-pressed="'+(active&&order.direction===dir)+'">'+(dir==="asc"?"▲":"▼")+'</button>').join("")+'</span></div></th>';
}
function couponModelVersions(rows){
 const versions=new Map();
 for(const {model_version:version} of rows){
  const match=typeof version==="string"?version.match(/\bv(\d+)\b/i):null;
  if(match&&!versions.has(match[1]))versions.set(match[1],version);
 }
 if(!versions.size)return "";
 const badges=[...versions].map(([number,version])=>'<span class="pill coupon-model-version" title="'+esc(version)+'">V'+esc(number)+'</span>');
 return '<div class="coupon-sub">Model '+badges.join(" ")+'</div>';
}
function couponRule(c){
 const rule={score_agreement:"Skor uyumu",highest_probability:"En yüksek model olasılığı"}[c.selection_rule];
 if(!rule)return "";
 const choices=Array.isArray(c.requested_choices)?c.requested_choices.map(choice=>{
  const [market,selection]=choice.split(":");
  return esc(label({market,selection}));
 }):[];
 return '<div class="coupon-sub">Seçim kuralı · '+rule+'</div>'+
  (choices.length?'<details class="coupon-sub"><summary>İşaretlenen seçenekler</summary><p>'+choices.join(" · ")+'</p></details>':"");
}
function card(c){const order=couponSort.get(c.id)||{key:"kickoff",direction:"asc"},a=sortCouponRows(c.details||[],order.key,order.direction,label,d=>states[d.state]||d.state),n=a.length,count=k=>a.filter(x=>x.state===k).length,ok=count("correct"),bad=count("wrong"),wait=count("pending"),excluded=count("void")+count("unavailable");
 const metrics=[["Doğru",ok,"correct"],["Yanlış",bad,"wrong"],["Bekleyen",wait,"pending"],["Hariç",excluded,"void"],["Başarı",ok+bad?pct(ok/(ok+bad)):"—",""]];
 return '<article class="card coupon-card" data-coupon-id="'+esc(c.id)+'"><h3>Kupon #'+esc(c.id.slice(0,8))+'</h3>'+couponModelVersions(a)+couponRule(c)+'<div class="coupon-sub">'+esc(dt(c.created_at))+' · '+esc(c.match_date)+' · '+esc(c.league_filter||"Tüm ligler")+' · '+n+' maç'+'</div><div class="coupon-metrics">'+metrics.map(([k,v,s])=>'<div class="coupon-metric"><small>'+k+'</small><strong class="coupon-'+s+'">'+esc(v)+'</strong></div>').join("")+'</div><div class="coupon-bar">'+[["correct",ok],["wrong",bad],["pending",wait],["void",excluded]].map(([s,v])=>'<span class="coupon-'+s+'" style="width:'+(n?100*v/n:0)+'%"></span>').join("")+'</div><div class="table-wrap"><table><thead><tr><th scope="col">#</th>'+columns.map(([k,t])=>sortHead(k,t,order)).join("")+'</tr></thead><tbody>'+a.map((d,i)=>'<tr><td>'+(i+1)+'</td><td><strong>'+esc(d.home_team)+' – '+esc(d.away_team)+'</strong></td><td>'+esc(d.league)+'</td><td>'+esc(dt(d.kickoff))+'</td><td>'+esc(label(d))+'</td><td>'+pct(Number(d.probability))+'</td><td>'+esc(d.score||"—")+' / '+esc(d.half_score||"—")+'</td><td class="coupon-'+esc(d.state)+'">'+esc(states[d.state]||d.state)+'</td></tr>').join("")+'</tbody></table></div><div class="coupon-card-footer"><button type="button" class="coupon-delete" data-id="'+esc(c.id)+'" aria-label="Kuponu sil" title="Kuponu sil"><svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg><span>Kuponu sil</span></button></div></article>';
}
async function refresh(){if(!session||busy)return;const g=generation;busy=true;filteredOptions=[];updateCount();try{const [o,f,c]=await Promise.all([rpc("football_coupon_options"),rpc("football_coupon_options_filtered",{p_choices:selected(),p_size:couponSize()}),rpc("football_list_coupons")]);if(g!==generation)return;options=Array.isArray(o)?o:[];filteredOptions=Array.isArray(f)?f:[];optionList($("coupon-date"),[...new Set(options.map(x=>x.day))].sort(),false);updateLeagues();cachedCoupons=Array.isArray(c)?c:[];const ids=new Set(cachedCoupons.map(x=>x.id));for(const id of couponSort.keys())if(!ids.has(id))couponSort.delete(id);$("coupon-list").innerHTML=cachedCoupons.length?cachedCoupons.map(card).join(""):'<div class="card coupon-card">Henüz kayıtlı kupon yok.</div>';message("");freshness()}catch(e){if(g===generation)message("Veri alınamadı: "+e.message)}finally{if(g===generation){busy=false;updateCount()}}}
$("coupon-date").addEventListener("change",updateLeagues);$("coupon-league").addEventListener("change",updateCount);$("coupon-size").addEventListener("change",refresh);
$("coupon-form").addEventListener("submit",async e=>{e.preventDefault();if(busy||!session||$("create-coupon").disabled)return;busy=true;updateCount();const g=generation;let saved=false;try{await rpc("football_create_coupon_filtered",{p_day:$("coupon-date").value,p_league:$("coupon-league").value||null,p_choices:selected(),p_size:couponSize()});saved=true}catch(err){if(g===generation)message("Kupon oluşturulamadı: "+err.message)}finally{if(g===generation){busy=false;updateCount()}}if(saved&&g===generation){await refresh();if(g===generation)message("Kupon PostgreSQL'e kaydedildi.")}});
for(const el of checks())el.addEventListener("change",refresh);
$("choices-all").addEventListener("click",()=>{for(const el of checks())el.checked=true;refresh()});
$("choices-none").addEventListener("click",()=>{for(const el of checks())el.checked=false;refresh()});
$("coupon-list").addEventListener("click",async e=>{const sort=e.target.closest(".coupon-sort");if(sort){const article=sort.closest("[data-coupon-id]"),id=article?.dataset.couponId,record=cachedCoupons.find(c=>c.id===id);if(!record)return;const key=sort.dataset.key,direction=sort.dataset.dir;if(!columns.some(([k])=>k===key)||!["asc","desc"].includes(direction))return;couponSort.set(id,{key,direction});const wrap=article.querySelector(".table-wrap"),scroll=wrap?.scrollLeft||0;article.outerHTML=card(record);const next=[...$("coupon-list").querySelectorAll("[data-coupon-id]")].find(el=>el.dataset.couponId===id);if(next){next.querySelector(".table-wrap").scrollLeft=scroll;next.querySelector('.coupon-sort[data-key="'+key+'"][data-dir="'+direction+'"]')?.focus({preventScroll:true})}updateCount();return}const b=e.target.closest(".coupon-delete");if(!b||busy||!session)return;if(!confirm("Bu kupon ve tahmin detayları kalıcı olarak silinsin mi?"))return;const g=generation;busy=true;updateCount();let deleted=false;try{deleted=await rpc("football_delete_coupon",{p_coupon_id:b.dataset.id});if(!deleted)throw new Error("Kupon bulunamadı veya silme yetkin yok.")}catch(err){if(g===generation)message("Kupon silinemedi: "+err.message)}finally{if(g===generation){busy=false;updateCount()}}if(deleted&&g===generation){await refresh();if(g===generation)message("Kupon silindi.")}});
$("refresh-coupons").addEventListener("click",refresh);auth.subscribe(signed=>{generation++;busy=false;session=signed;show();if(session)refresh()});show();if(session)refresh();setInterval(()=>{if(!document.hidden)refresh()},60000);
})();