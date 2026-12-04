"use strict";

const DONEMLER = { "1g": "1 Gün", "1h": "1 Hafta", "1a": "1 Ay", "3a": "3 Ay" };
const DONEM_CUMLE = { "1g": "Son 1 günde", "1h": "Son 1 haftada", "1a": "Son 1 ayda", "3a": "Son 3 ayda" };
const DAYANAK = { haber: "Habere dayanıyor", piyasa: "Piyasa geneli", belirsiz: "Neden belirsiz" };
const GUVEN = { yuksek: "Güven: yüksek", orta: "Güven: orta", dusuk: "Güven: düşük" };

const durum = {
  piyasa: "tr", donem: "1g", sektor: "", boyut: "", arama: "",
  veri: {}, ham: {}, yerel: false, hatalar: {},
  acik: new Set(), soruluyor: new Set(), soruHatasi: new Map(),
};

const $ = (id) => document.getElementById(id);

/* Metinler her zaman textContent ile eklenir; haber ve yapay zekâ metni HTML sayılmaz. */
function el(etiket, ozellikler = {}, ...cocuklar) {
  const dugum = document.createElement(etiket);
  for (const [ad, deger] of Object.entries(ozellikler)) {
    if (ad.startsWith("on")) dugum.addEventListener(ad.slice(2), deger);
    else if (deger !== false && deger != null) dugum.setAttribute(ad, deger === true ? "" : deger);
  }
  dugum.append(...cocuklar.filter((c) => c !== null && c !== undefined && c !== false));
  return dugum;
}

const sayi = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function yuzde(deger) {
  if (deger === null || deger === undefined) return "–";
  const isaret = deger < 0 ? "−" : deger > 0 ? "+" : "";
  return `${isaret}%${sayi.format(Math.abs(deger))}`;
}

const renk = (deger) => (deger < 0 ? "dusus" : deger > 0 ? "yukselis" : "");

function para(deger, birim) {
  return new Intl.NumberFormat("tr-TR", { style: "currency", currency: birim }).format(deger);
}

function tarihSaat(iso) {
  return new Date(iso).toLocaleString("tr-TR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

function gecenSure(iso) {
  const dakika = Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000));
  if (dakika < 60) return `${dakika} dk önce`;
  if (dakika < 48 * 60) return `${Math.round(dakika / 60)} saat önce`;
  return `${Math.round(dakika / 1440)} gün önce`;
}

/* ---------- mini grafik ---------- */

function grafik(hisse, birim) {
  const d = hisse.grafik;
  if (!d || d.length < 2) return null;
  const NS = "http://www.w3.org/2000/svg";
  const [en, boy] = [130, 40];
  const enAz = Math.min(...d), enCok = Math.max(...d);
  const x = (i) => (i / (d.length - 1)) * en;
  const y = (v) => (enCok === enAz ? boy / 2 : boy - 3 - ((v - enAz) / (enCok - enAz)) * (boy - 6));
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${en} ${boy}`);
  svg.setAttribute("class", d[d.length - 1] < d[0] ? "iner" : "cikar");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Son 3 ayın fiyat çizgisi: ${para(d[0], birim)} düzeyinden ${para(d[d.length - 1], birim)} düzeyine`);
  const cizgi = document.createElementNS(NS, "polyline");
  cizgi.setAttribute("points", d.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" "));
  const nokta = document.createElementNS(NS, "circle");
  nokta.setAttribute("r", "4");
  nokta.setAttribute("visibility", "hidden");
  svg.append(cizgi, nokta);
  const yazi = el("small", {}, "son 3 ay");
  svg.addEventListener("pointermove", (olay) => {
    const kutu = svg.getBoundingClientRect();
    const i = Math.min(d.length - 1, Math.max(0, Math.round(((olay.clientX - kutu.left) / kutu.width) * (d.length - 1))));
    nokta.setAttribute("cx", x(i));
    nokta.setAttribute("cy", y(d[i]));
    nokta.setAttribute("visibility", "visible");
    yazi.textContent = para(d[i], birim);
  });
  svg.addEventListener("pointerleave", () => {
    nokta.setAttribute("visibility", "hidden");
    yazi.textContent = "son 3 ay";
  });
  return el("div", { class: "grafik" }, svg, yazi);
}

/* ---------- yapay zekâ görüşü ---------- */

function haberListesi(baslik, haberler) {
  if (!haberler || !haberler.length) return null;
  return el("div", {},
    el("h4", {}, baslik),
    el("ul", {}, ...haberler.map((n) => el("li", {},
      n.baglanti.startsWith("https://")
        ? el("a", { href: n.baglanti, target: "_blank", rel: "noopener noreferrer" }, n.baslik)
        : n.baslik,
      el("span", { class: "soluk" }, ` ${n.kaynak} · ${new Date(n.tarih).toLocaleDateString("tr-TR")}`),
    ))));
}

function sorDugmesi(kod, metin) {
  if (!durum.yerel) return null;
  const anahtar = `${durum.piyasa}:${kod}`;
  const bekliyor = durum.soruluyor.has(anahtar);
  return el("div", {},
    el("button", { type: "button", class: "sor", disabled: bekliyor, onclick: () => gorusIste(durum.piyasa, kod) },
      bekliyor ? "Gemini'ye soruluyor… (1–2 dakika sürebilir)" : metin),
    durum.soruHatasi.has(anahtar) ? el("div", { class: "hata" }, durum.soruHatasi.get(anahtar)) : null);
}

function gorusKutusu(hisse, veri) {
  const g = veri.gorusler[hisse.kod];
  const anahtar = `${veri.piyasa}:${hisse.kod}`;
  if (!g) {
    let neden = "Bu hisse için henüz yapay zekâ görüşü yok.";
    if (!veri.yz.anahtar_var) neden = "Gemini anahtarı tanımlı olmadığı için görüş alınamıyor.";
    else if (veri.listeler[durum.donem].includes(hisse.kod)) neden = "Yapay zekâ görüşü sırada; hazır olunca burada görünecek.";
    return el("div", { class: "gorus" },
      el("div", { class: "etiketler" }, el("span", { class: "etiket-baslik" }, "Yapay zekâ görüşü")),
      el("p", { class: "soluk" }, neden),
      sorDugmesi(hisse.kod, "Gemini'ye sor"));
  }
  const tipik = veri.sektor_ortancalari[hisse.sektor];
  const ayrinti = el("details", { open: durum.acik.has(anahtar) },
    el("summary", {}, "Ayrıntılar ve kaynak haberler"),
    g.nedenler.length ? el("div", {}, el("h4", {}, "Olası nedenler"), el("ul", {}, ...g.nedenler.map((n) => el("li", {}, n)))) : null,
    g.dikkat ? el("div", {}, el("h4", {}, "Karar vermeden önce bakın"), el("p", {}, g.dikkat)) : null,
    haberListesi("Görüşün dayandığı haberler", g.haberler),
    haberListesi("Diğer güncel başlıklar", g.diger_haberler),
    el("h4", {}, "Karşılaştırma"),
    el("p", { class: "soluk" },
      `${DONEM_CUMLE[durum.donem]} ${veri.endeks.ad}: ${yuzde(veri.endeks.degisim[durum.donem])}`,
      tipik && tipik[durum.donem] !== undefined ? ` · ${hisse.sektor} sektöründe tipik hisse: ${yuzde(tipik[durum.donem])}` : "",
      hisse.hacim_orani !== null ? ` · Bugünkü işlem adedi, günlük ortalamanın ${sayi.format(hisse.hacim_orani)} katı` : ""),
    sorDugmesi(hisse.kod, "Görüşü yenile"));
  ayrinti.addEventListener("toggle", () => durum.acik[ayrinti.open ? "add" : "delete"](anahtar));
  return el("div", { class: "gorus" },
    el("div", { class: "etiketler" },
      el("span", { class: "etiket-baslik" }, "Yapay zekâ görüşü"),
      el("span", { class: "etiket" }, DAYANAK[g.dayanak]),
      el("span", { class: "etiket" }, GUVEN[g.guven]),
      el("span", { class: "zaman", title: `${g.model} · ${tarihSaat(g.zaman)}` }, gecenSure(g.zaman))),
    el("p", {}, g.ozet),
    ayrinti);
}

function kart(hisse, sira, veri) {
  const deger = hisse.degisim[durum.donem];
  return el("li", { class: "kart" },
    el("div", { class: "hisse" },
      el("div", { class: "baslik-satiri" },
        el("span", { class: "sira" }, `${sira}.`),
        el("span", { class: "kod" }, hisse.kod),
        el("span", { class: "soluk" }, hisse.sektor)),
      el("div", { class: "sirket", title: hisse.ad }, hisse.ad),
      el("div", { class: "sayi-satiri" },
        el("div", {},
          el("span", { class: `degisim ${renk(deger)}` }, yuzde(deger)),
          el("span", { class: "fiyat" }, para(hisse.fiyat, veri.para))),
        grafik(hisse, veri.para)),
      el("div", { class: "donem-seridi" }, ...Object.entries(DONEMLER).map(([d, ad]) =>
        el("div", { class: d === durum.donem ? "secili" : "" },
          el("span", {}, ad),
          el("b", { class: hisse.supheli.includes(d) ? "soluk" : renk(hisse.degisim[d]), title: hisse.supheli.includes(d) ? "Bu dönemin verisi şüpheli" : null },
            hisse.supheli.includes(d) ? "şüpheli" : yuzde(hisse.degisim[d])))))),
    gorusKutusu(hisse, veri));
}

/* ---------- liste ---------- */

function gosterilecekler(veri) {
  const kodlar = new Map(veri.hisseler.map((h) => [h.kod, h]));
  const arama = durum.arama.trim().toLocaleUpperCase("tr-TR");
  if (arama) {
    const uyar = (metin) => metin.toLocaleUpperCase("tr-TR").includes(arama) || metin.toUpperCase().includes(durum.arama.trim().toUpperCase());
    const bulunan = veri.hisseler.filter((h) => uyar(h.kod) || uyar(h.ad) || uyar(h.kisa_ad));
    bulunan.sort((a, b) => Number(b.kod.toUpperCase() === arama) - Number(a.kod.toUpperCase() === arama));
    return bulunan.slice(0, veri.liste_uzunlugu);
  }
  if (!durum.sektor && !durum.boyut) return veri.listeler[durum.donem].map((k) => kodlar.get(k));
  let havuz = veri.hisseler; // şirket büyüklüğüne göre sıralı gelir
  if (durum.boyut) havuz = havuz.slice(0, Number(durum.boyut));
  return havuz
    .filter((h) => !durum.sektor || h.sektor === durum.sektor)
    .filter((h) => h.degisim[durum.donem] < 0 && !h.supheli.includes(durum.donem))
    .sort((a, b) => a.degisim[durum.donem] - b.degisim[durum.donem])
    .slice(0, veri.liste_uzunlugu);
}

function kutu(baslik, deger, sinif = "") {
  return el("div", { class: "kutu" }, el("span", {}, baslik), el("strong", { class: sinif }, deger));
}

function sektorSecenekleri(veri) {
  const sektorler = [...new Set(veri.hisseler.map((h) => h.sektor).filter(Boolean))].sort((a, b) => a.localeCompare(b, "tr"));
  if (durum.sektor && !sektorler.includes(durum.sektor)) durum.sektor = "";
  $("sektor").replaceChildren(el("option", { value: "" }, "Tüm sektörler"), ...sektorler.map((s) => el("option", { value: s }, s)));
  $("sektor").value = durum.sektor;
}

function uyarilar(veri) {
  const metinler = [];
  if (durum.hatalar[durum.piyasa]) metinler.push(durum.hatalar[durum.piyasa]);
  if (veri) {
    if (veri.yz.mesaj) metinler.push(veri.yz.mesaj);
    else if (veri.yz.anahtar_var && veri.yz.bekleyen > 0 && durum.yerel) metinler.push(`Yapay zekâ görüşleri hazırlanıyor: ${veri.yz.bekleyen} hisse sırada.`);
    const yas = (Date.now() - new Date(veri.olusturma)) / 3600000;
    if (yas > 2) metinler.push(`Dikkat: veriler ${gecenSure(veri.olusturma)} güncellendi, güncel olmayabilir.`);
  }
  $("uyari").hidden = !metinler.length;
  $("uyari").replaceChildren(...metinler.map((m) => el("div", {}, m)));
}

function ciz() {
  for (const [kimlik, secili] of [["piyasalar", durum.piyasa], ["donemler", durum.donem]]) {
    for (const dugme of $(kimlik).children) dugme.setAttribute("aria-pressed", String(dugme.dataset.deger === secili));
  }
  $("yenile").hidden = !durum.yerel;
  const veri = durum.veri[durum.piyasa];
  uyarilar(veri);
  if (!veri) {
    $("ozet").replaceChildren();
    $("supheli").hidden = true;
    $("liste").replaceChildren(el("li", { class: "bos" }, "Veriler hazırlanıyor… İlk açılışta bu 1–3 dakika sürebilir; sayfa kendiliğinden yenilenir."));
    return;
  }
  sektorSecenekleri(veri);
  const dusen = veri.hisseler.filter((h) => h.degisim[durum.donem] < 0).length;
  const olculen = veri.hisseler.filter((h) => h.degisim[durum.donem] !== null).length;
  const endeks = veri.endeks.degisim[durum.donem];
  $("ozet").replaceChildren(
    kutu(`${veri.endeks.ad} · ${DONEMLER[durum.donem]}`, yuzde(endeks), renk(endeks)),
    kutu("Düşen hisse sayısı", `${dusen} / ${olculen}`),
    kutu(`Son fiyat (yaklaşık ${veri.gecikme_dk} dk gecikmeli)`, tarihSaat(veri.son_islem)));
  const liste = gosterilecekler(veri);
  $("liste").replaceChildren(...(liste.length
    ? liste.map((h, i) => kart(h, i + 1, veri))
    : [el("li", { class: "bos" }, "Bu seçime uyan düşen hisse yok.")]));

  const supheli = veri.hisseler.filter((h) => h.supheli.includes(durum.donem));
  $("supheli").hidden = !supheli.length;
  $("supheli").replaceChildren(
    el("summary", {}, `${supheli.length} hisse, verisi şüpheli olduğu için sıralamaya alınmadı`),
    el("p", {}, "Fiyatta, borsanın izin verdiğinden büyük bir sıçrama var. Bu çoğunlukla bedelsiz sermaye artırımı ya da hisse bölünmesidir (hisse sayısı artar, fiyat aynı oranda düşer; gerçek kayıp değildir): " +
      supheli.map((h) => h.kod).join(", ")));
}

/* ---------- veri alma ---------- */

async function yukle() {
  if (durum.yerel) {
    try {
      durum.hatalar = (await (await fetch("api/durum", { cache: "no-store" })).json()).hatalar;
    } catch {
      durum.hatalar = { [durum.piyasa]: "Programa ulaşılamıyor. Siyah program penceresi açık mı?" };
    }
  }
  let degisti = false;
  for (const piyasa of ["tr", "us"]) {
    try {
      const cevap = await fetch(`data/${piyasa}.json?an=${Date.now()}`, { cache: "no-store" });
      if (!cevap.ok) continue;
      const ham = await cevap.text();
      if (ham !== durum.ham[piyasa]) {
        durum.veri[piyasa] = JSON.parse(ham);
        durum.ham[piyasa] = ham;
        degisti ||= piyasa === durum.piyasa;
      }
    } catch { /* bir sonraki denemede alınır */ }
  }
  const yaziyor = ["arama", "sektor", "boyut"].includes(document.activeElement?.id);
  if (degisti && !(yaziyor && document.activeElement.id !== "arama")) ciz();
  else uyarilar(durum.veri[durum.piyasa]);
}

async function gorusIste(piyasa, kod) {
  const anahtar = `${piyasa}:${kod}`;
  durum.soruluyor.add(anahtar);
  durum.soruHatasi.delete(anahtar);
  ciz();
  try {
    const cevap = await fetch("api/gorus", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dusen": "1" },
      body: JSON.stringify({ piyasa, kod }),
    });
    const govde = await cevap.json();
    if (!cevap.ok) throw new Error(govde.hata);
    durum.veri[piyasa].gorusler[kod] = govde.gorus;
  } catch (hata) {
    durum.soruHatasi.set(anahtar, hata.message || "Görüş alınamadı.");
  }
  durum.soruluyor.delete(anahtar);
  ciz();
}

async function basla() {
  for (const [kimlik, alan] of [["piyasalar", "piyasa"], ["donemler", "donem"]]) {
    $(kimlik).addEventListener("click", (olay) => {
      const deger = olay.target.dataset.deger;
      if (!deger) return;
      durum[alan] = deger;
      if (alan === "piyasa") durum.sektor = "";
      ciz();
    });
  }
  for (const alan of ["arama", "sektor", "boyut"]) {
    $(alan).addEventListener("input", (olay) => { durum[alan] = olay.target.value; ciz(); });
  }
  $("yenile").addEventListener("click", async () => {
    $("yenile").disabled = true;
    await fetch("api/yenile", { method: "POST", headers: { "X-Dusen": "1" } }).catch(() => {});
    setTimeout(() => { $("yenile").disabled = false; }, 20000);
  });
  // Program bu bilgisayarda çalışıyorsa "api/durum" cevap verir; yayınlanan sitede yoktur.
  if (["127.0.0.1", "localhost"].includes(location.hostname)) {
    try { durum.yerel = (await fetch("api/durum")).ok; } catch { durum.yerel = false; }
  }
  ciz();
  await yukle();
  ciz();
  const dongu = async () => {
    await yukle();
    setTimeout(dongu, durum.yerel ? 15000 : 120000);
  };
  setTimeout(dongu, 10000);
}

basla();
