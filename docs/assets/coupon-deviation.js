(() => {
"use strict";
const auth = window.FootballAuth;
const root = document.getElementById("coupon-deviation");
if (!root || !auth) return;

const esc = value => String(value ?? "").replace(/[&<>"']/g, char =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[char]);
const percent = Intl.NumberFormat("tr-TR", {style:"percent", maximumFractionDigits:1});
const delta = Intl.NumberFormat("tr-TR", {maximumFractionDigits:1, signDisplay:"exceptZero"});
const markets = {result:"Maç sonucu", over_2_5:"2,5 gol", first_half_btts:"İY KG",
                 second_half_btts:"2Y KG", btts:"MS KG", total_goals:"Toplam gol"};
let epoch = 0;

function render(coupons) {
  const failures = coupons.filter(c => Array.isArray(c.details) &&
    !c.details.some(d => d.state === "pending") && c.details.some(d => d.state === "wrong"));
  if (!failures.length) {
    root.textContent = "En az bir yanlış seçimi olan sonuçlanmış kupon bulunamadı.";
    return;
  }
  const groups = new Map();
  for (const coupon of failures) {
    for (const leg of coupon.details) {
      if (!["correct", "wrong"].includes(leg.state) || leg.probability == null || leg.probability === "") continue;
      const probability = Number(leg.probability);
      if (!Number.isFinite(probability) || probability < 0 || probability > 1) continue;
      const item = groups.get(leg.market) || {n:0, expected:0, wrong:0};
      item.n++;
      item.expected += 1 - probability;
      item.wrong += Number(leg.state === "wrong");
      groups.set(leg.market, item);
    }
  }
  if (!groups.size) {
    root.textContent = "Başarısız kuponlarda kayıtlı olasılığa sahip seçim bulunamadı.";
    return;
  }
  const rows = [...groups].sort((a, b) =>
    (b[1].wrong - b[1].expected) / b[1].n - (a[1].wrong - a[1].expected) / a[1].n);
  root.innerHTML = '<p>'+failures.length+' sonuçlanmış başarısız kupon. Sapma, gerçekleşen yanlış oranı ile kaydedilen olasılıklardan beklenen yanlış oranının farkıdır.</p>'+
    '<div class="table-wrap"><table><thead><tr><th>Tahmin</th><th>Seçim</th><th>Yanlış seçim</th><th>Beklenen yanlış</th><th>Gerçekleşen yanlış</th><th>Sapma</th></tr></thead><tbody>'+
    rows.map(([market, {n, expected, wrong}]) =>
      '<tr><th scope="row">'+esc(markets[market] || market)+'</th><td>'+n+'</td><td>'+wrong+'</td><td>'+
      percent.format(expected/n)+'</td><td>'+percent.format(wrong/n)+'</td><td>'+
      delta.format(100*(wrong-expected)/n)+' yp</td></tr>').join('')+
    '</tbody></table></div><p class="muted">Hesap yalnızca hesabınıza ait başarısız kuponlardaki doğrulanmış seçimleri kapsar. Aynı maç birden fazla kuponda yer alabilir.</p>';
}

async function load() {
  const generation = ++epoch;
  if (!auth.signedIn()) {
    root.textContent = "Kupon sapmalarınızı görmek için giriş yapın.";
    return;
  }
  root.textContent = "Kuponlar yükleniyor…";
  try {
    const coupons = await auth.rpc("football_list_coupons");
    if (generation === epoch) render(Array.isArray(coupons) ? coupons : []);
  } catch {
    if (generation === epoch) root.textContent = "Kupon verisi yüklenemedi.";
  }
}

auth.subscribe(load);
load();
})();
