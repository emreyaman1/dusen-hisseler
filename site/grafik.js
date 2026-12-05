"use strict";

/* ---------- incelenebilir fiyat grafiği ---------- */
/* el, para, yuzde, renk, getir, durum, DONEMLER, DONEM_CUMLE uygulama.js'tedir. */

const GUN_MS = 86400000;
const BOLGE = { tr: "Europe/Istanbul", us: "America/New_York" };
const GERIYE = { "1h": [0, 7], "1a": [1, 0], "3a": [3, 0], "1y": [12, 0], "2y": [24, 0], "3y": [36, 0] }; // [ay, gün]
const SVG = "http://www.w3.org/2000/svg";

const grafikDosyalari = new Map(); // "tr:THYAO" -> { surum, soz, veri }

function grafikDosyasi(piyasa, kod, surum) {
  const anahtar = `${piyasa}:${kod}`;
  const eski = grafikDosyalari.get(anahtar);
  if (eski?.surum === surum) return eski.soz;
  const kayit = { surum, veri: eski?.veri };
  kayit.soz = getir(`veri/grafik/${piyasa}/h_${encodeURIComponent(kod)}.json?s=${encodeURIComponent(surum)}`);
  kayit.soz.then((v) => { kayit.veri = v; }, () => {
    if (grafikDosyalari.get(anahtar) === kayit) grafikDosyalari.delete(anahtar);
  });
  grafikDosyalari.set(anahtar, kayit);
  return kayit.soz;
}

/* "2026-12-04" -> 1970'ten bu yana gün numarası */
const gunNo = (iso) => Math.round(Date.parse(iso) / GUN_MS);

/* Dönemin başladığı gün; ay sonu taşmaz (31 Mayıs − 3 ay = 28 Şubat). */
function donemBasi(islemGunu, donem) {
  const t = new Date(`${islemGunu}T00:00:00Z`);
  const [ay, gun] = GERIYE[donem];
  if (ay) {
    const ayinGunu = t.getUTCDate();
    t.setUTCMonth(t.getUTCMonth() - ay);
    if (t.getUTCDate() !== ayinGunu) t.setUTCDate(0);
  }
  t.setUTCDate(t.getUTCDate() - gun);
  return t.getTime() / GUN_MS;
}

/* Gün içi çizginin ucuna listedeki son fiyatı koyar. */
function sonFiyatla(liste, hisse, veri) {
  const son = liste[liste.length - 1];
  if (Math.abs(son.fiyat / hisse.fiyat - 1) > 1e-4) liste.push({ an: Date.parse(veri.son_islem), fiyat: hisse.fiyat, saatli: true, son: true });
  else liste[liste.length - 1] = { ...son, son: true };
  return liste;
}

/* Seçilen dönemin noktaları. `yeni`: hisse dönem başında henüz işlem görmüyordu. */
function donemNoktalari(dosya, hisse, veri, donem) {
  const gunluk = dosya.g.map((g, i) => ({ gun: g, an: g * GUN_MS, fiyat: dosya.k[i] }));
  const gunIci = dosya.i.map(([t, fiyat]) => ({ an: t * 1000, fiyat, saatli: true }));
  if (donem === "1g") {
    const bugun = gunIci.slice(dosya.b);
    const degisim = hisse.degisim["1g"];
    if (!bugun.length || degisim === null) return { liste: [] };
    const onceki = { an: bugun[0].an, fiyat: hisse.fiyat / (1 + degisim / 100), onceki: true };
    return { liste: sonFiyatla([onceki, ...bugun], hisse, veri) };
  }
  const bas = donemBasi(veri.islem_gunu, donem);
  let ilk = -1; // dönem başında ya da ondan önceki son kapanış
  while (ilk + 1 < gunluk.length && gunluk[ilk + 1].gun <= bas) ilk += 1;
  if (donem === "1h" && gunIci.length) {
    return { liste: sonFiyatla([...(ilk >= 0 ? [gunluk[ilk]] : []), ...gunIci], hisse, veri) };
  }
  if (!gunluk.length) return { liste: [] };
  const sonGun = gunNo(veri.islem_gunu);
  const liste = gunluk.slice(Math.max(ilk, 0)).filter((n) => n.gun < sonGun);
  // Saklanan geçmiş birkaç gün eskiyse aradaki kapanışlar gün içi fiyatlardan tamamlanır.
  const sonKayitli = liste.length ? liste[liste.length - 1].gun : bas;
  const gunBicimi = new Intl.DateTimeFormat("en-CA", { timeZone: BOLGE[veri.piyasa] });
  const eksik = new Map();
  for (const n of gunIci) {
    const g = gunNo(gunBicimi.format(n.an));
    if (g > sonKayitli && g < sonGun) eksik.set(g, { gun: g, an: g * GUN_MS, fiyat: n.fiyat });
  }
  liste.push(...eksik.values(), { an: sonGun * GUN_MS, fiyat: hisse.fiyat, son: true });
  return { liste, yeni: ilk < 0 };
}

/* Günlük noktaların tarihi saat dilimine göre kaymasın diye UTC okunur. */
function zamanYaz(nokta, secenek) {
  return new Date(nokta.an).toLocaleString("tr-TR", nokta.saatli || nokta.onceki ? secenek : { ...secenek, timeZone: "UTC" });
}

function noktaAdi(nokta, donem) {
  if (nokta.onceki) return "Önceki kapanış";
  const gun = { day: "numeric", month: "short" };
  const saat = { hour: "2-digit", minute: "2-digit" };
  const secenek = !nokta.saatli ? { ...gun, year: "numeric" } : donem === "1g" ? saat : { ...gun, weekday: "short", ...saat };
  return `${zamanYaz(nokta, secenek)}${nokta.son ? " (son)" : ""}`;
}

function eksenAdi(nokta, donem) {
  if (nokta.onceki) return "Önceki kapanış";
  if (donem === "1g") return zamanYaz(nokta, { hour: "2-digit", minute: "2-digit" });
  return zamanYaz(nokta, ["1h", "1a", "3a"].includes(donem) ? { day: "numeric", month: "short" } : { month: "short", year: "numeric" });
}

function cizimOgesi(etiket, ozellikler) {
  const dugum = document.createElementNS(SVG, etiket);
  for (const [ad, deger] of Object.entries(ozellikler)) dugum.setAttribute(ad, deger);
  return dugum;
}

/* Bir grafik: üstte okuma satırı, ortada çizgi, altta tarihler.
   `buyuk` olanda fiyat kılavuzları ve ara tarihler de gösterilir. */
function grafikBileseni(buyuk, veriGelince = () => {}) {
  const ne = el("span");
  const kac = el("b");
  const alan = el("div", { class: "grafik-alan", tabindex: "0", role: "img" });
  const eksen = el("div", { class: "grafik-eksen" });
  const kok = el("div", { class: buyuk ? "grafik buyuk-grafik" : "grafik" },
    el("div", { class: "grafik-okuma" }, ne, kac), alan, eksen);
  let secili = null; // { liste, yeni, hisse, veri, donem }
  let bekleyen = "Grafik yükleniyor…";
  let imlec = null;  // incelenen noktanın sırası
  let cizim = null;  // fareyle inceleme için ölçüler
  let istek = 0;

  function oku() {
    if (!cizim) return;
    const { liste, yeni, hisse, veri, donem } = secili;
    const { x, y, cizgi, nokta } = cizim;
    const n = liste[imlec ?? liste.length - 1];
    const degisim = (n.fiyat / liste[0].fiyat - 1) * 100;
    for (const oge of [cizgi, nokta]) oge.setAttribute("visibility", imlec === null ? "hidden" : "visible");
    if (imlec === null) {
      ne.textContent = `${yeni ? "İlk işlem gününden beri" : DONEM_CUMLE[donem]}${hisse.supheli.includes(donem) ? " · veri şüpheli" : ""}`;
    } else {
      cizgi.setAttribute("x1", x(imlec));
      cizgi.setAttribute("x2", x(imlec));
      nokta.setAttribute("cx", x(imlec));
      nokta.setAttribute("cy", y(n.fiyat));
      ne.textContent = `${noktaAdi(n, donem)} · ${para(n.fiyat, veri.para)}`;
    }
    kac.textContent = yuzde(degisim);
    kac.className = renk(degisim);
  }

  function ciz() {
    cizim = null;
    alan.replaceChildren();
    eksen.replaceChildren();
    if (!secili || secili.liste.length < 2) {
      ne.textContent = "";
      kac.textContent = "";
      alan.setAttribute("aria-label", bekleyen);
      alan.append(el("p", { class: "grafik-bos" }, bekleyen));
      return;
    }
    const { liste, veri, donem } = secili;
    const ilk = liste[0].fiyat, son = liste[liste.length - 1].fiyat;
    alan.setAttribute("aria-label", `${DONEMLER[donem]} fiyat grafiği: ${para(ilk, veri.para)} düzeyinden ${para(son, veri.para)} düzeyine. Ok tuşlarıyla incelenir.`);
    const en = alan.clientWidth, boy = alan.clientHeight;
    if (!en || !boy) return; // henüz ekranda değil; boyut belli olunca yeniden çizilir
    const [sol, sag, ust, alt] = [5, buyuk ? 78 : 5, 6, 6];
    const fiyatlar = liste.map((n) => n.fiyat);
    const enAz = Math.min(...fiyatlar), enCok = Math.max(...fiyatlar);
    const x = (i) => sol + (i / (liste.length - 1)) * (en - sol - sag);
    const y = (v) => (enCok === enAz ? boy / 2 : ust + ((enCok - v) / (enCok - enAz)) * (boy - ust - alt));
    const svg = cizimOgesi("svg", { viewBox: `0 0 ${en} ${boy}`, class: son < ilk ? "iner" : "cikar", "aria-hidden": "true" });
    if (buyuk && enCok > enAz) {
      for (let k = 0; k <= 3; k += 1) {
        const v = enAz + ((enCok - enAz) * k) / 3;
        const yazi = cizimOgesi("text", { x: en - sag + 8, y: y(v) + 4 });
        yazi.textContent = para(v, veri.para);
        svg.append(cizimOgesi("line", { class: "kilavuz", x1: sol, x2: en - sag, y1: y(v), y2: y(v) }), yazi);
      }
    }
    const cizgi = cizimOgesi("line", { class: "imlec", y1: 0, y2: boy });
    const nokta = cizimOgesi("circle", { r: 4.5 });
    svg.append(
      cizimOgesi("line", { class: "baslangic", x1: sol, x2: en - sag, y1: y(ilk), y2: y(ilk) }),
      cizimOgesi("polyline", { class: "cizgi", points: fiyatlar.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ") }),
      cizgi, nokta);
    alan.append(svg);
    const adet = Math.min(buyuk ? (en < 500 ? 3 : 5) : 2, liste.length);
    eksen.append(...Array.from({ length: adet }, (_, k) => {
      const i = Math.round((k * (liste.length - 1)) / (adet - 1));
      return el("span", {}, eksenAdi(liste[i], donem));
    }));
    cizim = { x, y, cizgi, nokta, sol, genislik: en - sol - sag };
    oku();
  }

  function sec(i) {
    if (!cizim) return;
    imlec = i === null ? null : Math.min(secili.liste.length - 1, Math.max(0, i));
    oku();
  }

  function fareyle(olay) {
    if (!cizim) return;
    const kutu = alan.getBoundingClientRect();
    sec(Math.round(((olay.clientX - kutu.left - cizim.sol) / cizim.genislik) * (secili.liste.length - 1)));
  }

  alan.addEventListener("pointermove", fareyle);
  alan.addEventListener("pointerdown", fareyle);
  // Parmak kaldırıldığında okunan değer ekranda kalır; fare ayrılınca silinir.
  alan.addEventListener("pointerleave", (olay) => { if (olay.pointerType === "mouse") sec(null); });
  alan.addEventListener("blur", () => sec(null));
  alan.addEventListener("keydown", (olay) => {
    if (!cizim) return;
    const simdi = imlec ?? secili.liste.length - 1;
    const hedef = { ArrowLeft: simdi - 1, ArrowRight: simdi + 1, Home: 0, End: secili.liste.length - 1 }[olay.key];
    if (hedef === undefined) return;
    olay.preventDefault();
    sec(hedef);
  });
  new ResizeObserver(() => { imlec = null; ciz(); }).observe(alan);

  function goster(hisse, veri, donem) {
    const no = ++istek;
    const kur = (dosya) => {
      secili = { ...donemNoktalari(dosya, hisse, veri, donem), hisse, veri, donem };
      bekleyen = "Bu dönem için grafik verisi yok.";
      imlec = null;
      ciz();
      veriGelince(secili);
    };
    const eldeki = grafikDosyalari.get(`${veri.piyasa}:${hisse.kod}`)?.veri;
    if (eldeki) kur(eldeki); // liste yenilenirken grafik boş kalmasın
    else {
      secili = null;
      bekleyen = "Grafik yükleniyor…";
      ciz();
      veriGelince(null);
    }
    grafikDosyasi(veri.piyasa, hisse.kod, veri.olusturma).then(
      (dosya) => { if (no === istek && dosya !== eldeki) kur(dosya); },
      () => {
        if (no !== istek || eldeki) return;
        bekleyen = "Grafik verisi alınamadı.";
        ciz();
      });
  }

  return { kok, goster };
}

/* Yedi dönemin düğmeleri; her birinde o dönemin değişimi yazar. */
function donemDugmeleri(sec) {
  const kok = el("div", { class: "donem-seridi", role: "group", "aria-label": "Grafik dönemi" });
  return {
    kok,
    goster(hisse, secili) {
      const odakta = kok.contains(document.activeElement) ? document.activeElement.dataset.donem : null;
      kok.replaceChildren(...Object.entries(DONEMLER).map(([d, ad]) => {
        const supheli = hisse.supheli.includes(d);
        return el("button", { type: "button", "data-donem": d, "aria-pressed": String(d === secili), onclick: () => sec(d), title: supheli ? "Bu dönemin verisi şüpheli" : null },
          el("span", {}, ad),
          el("b", { class: supheli ? "soluk" : renk(hisse.degisim[d]) }, supheli ? "şüpheli" : yuzde(hisse.degisim[d])));
      }));
      if (odakta) kok.querySelector(`[data-donem="${odakta}"]`)?.focus();
    },
  };
}

/* Kartta ve tablonun açılan satırında: grafik, dönem düğmeleri, büyütme düğmesi. */
function hisseGrafigi(hisse, veri) {
  const anahtar = `${veri.piyasa}:${hisse.kod}`;
  const donem = () => durum.grafikDonemi[anahtar] || durum.donem;
  const grafik = grafikBileseni(false);
  const dugmeler = donemDugmeleri((d) => { durum.grafikDonemi[anahtar] = d; guncelle(); });
  function guncelle() {
    dugmeler.goster(hisse, donem());
    grafik.goster(hisse, veri, donem());
  }
  guncelle();
  return el("div", { class: "hisse-grafigi" }, grafik.kok, dugmeler.kok,
    el("button", { type: "button", class: "buyut", onclick: () => buyukAc(veri.piyasa, hisse.kod, donem()) }, "Grafiği büyüt ⤢"));
}

/* ---------- büyük grafik penceresi ---------- */

let buyuk = null; // { piyasa, kod, donem }
let buyukGrafik, buyukDugmeler;

function buyukOzet(secili) {
  const liste = secili?.liste;
  if (!liste || liste.length < 2) { $("buyuk-ozet").replaceChildren(); return; }
  const { veri, donem } = secili;
  const enAz = liste.reduce((a, b) => (b.fiyat < a.fiyat ? b : a));
  const enCok = liste.reduce((a, b) => (b.fiyat > a.fiyat ? b : a));
  const satir = (ad, n) => el("div", {},
    el("dt", {}, ad), el("dd", {}, para(n.fiyat, veri.para)), el("dd", { class: "soluk" }, noktaAdi(n, donem)));
  $("buyuk-ozet").replaceChildren(
    satir("Dönem başı", liste[0]), satir("Son fiyat", liste[liste.length - 1]),
    satir("En yüksek", enCok), satir("En düşük", enAz));
}

function buyukGuncelle() {
  if (!buyuk) return;
  const veri = durum.veri[buyuk.piyasa];
  const hisse = veri?.hisseler?.find((h) => h.kod === buyuk.kod);
  if (!hisse) return;
  $("buyuk-baslik").textContent = `${hisse.kod} · ${para(hisse.fiyat, veri.para)}`;
  $("buyuk-sirket").textContent = hisse.ad;
  buyukDugmeler.goster(hisse, buyuk.donem);
  buyukGrafik.goster(hisse, veri, buyuk.donem);
}

function buyukAc(piyasa, kod, donem) {
  buyuk = { piyasa, kod, donem };
  $("buyuk").showModal();
  buyukGuncelle();
}

function buyukKur() {
  buyukGrafik = grafikBileseni(true, buyukOzet);
  buyukDugmeler = donemDugmeleri((d) => { buyuk.donem = d; buyukGuncelle(); });
  $("buyuk-alan").append(buyukDugmeler.kok, buyukGrafik.kok);
  $("buyuk-kapat").addEventListener("click", () => $("buyuk").close());
  // Pencerenin dışındaki karartıya tıklamak da kapatır.
  $("buyuk").addEventListener("click", (olay) => { if (olay.target === $("buyuk")) $("buyuk").close(); });
  $("buyuk").addEventListener("close", () => { buyuk = null; });
}
