# Düşen Hisseler

**Site:** <https://emreyaman1.github.io/dusen-hisseler/>

Borsa İstanbul ve ABD borsalarında **en çok düşen hisseleri** 1 gün, 1 hafta, 1 ay, 3 ay,
1 yıl, 2 yıl ve 3 yıl bazında gösteren bir internet sitesi. Her hissenin yanında **Google
Gemini'nin "neden düşmüş olabilir?" açıklaması**, şirket rakamları ve dayanılan haber
bağlantıları bulunur. Site bütünüyle GitHub'da çalışır; bir bilgisayarın açık kalması gerekmez.

> **Yatırım tavsiyesi değildir.** Site al, sat ya da tut demez ve hisselere puan vermez.
> Karar ve sorumluluk kullanıcınındır.

## Yapay zekâ ne yapıyor, ne yapmıyor

- **Gemini'ye gönderilen:** dönem değişimleri, endeks ve sektör karşılaştırması, şirketle ilgili
  son bir ayın ve daha eski haber başlıkları, piyasa genelinden güncel başlıklar ve şirketin
  temel rakamları (F/K, PD/DD, kârlılık, borç, nakit gibi). Aynı rakamlar sayfada gösterilir.
- **Bilerek yapılmayan:** puan, "al/sat/tut", "ucuz/pahalı" değerlendirmesi, hedef fiyat. Analist
  hedef fiyatları ve al/sat ortalamaları da alınmaz.
- **Süzgeç:** hedef fiyat, al/sat tavsiyesi ya da analist notu taşıyan haber başlıkları modele
  verilmez ve sayfada gösterilmez; modelin yazdığı bu tür cümleler de silinir. Süzgeç sözcük
  kalıplarına dayanır, her ifadeyi yakalayamayabilir.
- **İnternette arama yapamaz.** Gemini'nin kendi web araması ücretli olduğundan kullanılmıyor.
- **Hangi hisseler açıklanır:** her dönemin en çok düşen 20 hissesi ile en büyük 100 şirket içinde
  1 ayda, 3 ayda ve 1 yılda en çok düşen 10'ar hisse.
- **İki aşama:** yayın işi hızlı modellerle (Gemini 3.8 Flash, hakkı dolunca Flash Lite) hemen
  yazar. Ayrı bir iş en zeki modele (Gemini 4 Hydrogen) sorar; model meşgulse 2 saate kadar
  bekleyip yeniden dener. Gelen açıklama diğerinin yerine geçer ve fiyat belirgin biçimde daha
  düşmedikçe 24 saat korunur. Her açıklamanın üstünde hangi modelin yazdığı görünür.

## Veriler ne kadar güncel

| Ne | Ne sıklıkla | Not |
|---|---|---|
| Düşenler listesi | Hafta içi borsa saatlerinde yaklaşık 10 dakikada, diğer zamanlarda saatte bir | GitHub zamanlanmış işleri geciktirebilir ya da atlayabilir; Borsa İstanbul fiyatı ayrıca yaklaşık 15 dakika gecikmelidir |
| Yapay zekâ açıklaması (hızlı model) | Yaklaşık 2 saatte bir yenilenmeye çalışılır | Kota ya da yoğunluk geciktirebilir |
| Yapay zekâ açıklaması (en zeki model) | Yaklaşık 3 saatte bir denenir, 24 saat geçerli | Hepsine bir günde sıra gelmeyebilir |
| Grafiklerin 1 gün ve 1 hafta çizgisi | Her liste güncellemesinde | 15 dakikalık aralıklarla |
| Grafiklerin uzun çizgileri | Günde bir | 3 yıllık günlük kapanışlar |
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
- Kart ya da tablo görünümü; tabloda dönem sütunlarına basıp sıralama; ilk 20, 50 ya da 100
- Her hissede yedi dönemin grafiği: altındaki dönem düğmeleriyle değişir; fare ya da parmakla
  üzerinde gezince tarih, fiyat ve dönem başına göre değişim görünür; "Grafiği büyüt" ile geniş
  pencerede fiyat çizgileri ve en yüksek / en düşük değerler
- Her hissede "Neden düştü?", şirket rakamları, kaynak haberler, endeks ve sektörle karşılaştırma
- Hisse arama, sektör ve şirket büyüklüğü süzgeçleri

## Bilinmesi gereken sınırlar

- **Yahoo verisi resmî değildir.** Fiyatlar ve şirket rakamları eksik ya da hatalı olabilir, erişim
  bir gün kapanabilir. Bilanço para birimi fiyatınkinden farklıysa F/K ve PD/DD gösterilmez.
- **Yatırım danışmanlığı mevzuatı.** Bu yüzden sitede puan ve tavsiye yoktur. Herkese açık hisse
  yorumu yayımlamanın hukuki durumu için yine de bir hukukçuya danışın.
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
  en çok 12 hisse). Google'ın ücretsiz hakkı bundan düşük olabilir. Ücretsiz katmanda gönderilen içerik Google ürünlerini geliştirmek için
  kullanılabilir; gönderilen yalnızca herkese açık fiyat, şirket ve haber bilgisidir.
- **GitHub zamanlanmış işleri seyrek çalıştırabilir.** İlk gece saatte bir ayarlı iş 8,5 saatte
  yalnız bir kez kendiliğinden çalıştı. **Actions** sekmesinden elle de başlatılabilir.
- **Zamanlanmış işler durabilir.** GitHub, 60 gün hiç hareket olmayan herkese açık depolarda
  zamanlanmış işleri kapatır; **Actions** sekmesinden yeniden açılır.

## Hangi hisseler izlenir

- **Borsa İstanbul:** günlük ortalama işlem tutarı 10 milyon TL'nin üstündeki hisseler.
- **ABD:** piyasa değeri 10 milyar doların üstündeki şirketler (NYSE, Nasdaq).

## Nasıl çalışır

| GitHub işi | Ne yapar |
|---|---|
| Siteyi güncelle ve yayınla | Fiyatları çeker, sıradaki görüşleri alır, siteyi GitHub Pages'e koyar |
| En zeki modelden görüş al | En zeki modeli sabırla bekler; aldıklarını bir sonraki yayın siteye koyar |
| Geçmiş fiyatları yenile | Günde bir 3 yıllık geçmişten `veri/` klasörünü günceller |
| Testler | Kod her değiştiğinde otomatik denetim |

Görüşler, istek sayacı ve grafiklerin günlük fiyat geçmişi bir çalışmadan diğerine GitHub
önbelleğinde taşınır. Geçmiş yeniden indirildiğinde o yayın birkaç dakika uzun sürer.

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
borsa/grafik.py     hisse başına grafik verisi
borsa/haberler.py   haber başlıkları (Google Haberler)
borsa/temel.py      şirket rakamları (Yahoo)
borsa/gemini.py     yapay zekâ açıklaması
borsa/tavsiye.py    tavsiyeye benzeyen cümle ve başlıkları süzer
borsa/uret.py       hepsini birleştirir
borsa/yayin.py      sitenin hazır dosyalarını üretir
borsa/zeki.py       en zeki modeli sabırla bekleyen ayrı iş
site/               ekranda görünen sayfa
```
