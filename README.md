# Düşen Hisseler

Borsa İstanbul ve ABD borsalarında **en çok düşen hisseleri** 1 gün, 1 hafta, 1 ay, 3 ay,
1 yıl, 2 yıl ve 3 yıl bazında gösteren bir internet sitesi. Her hissenin yanında
**Google Gemini'nin "neden düşmüş olabilir?" görüşü** ve dayandığı haber bağlantıları bulunur.

> **Yatırım tavsiyesi değildir.** Site al ya da sat demez. Karar ve sorumluluk kullanıcınındır.

## Veriler ne kadar güncel

| Ne | Ne sıklıkla | Not |
|---|---|---|
| Fiyatlar | Sayfa açıkken dakikada bir | Borsa İstanbul verisi kaynağında yaklaşık 15 dakika gecikmelidir |
| Yapay zekâ görüşü | Bakılan hisseler için 2 saatte bir | Fiyat 3 puan daha düşerse daha erken |
| Geçmiş fiyatlar (3 yıl) | Günde bir | GitHub'daki zamanlanmış iş yeniler |

Kimse sayfaya bakmazken fiyat ve görüş istenmez; ücretsiz Gemini kotası boşa harcanmaz.
Gecikmesiz borsa verisi ücretlidir ve dağıtım lisansı gerektirir; bu projede yoktur.

## Siteyi internette yayına almak (Render, ücretsiz)

Gerekenler: bu GitHub hesabı ve bir [Google AI Studio](https://aistudio.google.com/apikey) anahtarı.

1. [render.com](https://render.com) adresinde **GitHub ile** hesap açın.
2. Sağ üstten **New → Blueprint** seçin, GitHub'a erişim izni verip `dusen-hisseler`
   deposunu bağlayın.
3. Render iki değer sorar:
   - `borsa_API_KEY`: Gemini anahtarınız.
   - `SITE_SIFRESI`: siteyi açarken sorulacak parola. **Uzun bir parola yazmanız önerilir**
     (aşağıdaki "Herkese açık yayınlamadan önce" bölümüne bakın). Kullanıcı adı olarak
     herhangi bir şey yazılabilir.
4. **Apply** deyin. Birkaç dakika sonra Render size `https://….onrender.com` adresi verir.

Ücretsiz planda site 15 dakika kimse bakmazsa uykuya geçer; sonraki ilk açılış yaklaşık
1 dakika sürer ve görüşler yeniden hazırlanır. Hiç uyumaması için Render'ın ücretli planı
gerekir. Güncel koşullar: [Render ücretsiz plan](https://render.com/docs/free). Render kayıt
sırasında kart isteyebilir.

### Herkese açık yayınlamadan önce

Borsa İstanbul verisini herkese açık yayınlamak, gecikmeli olsa bile
[veri dağıtım lisansı](https://borsaistanbul.com/veriler/veri-yayini) gerektirebilir;
Yahoo'nun kullanım koşulları da verinin yeniden yayınlanmasını kısıtlar. Herkese hisse yorumu
sunmanın sermaye piyasası mevzuatı açısından durumunu bir uzmana danışın. Siteyi yalnız kendiniz
için kullanacaksanız `SITE_SIFRESI` tanımlayın.

## Sitede neler var

- Borsa İstanbul / ABD seçimi ve yedi dönem
- Seçilen dönemde en çok düşen 20 hisse ve o döneme uyan küçük fiyat çizgisi
- Yapay zekâ görüşü: özet, olası nedenler, güven düzeyi, kaynak haberler; yıllık dönemlerde
  ayrıca uzun dönem açıklaması (eski haber başlıklarına dayanır)
- Endeks ve sektörle karşılaştırma
- Hisse arama, sektör ve şirket büyüklüğü süzgeçleri
- İstenen hisse için **Görüşü yenile** düğmesi

## Bilinmesi gereken sınırlar

- **Yahoo verisi resmî değildir.** Eksik ya da hatalı olabilir, erişim bir gün kapanabilir.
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

## Hangi hisseler izlenir

- **Borsa İstanbul:** günlük ortalama işlem tutarı 10 milyon TL'nin üstündeki hisseler.
- **ABD:** piyasa değeri 10 milyar doların üstündeki şirketler (NYSE, Nasdaq).

## Ayarlar

`ayarlar.json`: liste uzunluğu, fiyat yenileme sıklığı, hisse eleme eşikleri, görüşün geçerlilik
süresi, istek sınırları, kullanılacak Gemini modelleri.

## Geliştirme

Bilgisayarda denemek için (Python 3.11+). Anahtar `borsa_API_KEY` ortam değişkeninden okunur;
hiçbir dosyaya yazılmaz.

```powershell
pip install -r requirements.txt
```

```powershell
python sunucu.py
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
sunucu.py           internet sitesi (waitress)
site/               ekranda görünen sayfa
render.yaml         Render kurulum tarifi
```
