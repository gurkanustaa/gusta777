(() => {
"use strict";
const BASE="https://wegygsyourlsrkymwxlv.supabase.co", KEY="sb_publishable_stZVg1mXS6evmKg66C9hrQ_6JpOpoNK";
const STORAGE="football-coupon-session-v1", $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct=v=>new Intl.NumberFormat("tr-TR",{style:"percent",maximumFractionDigits:1}).format(v);
const dt=v=>new Intl.DateTimeFormat("tr-TR",{timeZone:"Europe/Istanbul",dateStyle:"short",timeStyle:"short"}).format(new Date(v));
let session=null, refreshing=null, options=[], filteredOptions=[], busy=false, generation=0;
const couponSort=new Map();
let cachedCoupons=[];
try{session=JSON.parse(sessionStorage.getItem(STORAGE)||"null")}catch(e){}
function setSession(s){session=s;try{if(s)sessionStorage.setItem(STORAGE,JSON.stringify(s));else sessionStorage.removeItem(STORAGE)}catch(e){}}
function message(t){$("coupon-message").textContent=t||""}
async function request(path,body,token){
 const headers={apikey:KEY,"Content-Type":"application/json"};
 if(token)headers.Authorization="Bearer "+token;
 const r=await fetch(BASE+path,{method:"POST",headers,body:JSON.stringify(body||{})});
 const raw=await r.text();let data;try{data=JSON.parse(raw)}catch(e){data=null}
 if(!r.ok){const error=new Error(data?.message||data?.msg||("HTTP "+r.status));error.status=r.status;throw error}return data;
}
function saveAuth(a){setSession({access_token:a.access_token,refresh_token:a.refresh_token,expires_at:a.expires_at||Math.floor(Date.now()/1000)+(a.expires_in||3600),email:a.user?.email||session?.email||""})}
async function access(){
 if(!session)throw new Error("Giriş yapmalısın.");
 if(session.expires_at>Date.now()/1000+60)return session.access_token;
 if(!refreshing){const g=generation;refreshing=request("/auth/v1/token?grant_type=refresh_token",{refresh_token:session.refresh_token}).then(a=>{if(g!==generation)throw new Error("Oturum kapatıldı");saveAuth(a);return session.access_token}).catch(e=>{if(g===generation){setSession(null);show();}throw e}).finally(()=>{refreshing=null})}return refreshing;
}
async function rpc(name,args={}){const token=await access();try{return await request("/rest/v1/rpc/"+name,args,token)}catch(e){if(e.status===401){generation++;setSession(null);show();throw new Error("Oturum süresi doldu, yeniden giriş yap.")}throw e}}
function show(){$("login-form").hidden=!!session;$("coupon-app").hidden=!session;$("account-label").textContent=session?.email||"";if(!session){$("coupon-list").replaceChildren();options=[];filteredOptions=[];cachedCoupons=[];couponSort.clear()}}
function optionList(el,values,all){const prev=el.value;el.replaceChildren();if(all)el.add(new Option("Tüm ligler",""));for(const v of values)el.add(new Option(v,v));if([...el.options].some(o=>o.value===prev))el.value=prev;}
function updateLeagues(){optionList($("coupon-league"),[...new Set(options.filter(o=>o.day===$("coupon-date").value).map(o=>o.league))].sort((a,b)=>a.localeCompare(b,"tr")),true);updateCount()}
const checks=()=>[...document.querySelectorAll('input[name="coupon-choice"]')];
const selected=()=>checks().filter(el=>el.checked).map(el=>el.value);
function updateCount(){const day=$("coupon-date").value,league=$("coupon-league").value,n=filteredOptions.filter(o=>o.day===day&&(!league||o.league===league)).reduce((a,o)=>a+Number(o.count),0);$("eligible-count").textContent=busy?"Veriler güncelleniyor…":!selected().length?"En az bir tahmin türü seç.":n?Math.min(10,n)+" maç kaydedilecek · En yüksek model olasılığı":"Seçilen filtrelere uygun tahmin yok.";$("create-coupon").disabled=busy||!selected().length||n===0;for(const el of [...checks(),$("choices-all"),$("choices-none"),$("coupon-date"),$("coupon-league"),...document.querySelectorAll(".coupon-delete")])el.disabled=busy;}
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
function card(c){const order=couponSort.get(c.id)||{key:"kickoff",direction:"asc"},a=sortCouponRows(c.details||[],order.key,order.direction,label,d=>states[d.state]||d.state),n=a.length,count=k=>a.filter(x=>x.state===k).length,ok=count("correct"),bad=count("wrong"),wait=count("pending"),excluded=count("void")+count("unavailable");
 const metrics=[["Doğru",ok,"correct"],["Yanlış",bad,"wrong"],["Bekleyen",wait,"pending"],["Hariç",excluded,"void"],["Başarı",ok+bad?pct(ok/(ok+bad)):"—",""]];
 return '<article class="card coupon-card" data-coupon-id="'+esc(c.id)+'"><h3>Kupon #'+esc(c.id.slice(0,8))+'</h3><div class="coupon-sub">'+esc(dt(c.created_at))+' · '+esc(c.match_date)+' · '+esc(c.league_filter||"Tüm ligler")+' · '+n+' maç'+(n<10?' (10 maçtan az uygun veri)':'')+'</div><div class="coupon-metrics">'+metrics.map(([k,v,s])=>'<div class="coupon-metric"><small>'+k+'</small><strong class="coupon-'+s+'">'+esc(v)+'</strong></div>').join("")+'</div><div class="coupon-bar">'+[["correct",ok],["wrong",bad],["pending",wait],["void",excluded]].map(([s,v])=>'<span class="coupon-'+s+'" style="width:'+(n?100*v/n:0)+'%"></span>').join("")+'</div><div class="table-wrap"><table><thead><tr><th scope="col">#</th>'+columns.map(([k,t])=>sortHead(k,t,order)).join("")+'</tr></thead><tbody>'+a.map((d,i)=>'<tr><td>'+(i+1)+'</td><td><strong>'+esc(d.home_team)+' – '+esc(d.away_team)+'</strong></td><td>'+esc(d.league)+'</td><td>'+esc(dt(d.kickoff))+'</td><td>'+esc(label(d))+'</td><td>'+pct(Number(d.probability))+'</td><td>'+esc(d.score||"—")+' / '+esc(d.half_score||"—")+'</td><td class="coupon-'+esc(d.state)+'">'+esc(states[d.state]||d.state)+'</td></tr>').join("")+'</tbody></table></div><div class="coupon-card-footer"><button type="button" class="coupon-delete" data-id="'+esc(c.id)+'" aria-label="Kuponu sil" title="Kuponu sil"><svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg><span>Kuponu sil</span></button></div></article>';
}
async function refresh(){if(!session||busy)return;const g=generation;busy=true;updateCount();try{const [o,f,c]=await Promise.all([rpc("football_coupon_options"),rpc("football_coupon_options_filtered",{p_choices:selected()}),rpc("football_list_coupons")]);if(g!==generation)return;options=Array.isArray(o)?o:[];filteredOptions=Array.isArray(f)?f:[];optionList($("coupon-date"),[...new Set(options.map(x=>x.day))].sort(),false);updateLeagues();cachedCoupons=Array.isArray(c)?c:[];const ids=new Set(cachedCoupons.map(x=>x.id));for(const id of couponSort.keys())if(!ids.has(id))couponSort.delete(id);$("coupon-list").innerHTML=cachedCoupons.length?cachedCoupons.map(card).join(""):'<div class="card coupon-card">Henüz kayıtlı kupon yok.</div>';message("")}catch(e){if(g===generation)message("Veri alınamadı: "+e.message)}finally{busy=false;updateCount()}}
$("login-form").addEventListener("submit",async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;message("");try{const a=await request("/auth/v1/token?grant_type=password",{email:$("email").value.trim(),password:$("password").value});generation++;saveAuth(a);$("password").value="";show();await refresh()}catch(err){message("Giriş başarısız: "+err.message)}finally{b.disabled=false}});
$("signout").addEventListener("click",async()=>{const token=session?.access_token;generation++;setSession(null);show();message("");if(token)try{await request("/auth/v1/logout?scope=local",{},token)}catch(e){message("Yerel oturum kapatıldı; sunucu çıkışı doğrulanamadı.")}});
$("coupon-date").addEventListener("change",updateLeagues);$("coupon-league").addEventListener("change",updateCount);
$("coupon-form").addEventListener("submit",async e=>{e.preventDefault();if(busy||!session)return;busy=true;updateCount();const g=generation;let saved=false;try{await rpc("football_create_coupon_filtered",{p_day:$("coupon-date").value,p_league:$("coupon-league").value||null,p_choices:selected()});saved=true}catch(err){if(g===generation)message("Kupon oluşturulamadı: "+err.message)}finally{busy=false;updateCount()}if(saved&&g===generation){await refresh();message("Kupon PostgreSQL'e kaydedildi.")}});
for(const el of checks())el.addEventListener("change",refresh);
$("choices-all").addEventListener("click",()=>{for(const el of checks())el.checked=true;refresh()});
$("choices-none").addEventListener("click",()=>{for(const el of checks())el.checked=false;refresh()});
$("coupon-list").addEventListener("click",async e=>{const sort=e.target.closest(".coupon-sort");if(sort){const article=sort.closest("[data-coupon-id]"),id=article?.dataset.couponId,record=cachedCoupons.find(c=>c.id===id);if(!record)return;const key=sort.dataset.key,direction=sort.dataset.dir;if(!columns.some(([k])=>k===key)||!["asc","desc"].includes(direction))return;couponSort.set(id,{key,direction});const wrap=article.querySelector(".table-wrap"),scroll=wrap?.scrollLeft||0;article.outerHTML=card(record);const next=[...$("coupon-list").querySelectorAll("[data-coupon-id]")].find(el=>el.dataset.couponId===id);if(next){next.querySelector(".table-wrap").scrollLeft=scroll;next.querySelector('.coupon-sort[data-key="'+key+'"][data-dir="'+direction+'"]')?.focus({preventScroll:true})}updateCount();return}const b=e.target.closest(".coupon-delete");if(!b||busy||!session)return;if(!confirm("Bu kupon ve tahmin detayları kalıcı olarak silinsin mi?"))return;const g=generation;busy=true;updateCount();let deleted=false;try{deleted=await rpc("football_delete_coupon",{p_coupon_id:b.dataset.id});if(!deleted)throw new Error("Kupon bulunamadı veya silme yetkin yok.")}catch(err){if(g===generation)message("Kupon silinemedi: "+err.message)}finally{busy=false;updateCount()}if(deleted&&g===generation){await refresh();if(g===generation)message("Kupon silindi.")}});
$("refresh-coupons").addEventListener("click",refresh);show();if(session)refresh();setInterval(()=>{if(!document.hidden)refresh()},60000);
})();