"use strict";

const DONEMLER = { "1g": "1 Gün", "1h": "1 Hafta", "1a": "1 Ay", "3a": "3 Ay", "1y": "1 Yıl", "2y": "2 Yıl", "3y": "3 Yıl" };
const DONEM_CUMLE = {
  "1g": "Son 1 günde", "1h": "Son 1 haftada", "1a": "Son 1 ayda", "3a": "Son 3 ayda",
  "1y": "Son 1 yılda", "2y": "Son 2 yılda", "3y": "Son 3 yılda",
};
const UZUN = { "1y": 20, "2y": 40, "3y": 60 }; // uzun grafikte kullanılacak eski nokta sayısı
const DAYANAK = { haber: "Habere dayanıyor", piyasa: "Piyasa geneli", belirsiz: "Neden belirsiz" };
const GUVEN = { yuksek: "Güven: yüksek", orta: "Güven: orta", dusuk: "Güven: düşük" };
const KAPALI_DAKIKA = 45; // güncelleme sırasında son işlem bundan eskiyse borsa kapalı sayılır
// Liste borsa açıkken yaklaşık 10 dakikada, kapalıyken saatte bir güncellenir.
const GECIKTI_DAKIKA = { acik: 40, kapali: 180 };
const DENETIM_SANIYE = 60; // yeni güncelleme var mı diye bakma aralığı

const durum = {
  piyasa: "tr", donem: "1g", sektor: "", boyut: "", arama: "",
  veri: {}, imza: {}, grafik: {}, baglanti: "", cizilecek: false,
  acik: new Set(),
};

const $ = (id) => document.getElementById(id);

/* Metinler her zaman textContent ile eklenir; haber ve yapay zekâ metni HTML sayılmaz. */
function el(etiket, ozellikler = {}, ...cocuklar) {
  const dugum = document.createElement(etiket);
  for (const [ad, deger] of Object.entries(ozellikler)) {
    if (ad.startsWith("on")) dugum.addEventListener(ad.slice(2), deger);
    else if (deger !== false && deger != null) dugum.setAttribute(ad, deger === true ? "" : deger);
  }
  dugum.append(...cocuklar.filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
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
  const saniye = Math.max(0, Math.round((Date.now() - new Date(iso)) / 1000));
  if (saniye < 60) return `${saniye} sn önce`;
  if (saniye < 3600) return `${Math.round(saniye / 60)} dk önce`;
  if (saniye < 48 * 3600) return `${Math.round(saniye / 3600)} saat önce`;
  return `${Math.round(saniye / 86400)} gün önce`;
}

/* ---------- mini grafik ---------- */

function grafikVerisi(hisse, veri) {
  const g = durum.grafik[veri.piyasa];
  if (!g) return null;
  const adet = UZUN[durum.donem];
  if (!adet) {
    const eski = g.kisa[hisse.kod];
    return eski && { ad: "son 3 ay", noktalar: [...eski.map((v) => [v, ""]), [hisse.fiyat, ""]] };
  }
  const degerler = g.uzun[hisse.kod];
  if (!degerler) return null;
  const gunler = g.uzun_gunler.slice(-adet);
  const noktalar = degerler.slice(-adet)
    .map((v, i) => [v, new Date(gunler[i]).toLocaleDateString("tr-TR", { month: "short", year: "numeric" })])
    .filter(([v]) => v !== null);
  return { ad: `son ${DONEMLER[durum.donem].toLocaleLowerCase("tr-TR")}`, noktalar: [...noktalar, [hisse.fiyat, "şimdi"]] };
}

function grafik(hisse, veri) {
  const secim = grafikVerisi(hisse, veri);
  if (!secim || secim.noktalar.length < 2) return null;
  const d = secim.noktalar.map(([v]) => v);
  const NS = "http://www.w3.org/2000/svg";
  const [en, boy] = [130, 40];
  const enAz = Math.min(...d), enCok = Math.max(...d);
  const x = (i) => (i / (d.length - 1)) * en;
  const y = (v) => (enCok === enAz ? boy / 2 : boy - 3 - ((v - enAz) / (enCok - enAz)) * (boy - 6));
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${en} ${boy}`);
  svg.setAttribute("class", d[d.length - 1] < d[0] ? "iner" : "cikar");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Fiyat çizgisi, ${secim.ad}: ${para(d[0], veri.para)} düzeyinden ${para(d[d.length - 1], veri.para)} düzeyine`);
  const cizgi = document.createElementNS(NS, "polyline");
  cizgi.setAttribute("points", d.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" "));
  const nokta = document.createElementNS(NS, "circle");
  nokta.setAttribute("r", "4");
  nokta.setAttribute("visibility", "hidden");
  svg.append(cizgi, nokta);
  const yazi = el("small", {}, secim.ad);
  svg.addEventListener("pointermove", (olay) => {
    const kutu = svg.getBoundingClientRect();
    const i = Math.min(d.length - 1, Math.max(0, Math.round(((olay.clientX - kutu.left) / kutu.width) * (d.length - 1))));
    nokta.setAttribute("cx", x(i));
    nokta.setAttribute("cy", y(d[i]));
    nokta.setAttribute("visibility", "visible");
    const zaman = secim.noktalar[i][1];
    yazi.textContent = `${zaman ? `${zaman}: ` : ""}${para(d[i], veri.para)}`;
  });
  svg.addEventListener("pointerleave", () => {
    nokta.setAttribute("visibility", "hidden");
    yazi.textContent = secim.ad;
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

function bolum(baslik, ...icerik) {
  return el("div", {}, el("h4", {}, baslik), ...icerik);
}

const listede = (veri, kod) => Object.values(veri.listeler).some((liste) => liste.includes(kod));

function gorusKutusu(hisse, veri) {
  const g = veri.gorusler[hisse.kod];
  const anahtar = `${veri.piyasa}:${hisse.kod}`;
  if (!g) {
    const neden = !veri.yz.anahtar_var
      ? "Yapay zekâ görüşleri henüz açık değil."
      : listede(veri, hisse.kod)
        ? "Yapay zekâ görüşü sırada; sonraki güncellemelerde burada görünecek."
        : "Görüş yalnız düşenler listelerindeki hisseler için yazılır.";
    return el("div", { class: "gorus" },
      el("div", { class: "etiketler" }, el("span", { class: "etiket-baslik" }, "Yapay zekâ görüşü")),
      el("p", { class: "soluk" }, neden));
  }
  const uzunDonem = durum.donem in UZUN;
  const uzunAna = uzunDonem && Boolean(g.uzun_vade);
  const yenilenecek = veri.yz.anahtar_var && !veri.yz.mesaj && listede(veri, hisse.kod)
    && Date.now() - new Date(g.zaman) > veri.yz.gecerlilik_saat * 3600000;
  const tipik = veri.sektor_ortancalari[hisse.sektor];
  const ayrinti = el("details", { open: durum.acik.has(anahtar) },
    el("summary", {}, "Ayrıntılar ve kaynak haberler"),
    uzunAna ? bolum("Son haftalarda durum", el("p", {}, g.ozet), el("p", { class: "soluk" }, `${DAYANAK[g.dayanak]} · ${GUVEN[g.guven]}`)) : null,
    g.nedenler.length ? bolum("Son dönemdeki düşüşün olası nedenleri", el("ul", {}, ...g.nedenler.map((n) => el("li", {}, n)))) : null,
    !uzunDonem && g.uzun_vade ? bolum("Uzun dönem (1–3 yıl)", el("p", {}, g.uzun_vade)) : null,
    g.dikkat ? bolum("Karar vermeden önce bakın", el("p", {}, g.dikkat)) : null,
    haberListesi("Uzun dönem açıklamasının dayandığı başlıklar", g.uzun_haberler),
    haberListesi("Son dönem yorumunun dayandığı haberler", g.haberler),
    haberListesi("Diğer güncel başlıklar", g.diger_haberler),
    bolum("Karşılaştırma", el("p", { class: "soluk" },
      `${DONEM_CUMLE[durum.donem]} ${veri.endeks.ad}: ${yuzde(veri.endeks.degisim[durum.donem])}`,
      tipik && tipik[durum.donem] !== undefined ? ` · ${hisse.sektor} sektöründe tipik hisse: ${yuzde(tipik[durum.donem])}` : "",
      hisse.hacim_orani !== null ? ` · Son gün işlem adedi, günlük ortalamanın ${sayi.format(hisse.hacim_orani)} katı` : "")));
  ayrinti.addEventListener("toggle", () => durum.acik[ayrinti.open ? "add" : "delete"](anahtar));
  return el("div", { class: "gorus" },
    el("div", { class: "etiketler" },
      el("span", { class: "etiket-baslik" }, "Yapay zekâ görüşü"),
      el("span", { class: "etiket" }, uzunAna ? "Uzun dönem" : DAYANAK[g.dayanak]),
      el("span", { class: "etiket" }, GUVEN[uzunAna ? g.uzun_guven : g.guven]),
      el("span", { class: "zaman", title: `${g.model} · ${tarihSaat(g.zaman)}` },
        `${gecenSure(g.zaman)} yazıldı${yenilenecek ? " · yenilenecek" : ""}`)),
    uzunDonem && !uzunAna ? el("p", { class: "soluk" }, "Uzun dönem açıklaması yok; aşağıdaki yorum son 3 ayı anlatır.") : null,
    el("p", {}, uzunAna ? g.uzun_vade : g.ozet),
    ayrinti);
}

function kart(hisse, sira, veri) {
  const deger = hisse.degisim[durum.donem];
  const supheli = hisse.supheli.includes(durum.donem);
  return el("li", { class: "kart" },
    el("div", { class: "hisse" },
      el("div", { class: "baslik-satiri" },
        el("span", { class: "sira" }, `${sira}.`),
        el("span", { class: "kod" }, hisse.kod),
        el("span", { class: "soluk" }, hisse.sektor)),
      el("div", { class: "sirket", title: hisse.ad }, hisse.ad),
      el("div", { class: "sayi-satiri" },
        el("div", {},
          el("span", { class: `degisim ${supheli ? "soluk" : renk(deger)}` }, supheli ? "şüpheli" : yuzde(deger)),
          el("span", { class: "fiyat" }, para(hisse.fiyat, veri.para))),
        grafik(hisse, veri)),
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
  if (durum.sektor && sektorler.length && !sektorler.includes(durum.sektor)) durum.sektor = "";
  $("sektor").replaceChildren(el("option", { value: "" }, "Tüm sektörler"), ...sektorler.map((s) => el("option", { value: s }, s)));
  $("sektor").value = durum.sektor;
}

/* Listenin ne kadar taze olduğunu gösteren satır. */
function canli() {
  const veri = durum.veri[durum.piyasa];
  $("canli").hidden = !veri?.hazir;
  if (!veri?.hazir) return;
  const kapali = new Date(veri.olusturma) - new Date(veri.son_islem) > KAPALI_DAKIKA * 60000;
  const sinir = GECIKTI_DAKIKA[kapali ? "kapali" : "acik"] * 60000;
  const gecikti = Boolean(durum.baglanti || veri.hata) || Date.now() - new Date(veri.olusturma) > sinir;
  let metin = gecikti
    ? `Liste en son ${gecenSure(veri.olusturma)} güncellendi; yeni güncelleme gecikti.`
    : `Liste ${gecenSure(veri.olusturma)} güncellendi; sayfa kendiliğinden yenilenir.`;
  if (kapali) metin += " Borsa kapalı görünüyor; son işlem fiyatları gösteriliyor.";
  $("canli").className = gecikti ? "canli" : "canli acik";
  $("canli-metin").textContent = metin;
}

function uyarilar() {
  const veri = durum.veri[durum.piyasa];
  const metinler = [];
  if (durum.baglanti) metinler.push(durum.baglanti);
  if (veri?.hata) metinler.push(veri.hata);
  if (veri?.hazir) {
    if (!veri.gecmis_gunu) metinler.push("Geçmiş fiyatlar henüz hazır değil; haftalık, aylık ve yıllık listeler sonraki güncellemede dolacak.");
    if (veri.yz.anahtar_var) {
      if (veri.yz.mesaj) metinler.push(veri.yz.mesaj);
      else if (veri.yz.bekleyen > 0) metinler.push(`Yapay zekâ görüşleri hazırlanıyor: ${veri.yz.bekleyen} hisse sırada; her güncellemede bir kısmı eklenir.`);
    }
  }
  $("uyari").hidden = !metinler.length;
  $("uyari").replaceChildren(...metinler.map((m) => el("div", {}, m)));
}

/* ---------- TradingView penceresi ---------- */

// İçindeki veriyi TradingView getirir ve yeniler; bu sayfa o veriyi okuyamaz.
const PENCERE_PIYASA = { tr: "turkey", us: "america" };
const koyuTema = matchMedia("(prefers-color-scheme: dark)");

function pencere() {
  const yer = $("pencere-icerik");
  const tema = koyuTema.matches ? "dark" : "light";
  const imza = `${durum.piyasa}:${tema}`;
  if (!$("pencere").open || yer.dataset.imza === imza) return;
  yer.dataset.imza = imza;
  const betik = el("script", { src: "https://s3.tradingview.com/external-embedding/embed-widget-screener.js", async: true });
  betik.textContent = JSON.stringify({
    market: PENCERE_PIYASA[durum.piyasa], defaultScreen: "top_losers", defaultColumn: "overview",
    showToolbar: false, width: "100%", height: 420, colorTheme: tema, locale: "tr",
  });
  betik.addEventListener("error", () => {
    if (!betik.isConnected) return; // bu arada başka borsaya geçilmiş
    delete yer.dataset.imza;        // kutu yeniden açılınca bir daha denenir
    yer.replaceChildren(el("p", { class: "soluk" },
      "TradingView penceresi yüklenemedi (reklam engelleyici engelliyor olabilir). Aşağıdaki liste bundan etkilenmez."));
  });
  yer.replaceChildren(el("div", { class: "tradingview-widget-container" },
    el("div", { class: "tradingview-widget-container__widget" }), betik));
}

function ciz() {
  durum.cizilecek = false;
  for (const [kimlik, secili] of [["piyasalar", durum.piyasa], ["donemler", durum.donem]]) {
    for (const dugme of $(kimlik).children) dugme.setAttribute("aria-pressed", String(dugme.dataset.deger === secili));
  }
  $("donem-notu").hidden = !(durum.donem in UZUN);
  const veri = durum.veri[durum.piyasa];
  uyarilar();
  canli();
  if (!veri?.hazir) {
    $("ozet").replaceChildren();
    $("supheli").hidden = true;
    $("liste").replaceChildren(el("li", { class: "bos" }, "Veriler henüz hazır değil; sayfa kendiliğinden dolar."));
    return;
  }
  sektorSecenekleri(veri);
  const dusen = veri.hisseler.filter((h) => h.degisim[durum.donem] < 0).length;
  const olculen = veri.hisseler.filter((h) => h.degisim[durum.donem] !== null).length;
  const endeks = veri.endeks.degisim[durum.donem];
  $("ozet").replaceChildren(
    kutu(`${veri.endeks.ad} · ${DONEMLER[durum.donem]}`, yuzde(endeks), renk(endeks)),
    kutu("Düşen hisse sayısı", `${dusen} / ${olculen}`),
    kutu(`Son işlem (fiyat yaklaşık ${veri.gecikme_dk} dk gecikmeli)`, tarihSaat(veri.son_islem)));
  const liste = gosterilecekler(veri);
  const bos = !veri.gecmis_gunu && durum.donem !== "1g"
    ? "Bu dönem için geçmiş fiyatlar henüz hazırlanıyor."
    : "Bu seçime uyan düşen hisse yok.";
  $("liste").replaceChildren(...(liste.length
    ? liste.map((h, i) => kart(h, i + 1, veri))
    : [el("li", { class: "bos" }, bos)]));

  const supheli = veri.hisseler.filter((h) => h.supheli.includes(durum.donem));
  $("supheli").hidden = !supheli.length;
  $("supheli").replaceChildren(
    el("summary", {}, `${supheli.length} hisse, verisi şüpheli olduğu için sıralamaya alınmadı`),
    el("p", {}, "Fiyatta, borsanın izin verdiğinden büyük bir sıçrama var. Bu çoğunlukla bedelsiz sermaye artırımı ya da hisse bölünmesidir (hisse sayısı artar, fiyat aynı oranda düşer; gerçek kayıp değildir): " +
      supheli.map((h) => h.kod).join(", ")));
}

/* ---------- veri alma ---------- */

async function getir(yol) {
  const cevap = await fetch(yol, { cache: "no-cache" });
  if (!cevap.ok) throw new Error(String(cevap.status));
  return cevap.json();
}

async function yukle() {
  const piyasa = durum.piyasa;
  try {
    const veri = await getir(`veri/${piyasa}.json`);
    durum.baglanti = "";
    // Yalnız güncelleme saati değiştiyse liste yeniden çizilmez.
    const imza = JSON.stringify({ ...veri, olusturma: "" });
    if (imza !== durum.imza[piyasa]) durum.cizilecek = true;
    durum.imza[piyasa] = imza;
    durum.veri[piyasa] = veri;
    if (veri.hazir && veri.grafik_surumu && durum.grafik[piyasa]?.surum !== veri.grafik_surumu) {
      durum.grafik[piyasa] = await getir(`veri/grafik_${piyasa}.json?s=${encodeURIComponent(veri.grafik_surumu)}`);
      durum.cizilecek = true;
    }
  } catch {
    durum.baglanti = "Veriye şu an ulaşılamıyor; yeniden deneniyor.";
  }
  // Açık bir seçim kutusu yeniden çizilirse kapanır; o sırada beklenir.
  if (durum.cizilecek && !["sektor", "boyut"].includes(document.activeElement?.id)) ciz();
  else { uyarilar(); canli(); }
}

let zamanlayici, calisiyor = false, yineIste = false;

async function dongu() {
  if (calisiyor) { yineIste = true; return; }
  calisiyor = true;
  clearTimeout(zamanlayici);
  try {
    do {
      yineIste = false;
      if (!document.hidden) await yukle();
    } while (yineIste);
  } finally {
    calisiyor = false;
    // Veri alınamadıysa (zayıf bağlantı) bir dakika beklenmez.
    const acele = durum.baglanti || !durum.veri[durum.piyasa]?.hazir;
    zamanlayici = setTimeout(dongu, (acele ? 10 : DENETIM_SANIYE) * 1000);
  }
}

function basla() {
  for (const [kimlik, alan] of [["piyasalar", "piyasa"], ["donemler", "donem"]]) {
    $(kimlik).addEventListener("click", (olay) => {
      const deger = olay.target.dataset.deger;
      if (!deger) return;
      durum[alan] = deger;
      if (alan === "piyasa") durum.sektor = "";
      ciz();
      if (alan === "piyasa") { pencere(); dongu(); }
    });
  }
  for (const alan of ["arama", "sektor", "boyut"]) {
    $(alan).addEventListener("input", (olay) => { durum[alan] = olay.target.value; ciz(); });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) dongu(); });
  $("pencere").addEventListener("toggle", pencere);
  koyuTema.addEventListener("change", pencere);
  setInterval(canli, 15000);
  ciz();
  pencere();
  dongu();
}

basla();
