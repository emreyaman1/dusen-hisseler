# Düşen Hisseler

**Site:** <https://emreyaman1.github.io/dusen-hisseler/>

Borsa İstanbul ve ABD borsalarında **en çok düşen hisseleri** 1 gün, 1 hafta, 1 ay, 3 ay,
1 yıl, 2 yıl ve 3 yıl bazında gösteren bir internet sitesi. Amaç, çok düşmüş hisseler arasında
almayı düşünmeye değer olanları ayırmaya yardım etmek: her hissenin yanında **Google Gemini'nin
10 üzerinden alım puanı**, puanın gerekçesi, artıları ve riskleri, düşüşün olası nedeni, şirket
rakamları ve kaynak haber bağlantıları bulunur. Site bütünüyle GitHub'da çalışır; bir
bilgisayarın açık kalması gerekmez.

> **Yatırım tavsiyesi değildir.** Puan, bir yapay zekânın haber başlıklarına ve birkaç şirket
> rakamına bakarak verdiği, sınanmamış bir değerlendirmedir. Karar ve sorumluluk kullanıcınındır.

## Alım puanı nasıl veriliyor

Puan "bu fiyattan almayı düşünmek ne kadar mantıklı?" sorusunun cevabıdır.

| Puan | Anlamı |
|---|---|
| 8–10 | Düşüş büyük ölçüde geçici ya da piyasa kaynaklı görünüyor, rakamlar güçlü, ciddi olumsuz haber yok |
| 6–7 | Rakamlar sağlam, düşüş abartılı olabilir, ama önemli soru işaretleri var |
| 5 | Artılar ve riskler dengeli ya da veri yetersiz |
| 3–4 | Riskler belirgin biçimde ağır basıyor |
| 0–2 | Düşüşü haklı gösteren ağır ve süren bir sorun var |

- **Gemini'ye gönderilen:** dönem değişimleri, endeks ve sektör karşılaştırması, şirketle ilgili
  son bir ayın ve daha eski haber başlıkları, piyasa genelinden güncel başlıklar ve şirketin
  temel rakamları (F/K, PD/DD, kârlılık, borç, nakit, analist hedefi gibi). Aynı rakamlar sayfada
  gösterilir.
- **Frenler:** şirket rakamı alınamamışsa puan en çok 5'tir (haber de yoksa 4); artı gerekçesi
  yazılamayan hisseye 7 ve üstü verilmez.
- **Model sırası:** önce Gemini 4 Hydrogen (denenen anahtarla ücretsiz kullanılabilen en yetenekli
  model, uzun düşünme açık); yoğunsa ya da hakkı dolmuşsa Gemini 3.8 Flash, sonra Flash Lite. Her
  görüşün üstünde hangi modelin yazdığı görünür. Daha büyük modeller (Pro, Neon, Carbon) bu
  anahtarın ücretsiz katmanında kapalıdır.
- **İnternette arama yapamaz.** Gemini'nin kendi web araması ücretli olduğundan kullanılmıyor.
- **Hangi hisseler puanlanır:** her dönemin en çok düşen 20 hissesi ile en büyük 100 şirket içinde
  1 ayda, 3 ayda ve 1 yılda en çok düşen 10'ar hisse. Sırayla puanlanır; sırası gelmeyen hissede
  "puan yok" yazar.

## Veriler ne kadar güncel

| Ne | Ne sıklıkla | Not |
|---|---|---|
| Düşenler listesi | Hafta içi borsa saatlerinde yaklaşık 10 dakikada, diğer zamanlarda saatte bir | GitHub zamanlanmış işleri geciktirebilir ya da atlayabilir; Borsa İstanbul fiyatı ayrıca yaklaşık 15 dakika gecikmelidir |
| Yapay zekâ puanı ve görüşü | Yaklaşık 2 saatte bir yenilenmeye çalışılır | En zeki modelin hakkı dolmuşken onun görüşü 24 saate kadar korunur |
| Şirket rakamları | En çok günde bir | Yahoo Finance |
| Geçmiş fiyatlar (3 yıl) | Günde bir | |

Gerçek anlık borsa verisi ücretlidir ve yayınlamak için lisans gerektirir; bu projede yoktur.

## Yapay zekâ görüşünü açmak

Gemini anahtarı depoda tutulmaz; GitHub'ın gizli kasasına (secret) bir kez eklenir:

1. Depoda **Settings → Secrets and variables → Actions → New repository secret**
2. **Name:** `borsa_API_KEY`, **Secret:** [Google AI Studio](https://aistudio.google.com/apikey) anahtarınız
3. **Actions → Siteyi güncelle ve yayınla → Run workflow** (ya da bir sonraki zamanlanmış çalışmayı bekleyin)

Anahtar `borsa_API_KEY` ortam değişkeninde duran bir Windows bilgisayarında, 1 ve 2. adımın yerine:

```powershell
gh secret set borsa_API_KEY --repo emreyaman1/dusen-hisseler --body ([Environment]::GetEnvironmentVariable('borsa_API_KEY','User'))
```

Anahtar eklenmeden de site çalışır; yalnız görüşler görünmez.

## Sitede neler var

- Borsa İstanbul / ABD seçimi ve yedi dönem
- İki sıralama: **en çok düşen** ya da **en yüksek puan**
- Kart ya da tablo görünümü; tabloda dönem ve puan sütunlarına basıp sıralama; ilk 20, 50 ya da 100
- Her hissede puan ve gerekçesi (7 ve üstünde "Neden alınabilir?" ve "Yine de dikkat" açık gelir),
  "Neden düştü?", şirket rakamları, kaynak haberler, endeks ve sektörle karşılaştırma
- Hisse arama, sektör ve şirket büyüklüğü süzgeçleri

## Bilinmesi gereken sınırlar

- **Puan sınanmamıştır.** Yüksek puan alan hisselerin sonradan yükseldiği ölçülmedi.
- **Yahoo verisi resmî değildir.** Fiyatlar ve şirket rakamları eksik ya da hatalı olabilir, erişim
  bir gün kapanabilir. Bilanço para birimi fiyatınkinden farklıysa F/K ve PD/DD gösterilmez.
- **Yatırım danışmanlığı mevzuatı.** Herkese açık bir sitede hisselere alım puanı yayımlamak,
  izinsiz yatırım danışmanlığı (Sermaye Piyasası Kanunu m. 109) tartışmasına yol açabilir.
  Sorumluluk reddi yazısı bu riski ortadan kaldırmayabilir. Siteyi başkalarıyla paylaşmadan önce
  bir hukukçuya danışın.
- **Yayın hakları.** Borsa İstanbul verisini herkese açık yayınlamak, gecikmeli olsa bile
  [veri dağıtım lisansı](https://borsaistanbul.com/veriler/veri-yayini) gerektirebilir; Yahoo'nun
  kullanım koşulları da verinin yeniden yayınlanmasını kısıtlar. Gerekirse depo gizlenir ya da
  **Settings → Pages** bölümünden site kapatılır.
- **Uzun dönem değişimleri enflasyondan arındırılmamıştır** (TL ya da dolar). Bölünme ve
  temettü hesaba katılır. Listede yalnızca bugün işlem gören şirketler vardır.
- **Bedelsiz ve bölünme.** Borsa İstanbul'da günlük %10 sınırını aşan sıçramalar ile geçmişe
  yansıtılmamış bölünmeler "şüpheli" sayılıp sıralamadan çıkarılır. Her durumu yakalayamayabilir.
- **Görüşler yanılabilir.** Gemini yalnızca haber *başlıklarını* görür, haberin içini okumaz.
  Yıllar süren bir düşüşü birkaç başlıkla açıklamak özellikle zayıftır. KAP / SEC
  açıklamalarını okuyun.
- **Gemini kotası sınırlıdır.** Site kendine saatte 30, günde 300 istek sınırı koyar (her istek
  en çok 12 hisse). Google'ın ücretsiz hakkı bundan düşük olabilir; en yetenekli modelin günlük
  hakkı bilinmiyor. Ücretsiz katmanda gönderilen içerik Google ürünlerini geliştirmek için
  kullanılabilir; gönderilen yalnızca herkese açık fiyat, şirket ve haber bilgisidir.
- **Zamanlanmış işler durabilir.** GitHub, 60 gün hiç hareket olmayan herkese açık depolarda
  zamanlanmış işleri kapatır; **Actions** sekmesinden yeniden açılır.

## Hangi hisseler izlenir

- **Borsa İstanbul:** günlük ortalama işlem tutarı 10 milyon TL'nin üstündeki hisseler.
- **ABD:** piyasa değeri 10 milyar doların üstündeki şirketler (NYSE, Nasdaq).

## Nasıl çalışır

| GitHub işi | Ne yapar |
|---|---|
| Siteyi güncelle ve yayınla | Fiyatları çeker, sıradaki görüşleri alır, siteyi GitHub Pages'e koyar |
| Geçmiş fiyatları yenile | Günde bir 3 yıllık geçmişten `veri/` klasörünü günceller |
| Testler | Kod her değiştiğinde otomatik denetim |

Görüşler ve istek sayacı bir çalışmadan diğerine GitHub önbelleğinde taşınır.

## Ayarlar

`ayarlar.json`: liste uzunluğu, tur başına Gemini isteği, hisse eleme eşikleri, görüşün
geçerlilik süresi, istek sınırları, kullanılacak Gemini modelleri ve düşünme düzeyi.

## Geliştirme

Bilgisayarda denemek için (Python 3.11+). Anahtar `borsa_API_KEY` ortam değişkeninden okunur;
hiçbir dosyaya yazılmaz.

```powershell
pip install -r requirements.txt
```

```powershell
python -m borsa.yayin
```

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory yayin
```

```powershell
python -m unittest discover -s tests -t .
```

```
borsa/piyasalar.py  Yahoo'dan hisse listesi ve fiyatlar
borsa/referans.py   3 yıllık geçmişten dönem başı fiyatları (veri/ klasörü)
borsa/hesap.py      dönem değişimleri, sıralama, şüpheli veri
borsa/haberler.py   haber başlıkları (Google Haberler)
borsa/temel.py      şirket rakamları (Yahoo)
borsa/gemini.py     yapay zekâ puanı ve görüşü
borsa/uret.py       hepsini birleştirir
borsa/yayin.py      sitenin hazır dosyalarını üretir
site/               ekranda görünen sayfa
```
