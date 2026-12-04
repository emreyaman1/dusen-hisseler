# Düşen Hisseler

**Site:** <https://emreyaman1.github.io/dusen-hisseler/>

Borsa İstanbul ve ABD borsalarında **en çok düşen hisseleri** 1 gün, 1 hafta, 1 ay, 3 ay,
1 yıl, 2 yıl ve 3 yıl bazında gösteren bir internet sitesi. Her hissenin yanında
**Google Gemini'nin "neden düşmüş olabilir?" görüşü** ve dayandığı haber bağlantıları bulunur.
Site bütünüyle GitHub'da çalışır; bir bilgisayarın açık kalması gerekmez.

> **Yatırım tavsiyesi değildir.** Site al ya da sat demez. Karar ve sorumluluk kullanıcınındır.

## Veriler ne kadar güncel

| Ne | Ne sıklıkla | Not |
|---|---|---|
| Üstteki TradingView penceresi (günün düşenleri) | Kendiliğinden | Borsa İstanbul yaklaşık 15 dakika gecikmelidir; içerik TradingView'indir |
| Aşağıdaki düşenler listesi | Hafta içi borsa saatlerinde yaklaşık 10 dakikada, diğer zamanlarda saatte bir | GitHub zamanlanmış işleri geciktirebilir ya da atlayabilir |
| Yapay zekâ görüşü | Listelerdeki hisseler için yaklaşık 2 saatte bir denenir | Kota ya da Gemini yoğunluğu geciktirebilir |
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
- Günün düşenleri için TradingView penceresi
- Seçilen dönemde en çok düşen 20 hisse ve o döneme uyan küçük fiyat çizgisi
- Yapay zekâ görüşü: özet, olası nedenler, güven düzeyi, kaynak haberler; yıllık dönemlerde
  ayrıca uzun dönem açıklaması (eski haber başlıklarına dayanır)
- Endeks ve sektörle karşılaştırma
- Hisse arama, sektör ve şirket büyüklüğü süzgeçleri

## Bilinmesi gereken sınırlar

- **Yahoo verisi resmî değildir.** Eksik ya da hatalı olabilir, erişim bir gün kapanabilir.
- **Yayın hakları.** Borsa İstanbul verisini herkese açık yayınlamak, gecikmeli olsa bile
  [veri dağıtım lisansı](https://borsaistanbul.com/veriler/veri-yayini) gerektirebilir; Yahoo'nun
  kullanım koşulları da verinin yeniden yayınlanmasını kısıtlar. Herkese hisse yorumu sunmanın
  sermaye piyasası mevzuatı açısından durumunu bir uzmana danışın. Gerekirse depo gizlenir ya da
  **Settings → Pages** bölümünden site kapatılır.
- **Uzun dönem değişimleri enflasyondan arındırılmamıştır** (TL ya da dolar). Bölünme ve
  temettü hesaba katılır. Listede yalnızca bugün işlem gören şirketler vardır.
- **Bedelsiz ve bölünme.** Borsa İstanbul'da günlük %10 sınırını aşan sıçramalar ile geçmişe
  yansıtılmamış bölünmeler "şüpheli" sayılıp sıralamadan çıkarılır. Her durumu yakalayamayabilir.
- **Görüşler yanılabilir.** Gemini yalnızca haber *başlıklarını* görür, haberin içini okumaz.
  Yıllar süren bir düşüşü birkaç başlıkla açıklamak özellikle zayıftır. KAP / SEC
  açıklamalarını okuyun.
- **Gemini kotası sınırlıdır.** Site kendine saatte 30, günde 300 istek sınırı koyar (her istek
  en çok 10 hisse). Gemini'nin ücretsiz katmanında gönderilen içerik Google ürünlerini
  geliştirmek için kullanılabilir; gönderilen yalnızca herkese açık fiyat ve haber bilgisidir.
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
geçerlilik süresi, istek sınırları, kullanılacak Gemini modelleri.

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
borsa/gemini.py     yapay zekâ görüşü
borsa/uret.py       hepsini birleştirir
borsa/yayin.py      sitenin hazır dosyalarını üretir
site/               ekranda görünen sayfa
```
