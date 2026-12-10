(() => {
"use strict";
const BASE="https://wegygsyourlsrkymwxlv.supabase.co", KEY="sb_publishable_stZVg1mXS6evmKg66C9hrQ_6JpOpoNK";
const modelVersion=document.getElementById("active-model-version");
if(modelVersion){
 const names={"adaptive-football-v6":"Adaptive Football Model V6","history-scoped-half-ml-v5":"Adaptive Football Model V5","history-scoped-poisson-v4":"Poisson V4"};
 fetch(new URL("../data/site.json",document.currentScript.src),{cache:"no-store"})
  .then(response=>{if(!response.ok)throw Error();return response.json()})
  .then(data=>{modelVersion.textContent=names[data.model]||data.model||"Model sürümü bilinmiyor"})
  .catch(()=>{modelVersion.textContent="Model sürümü yüklenemedi"});
}
const STORAGE="football-coupon-session-v1", $=id=>document.getElementById(id);
const listeners=new Set();
let session=null,epoch=0,refreshing=null,working=false;
function readSession(){
 try{const s=JSON.parse(sessionStorage.getItem(STORAGE)||"null");return s&&typeof s.access_token==="string"&&typeof s.refresh_token==="string"&&Number.isFinite(Number(s.expires_at))?s:null}catch(e){return null}
}
session=readSession();
function displayName(){return String(session?.name||session?.email?.split("@")[0]||"Kullanıcı").trim()||"Kullanıcı"}
function note(t=""){ $("header-auth-message").textContent=t; }
function render(){
 const signed=!!session;
 $("header-user-name").textContent=signed?displayName():"Giriş Yap";
 $("header-user-name").title=signed?session.email||displayName():"Giriş Yap";
 $("header-account-name").textContent=signed?displayName():"";
 $("header-account-email").textContent=signed?session.email||"":"";
 $("header-login-form").hidden=signed;
 $("header-signed-in").hidden=!signed;
 $("header-login-submit").disabled=working;
 $("header-signout").disabled=working;
 $("header-account").classList.toggle("is-signed-in",signed);
}
function store(s){
 session=s;
 try{if(s)sessionStorage.setItem(STORAGE,JSON.stringify(s));else sessionStorage.removeItem(STORAGE)}catch(e){}
 render();
}
function notify(){for(const fn of listeners)try{fn(!!session)}catch(e){console.error("Auth listener failed")}}
function changeSession(s){epoch++;store(s);notify()}
function authSession(a,previous){
 if(!a||typeof a.access_token!=="string"||typeof a.refresh_token!=="string")throw new Error("Geçersiz oturum yanıtı");
 const u=a.user||{},meta=u.user_metadata||{};
 const candidate=meta.full_name||meta.display_name||meta.name;
 return {access_token:a.access_token,refresh_token:a.refresh_token,expires_at:Number(a.expires_at)||Math.floor(Date.now()/1000)+(Number(a.expires_in)||3600),email:u.email||previous?.email||"",name:typeof candidate==="string"&&candidate.trim()?candidate.trim().slice(0,100):previous?.name||""};
}
async function request(path,body,token){
 const headers={apikey:KEY,"Content-Type":"application/json"};
 if(token)headers.Authorization="Bearer "+token;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  const r=await fetch(BASE+path,{method:"POST",headers,body:JSON.stringify(body||{}),signal:controller.signal});
  const raw=await r.text();let data;try{data=JSON.parse(raw)}catch(e){data=null}
  if(!r.ok){const err=new Error(data?.message||data?.msg||("HTTP "+r.status));err.status=r.status;throw err}
  return data;
 }finally{clearTimeout(timer)}
}
async function access(){
 if(!session)throw new Error("Giriş yapmalısın.");
 if(Number(session.expires_at)>Date.now()/1000+60)return session.access_token;
 if(refreshing&&refreshing.epoch===epoch)return refreshing.promise;
 const g=epoch,old=session;
 const promise=request("/auth/v1/token?grant_type=refresh_token",{refresh_token:old.refresh_token}).then(a=>{
  if(g!==epoch||!session)throw new Error("Oturum değişti.");
  store(authSession(a,old));return session.access_token;
 }).catch(e=>{
  if(g===epoch&&[400,401,403].includes(e.status)){changeSession(null);note("Oturum süresi doldu. Yeniden giriş yap.")}
  throw e;
 }).finally(()=>{if(refreshing?.promise===promise)refreshing=null});
 refreshing={epoch:g,promise};return promise;
}
async function rpc(name,args={}){
 const g=epoch,token=await access();
 if(g!==epoch||!session)throw new Error("Oturum değişti.");
 try{
  const result=await request("/rest/v1/rpc/"+name,args,token);
  if(g!==epoch)throw new Error("Oturum değişti.");
  return result;
 }catch(e){
  if(e.status===401&&g===epoch&&session?.access_token===token){changeSession(null);note("Oturum süresi doldu. Yeniden giriş yap.")}
  throw e;
 }
}
const details=$("header-account");
$("header-login-form").addEventListener("submit",async e=>{
 e.preventDefault();if(working||session)return;
 working=true;render();note("");
 try{
  const a=await request("/auth/v1/token?grant_type=password",{email:$("header-email").value.trim(),password:$("header-password").value});
  $("header-password").value="";
  changeSession(authSession(a,null));details.open=false;
 }catch(err){note("Giriş başarısız. E-posta ve şifreni kontrol et.")}
 finally{working=false;render()}
});
$("header-signout").addEventListener("click",async()=>{
 if(working||!session)return;
 working=true;render();note("");
 let token=null,failed=false;
 try{token=await access()}catch(e){failed=true}
 // Clear local credentials and private coupon data before any logout response.
 changeSession(null);
 try{if(token)await request("/auth/v1/logout?scope=local",{},token)}catch(e){failed=true}
 finally{working=false;render();if(failed){note("Bu tarayıcıdaki oturum kapatıldı; sunucu çıkışı doğrulanamadı.");details.open=true}else{details.open=false;note("")}}
});
document.addEventListener("click",e=>{if(details.open&&!details.contains(e.target))details.open=false});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&details.open){details.open=false;details.querySelector("summary").focus()}});
window.FootballAuth=Object.freeze({signedIn:()=>!!session,rpc,subscribe:fn=>{listeners.add(fn);return()=>listeners.delete(fn)},open:()=>{details.open=true;details.querySelector("summary").focus()}});
render();
function maintain(){if(session)access().catch(()=>{})}
window.addEventListener("pageshow",e=>{if(e.persisted){const stored=readSession();if(stored?.access_token!==session?.access_token)changeSession(stored);maintain()}});
document.addEventListener("visibilitychange",()=>{if(!document.hidden)maintain()});
setInterval(maintain,60000);maintain();
})();