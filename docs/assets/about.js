(async function () {
"use strict";
const asset = document.currentScript.src;
const models = {
 "adaptive-football-v6":{
  label:"Adaptive Football Model V6",
  description:"Lig ortalamalarına doğru Bayesçi daraltma, Dixon–Coles skor dağılımı ve rakip gücüyle düzeltilen Elo dereceleri kullanır. İlk ve ikinci yarının karşılıklı gol olasılıkları için kalibre edilmiş LightGBM, CatBoost ve Dixon–Coles adayları zaman sıralı testte karşılaştırılır. Geçmiş korner, şut, isabetli şut, xG ve topa sahip olma verisi varsa özelliklere eklenir."
 },
 "history-scoped-half-ml-v5":{
  label:"Adaptive Football Model V5",
  description:"V4 maç skoru tahminlerine ek olarak iki yarının karşılıklı gol olasılığını ağaç modeli ve sinir ağıyla tahmin eder. Geçmiş yarı skorlarını, formu ve mevcut baskı istatistiklerini kullanır."
 },
 "history-scoped-poisson-v4":{
  label:"Poisson V4",
  description:"API-Football fikstür ve skor geçmişini kullanır. Takımların aynı sezon ve organizasyondaki son maçlarından Poisson ile maç sonucu, gol aralığı ve karşılıklı gol olasılıkları hesaplar."
 },
 "history-tiered-season-poisson-v3":{
  label:"Kademeli Poisson V3",
  description:"Son 10 maç için önce aynı organizasyonun iç ve dış saha sonuçlarına bakar. Örneklem yetersizse saha filtresini, ardından organizasyon filtresini genişletir."
 },
 "history-venue-season-poisson-v2":{
  label:"Saha ve sezon bazlı Poisson V2",
  description:"Aynı sezon ve organizasyondaki son 10 iç veya dış saha maçını sayarak gol ve sonuç olasılıkları üretir."
 },
 "history-weighted-poisson-v1":{
  label:"Geçmişe dayalı Poisson V1",
  description:"Piyasa oranlarından ayrı olarak doğrulanmış son maçları ve saha performansını kullanır. Yakın maçlara daha fazla ağırlık verir."
 },
 "iddaa-implied-poisson-v1":{
  label:"İddaa + Poisson V1",
  description:"İddaa oranlarından marjı çıkararak piyasa olasılıklarını hesaplar. Eksik yarı marketlerinde Poisson yaklaşımını kullanır."
 }
};
const format = new Intl.DateTimeFormat('tr-TR', {
 timeZone:'Europe/Istanbul', dateStyle:'medium', timeStyle:'short'
});
const get = async name => {
 const response = await fetch(new URL('../data/'+name, asset),{cache:'no-store'});
 if(!response.ok) throw new Error('Veri yüklenemedi');
 return response.json();
};
const el = (type, text) => {
 const node = document.createElement(type);
 if(text) node.textContent = text;
 return node;
};
const details = document.getElementById('about-model-details');
for (const model of Object.values(models)) {
 const article = el('article');
 article.className = 'card';
 article.append(el('h3', model.label), el('p', model.description));
 details.append(article);
}
const historyRoot = document.getElementById('about-model-history');
const current = document.getElementById('about-current-model');
const currentDescription = document.getElementById('about-current-description');
const [history, bulletin] = await Promise.allSettled([get('model-history.json'), get('site.json')]);
const feed = bulletin.status==='fulfilled'?bulletin.value:null;
const archive = history.status==='fulfilled'?history.value:[];
const dynamic = Array.isArray(feed?.model_transitions)?feed.model_transitions:[];
const transitions = new Map();
for (const transition of [...archive,...dynamic]) {
 const timestamp = Date.parse(transition.activated_at);
 if (typeof transition.model!=='string'||!Number.isFinite(timestamp))continue;
 transitions.set(transition.model+'|'+timestamp,transition);
}
const ordered = [...transitions.values()].sort((a,b)=>Date.parse(b.activated_at)-Date.parse(a.activated_at));
const list = ordered.map(item => {
 const li = el('li');
 const time=el('time',format.format(new Date(item.activated_at)));
 time.dateTime=item.activated_at;
 li.append(time,el('strong',models[item.model]?.label||item.model));
 if (/^[a-f0-9]{40}$/.test(item.commit||'')) {
  const link=el('a','Yayın kaydı');
  link.href='https://github.com/gurkanustaa/gusta777/commit/'+item.commit;
  li.append(link);
 }
 return li;
});
historyRoot.replaceChildren(...(list.length?list:[el('li','Geçiş kayıtları yüklenemedi.')]));
if (feed?.model) {
 current.textContent=models[feed.model]?.label||feed.model;
 const active=ordered.find(item=>item.model===feed.model);
 if (active) currentDescription.textContent='Geçiş '+format.format(new Date(active.activated_at))+' (TSİ)';
} else {
 current.textContent='Aktif sürüm bilgisi yüklenemedi.';
}
})();
