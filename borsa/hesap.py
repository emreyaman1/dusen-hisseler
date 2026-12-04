"""Dönemlik değişim, sıralama ve şüpheli veri hesapları (internete bağlanmaz)."""
import pandas as pd

DONEMLER = ("1g", "1h", "1a", "3a")  # 1 gün, 1 hafta, 1 ay, 3 ay

_GERIYE = {
    "1h": pd.DateOffset(days=7),
    "1a": pd.DateOffset(months=1),
    "3a": pd.DateOffset(months=3),
}


def referans_tarihi(son_gun, donem):
    return pd.Timestamp(son_gun) - _GERIYE[donem]


def _referans(kapanis, son_gun, donem, tolerans_gun=10):
    """Dönem başındaki kapanış: referans tarihinde ya da ondan önceki son işlem günü."""
    ref = referans_tarihi(son_gun, donem)
    onceki = kapanis[kapanis.index <= ref].dropna()
    if onceki.empty or (ref - onceki.index[-1]).days > tolerans_gun:
        return None  # hisse o tarihte henüz işlem görmüyordu ya da veri yok
    return onceki.index[-1], float(onceki.iloc[-1])


def donem_degisimi(kapanis, son_gun, fiyat, donem):
    """Güncel fiyatın dönem başına göre yüzde değişimi."""
    ref = _referans(kapanis, son_gun, donem)
    if ref is None or ref[1] <= 0:
        return None
    return (fiyat / ref[1] - 1) * 100


def limit_asildi(kapanis, son_gun, fiyat, donem, limit):
    """Dönem içinde günlük fiyat sınırını aşan bir sıçrama var mı?

    Eksik veri günleri olabileceği için sınır, iki kapanış arasındaki işlem
    günü sayısı kadar genişletilir.
    """
    ref = _referans(kapanis, son_gun, donem)
    if ref is None:
        return False
    takvim = kapanis.index
    bugun = pd.Timestamp(son_gun)
    seri = kapanis[(takvim >= ref[0]) & (takvim < bugun)].dropna()
    noktalar = [(takvim.get_loc(gun), float(deger)) for gun, deger in seri.items()]
    noktalar.append((int((takvim < bugun).sum()), float(fiyat)))
    pay = limit / 100
    for (i, eski), (j, yeni) in zip(noktalar, noktalar[1:]):
        adim = max(j - i, 1)
        oran = yeni / eski
        if oran < (1 - pay) ** adim or oran > (1 + pay) ** adim:
            return True
    return False


def duzeltilmemis_bolunme(kapanis, bolunmeler, tolerans=0.3):
    """Yahoo'nun geçmişe yansıtmayı unuttuğu bir hisse bölünmesinin günü.

    Kayıtlı bir bölünmenin yakınında fiyat tam bölünme oranı kadar düştüyse
    bu gerçek bir kayıp değildir. Böyle bir gün yoksa None döner.
    """
    seri = kapanis.dropna()
    for gun, oran in bolunmeler:
        if oran <= 1:
            continue
        yakin = seri[(seri.index >= gun - pd.Timedelta(days=8))
                     & (seri.index <= gun + pd.Timedelta(days=8))]
        degisimler_ = yakin / yakin.shift(1)
        for an, r in degisimler_.dropna().items():
            if r < 0.8 and abs(r * oran - 1) < tolerans:
                return an
    return None


def mini_grafik(kapanis, son_gun, fiyat, nokta=30):
    """Son 3 ayın küçük çizgi grafiği için en fazla `nokta` değer."""
    ref = referans_tarihi(son_gun, "3a")
    secim = kapanis[(kapanis.index >= ref) & (kapanis.index < pd.Timestamp(son_gun))]
    degerler = [float(x) for x in secim.dropna()] + [float(fiyat)]
    if len(degerler) > nokta:
        adim = (len(degerler) - 1) / (nokta - 1)
        degerler = [degerler[round(i * adim)] for i in range(nokta)]
    return [float(f"{x:.5g}") for x in degerler]


def degisimler(kapanis, son_gun, fiyat, degisim_gun, limit, hatali_gun=None):
    """Bir hissenin bütün dönemlerdeki değişimi ve şüpheli dönemleri.

    `limit` günlük fiyat sınırı olan borsalar içindir; `hatali_gun`
    düzeltilmemiş bir bölünmenin günüdür.
    """
    sonuc, supheli = {}, []
    if degisim_gun is None:
        onceki = kapanis[kapanis.index < pd.Timestamp(son_gun)].dropna()
        degisim_gun = None if onceki.empty else (fiyat / float(onceki.iloc[-1]) - 1) * 100
    sonuc["1g"] = None if degisim_gun is None else round(float(degisim_gun), 2)
    if limit and sonuc["1g"] is not None and abs(sonuc["1g"]) > limit:
        supheli.append("1g")
    for donem in _GERIYE:
        deger = donem_degisimi(kapanis, son_gun, fiyat, donem)
        sonuc[donem] = None if deger is None else round(deger, 2)
        if deger is None:
            continue
        sinir_disi = limit and (
            "1g" in supheli or limit_asildi(kapanis, son_gun, fiyat, donem, limit))
        bolunmus = hatali_gun is not None and (
            _referans(kapanis, son_gun, donem)[0] < hatali_gun)
        if sinir_disi or bolunmus:
            supheli.append(donem)
    return sonuc, supheli


def en_cok_dusenler(hisseler, donem, adet):
    """Verilen dönemde en çok düşen hisselerin kodları (şüpheli veri hariç)."""
    adaylar = [
        h for h in hisseler
        if h["degisim"].get(donem) is not None
        and h["degisim"][donem] < 0
        and donem not in h["supheli"]
    ]
    adaylar.sort(key=lambda h: h["degisim"][donem])
    return [h["kod"] for h in adaylar[:adet]]


def sektor_ortancalari(hisseler):
    """sektör -> dönem -> o sektördeki hisselerin ortanca (tipik) değişimi."""
    satirlar = [
        {"sektor": h["sektor"], "donem": d, "deger": h["degisim"][d]}
        for h in hisseler if h["sektor"]
        for d in DONEMLER
        if h["degisim"].get(d) is not None and d not in h["supheli"]
    ]
    sonuc = {}
    if satirlar:
        tablo = pd.DataFrame(satirlar).groupby(["sektor", "donem"])["deger"].median()
        for (sektor, donem), deger in tablo.items():
            sonuc.setdefault(sektor, {})[donem] = round(float(deger), 2)
    return sonuc


def oncelik_sirasi(listeler):
    """Yapay zekâ görüşü hangi sırayla istenecek: her dönemin 1.si, sonra 2.si..."""
    sira = []
    uzunluk = max((len(v) for v in listeler.values()), default=0)
    for i in range(uzunluk):
        for donem in DONEMLER:
            liste = listeler.get(donem, [])
            if i < len(liste) and liste[i] not in sira:
                sira.append(liste[i])
    return sira
