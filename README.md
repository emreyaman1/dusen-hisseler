# Düşen Hisseler

Borsa İstanbul ve ABD borsalarında **en çok düşen hisseleri** 1 gün, 1 hafta, 1 ay ve 3 ay
bazında gösterir. Her hissenin yanında **Google Gemini'nin "neden düşmüş olabilir?" görüşü**
ve dayandığı haber bağlantıları bulunur.

> **Yatırım tavsiyesi değildir.** Program al ya da sat demez. Karar ve sorumluluk kullanıcınındır.

## Bilgisayarda çalıştırmak (Windows)

1. [Python](https://www.python.org/downloads/) 3.11 ya da yenisi kurulu olmalı.
2. Bu sayfada **Code → Download ZIP** ile projeyi indirip bir klasöre çıkarın.
3. Klasördeki **`BASLAT.bat`** dosyasına çift tıklayın.

Tarayıcıda `http://127.0.0.1:8765` açılır. İlk açılışta kurulum ve veri indirme birkaç dakika
sürer. Fiyatlar 5 dakikada bir tazelenir; siyah pencere açık kaldığı sürece program çalışır.

### Gemini anahtarı

Program anahtarı `borsa_API_KEY` ortam değişkeninden okur (yedek ad: `GEMINI_API_KEY`).
Anahtar hiçbir dosyaya yazılmaz. Henüz tanımlı değilse
[Google AI Studio](https://aistudio.google.com/apikey)'dan ücretsiz anahtar alıp PowerShell'de:

```powershell
setx borsa_API_KEY "ANAHTARINIZ"
```

Anahtar yoksa fiyat listeleri yine çalışır, yalnızca görüşler boş kalır.

## Sayfada neler var

- Borsa İstanbul / ABD seçimi ve 1 gün, 1 hafta, 1 ay, 3 ay sekmeleri
- Seçilen dönemde en çok düşen 20 hisse, son 3 ayın küçük fiyat çizgisi
- Her hisse için yapay zekâ görüşü: özet, olası nedenler, güven düzeyi, kaynak haberler
- Endeks ve sektörle karşılaştırma
- Hisse arama, sektör ve şirket büyüklüğü süzgeçleri
- **Gemini'ye sor / Görüşü yenile** düğmesi (yalnız bilgisayarda çalışırken)

## Nasıl çalışır

| Parça | Kaynak |
|---|---|
| Fiyatlar | Yahoo Finance (`yfinance` kütüphanesi) |
| Haber başlıkları | Google Haberler (RSS) |
| Görüş | Google Gemini API; fiyat verisi ve başlıklar gönderilir |

Hangi hisseler izlenir:

- **Borsa İstanbul:** günlük ortalama işlem tutarı 10 milyon TL'nin üstündeki hisseler.
- **ABD:** piyasa değeri 10 milyar doların üstündeki şirketler (NYSE, Nasdaq).

## Bilinmesi gereken sınırlar

- **Tam anlık değildir.** Fiyatlar Yahoo'dan yaklaşık 15–20 dakika gecikmeli gelir.
- **Yahoo verisi resmî değildir.** Eksik ya da hatalı olabilir, erişim bir gün kapanabilir.
- **Bedelsiz ve bölünme.** Borsa İstanbul'da günlük %10 sınırını aşan sıçramalar ile
  geçmişe yansıtılmamış bölünmeler "şüpheli" sayılıp sıralamadan çıkarılır. Her durumu
  yakalayamayabilir.
- **Görüşler yanılabilir.** Gemini yalnızca haber *başlıklarını* görür, haberin içini okumaz.
  "Güven: yüksek" bile doğruluk garantisi değildir; kaynak haberi ve KAP / SEC açıklamalarını okuyun.
- **Ücretsiz Gemini kotası sınırlıdır.** Görüşler 10'arlı paketlerle istenir ve 12 saat saklanır.
  Kota dolarsa program bekleyip yeniden dener. Gemini'nin kendi Google araması ücretsiz
  anahtarda kapalı olduğu için haberleri program toplar.
- Ücretsiz katmanda gönderilen içeriği Google ürünlerini geliştirmek için kullanabilir.
  Programın gönderdiği yalnızca herkese açık fiyat ve haber bilgisidir.

## İnternette yayınlamak (isteğe bağlı, varsayılan olarak kapalı)

GitHub Pages ile site bir internet adresinden açılabilir. **Önce şunu düşünün:** Borsa İstanbul
verisini herkese açık yayınlamak, gecikmeli olsa bile
[veri dağıtım lisansı](https://borsaistanbul.com/veriler/veri-yayini) gerektirebilir; Yahoo'nun
kullanım koşulları da verinin yeniden yayınlanmasını kısıtlar. Herkese hisse yorumu sunmanın
sermaye piyasası mevzuatı açısından durumunu da bir uzmana danışın. Kişisel kullanım için
bilgisayarda çalıştırmak yeterlidir.

Yayınlamaya karar verirseniz:

1. Repo'yu herkese açık yapın (ücretsiz hesapta Pages bunu ister).
2. **Settings → Pages → Source:** `GitHub Actions`.
3. Anahtarı repo sırrı olarak ekleyin:
   ```powershell
   gh secret set BORSA_API_KEY --repo emreyaman1/dusen-hisseler --body ([Environment]::GetEnvironmentVariable('borsa_API_KEY','User'))
   ```
4. **Settings → Secrets and variables → Actions → Variables:** `SITE_YAYINI` = `acik`.
5. **Actions → Siteyi güncelle ve yayınla → Run workflow.**

Yayındaki site hafta içi borsa saatlerinde yaklaşık 30 dakikada bir güncellenir
(GitHub zamanlanmış işleri geciktirebilir). "Gemini'ye sor" düğmesi yayındaki sitede yoktur.

## Ayarlar

`ayarlar.json` dosyasından değiştirilir: liste uzunluğu, yenileme sıklığı, hisse eleme
eşikleri, kullanılacak Gemini modelleri.

## Geliştirme

```powershell
pip install -r requirements.txt
```

```powershell
python -m unittest discover -s tests -t .
```

```
borsa/piyasalar.py  Yahoo'dan hisse listesi ve fiyatlar
borsa/hesap.py      dönem değişimleri, sıralama, şüpheli veri
borsa/haberler.py   haber başlıkları
borsa/gemini.py     yapay zekâ görüşü
borsa/uret.py       hepsini birleştirip site/data/ dosyalarını üretir
sunucu.py           bilgisayarda çalışan site
site/               ekranda görünen sayfa
```
