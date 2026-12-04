"""Dönemlik değişim, sıralama ve şüpheli veri hesapları (internete bağlanmaz)."""
import numpy as np
import pandas as pd

# 1 gün, 1 hafta, 1 ay, 3 ay, 1 yıl, 2 yıl, 3 yıl
DONEMLER = ("1g", "1h", "1a", "3a", "1y", "2y", "3y")
UZUN_DONEMLER = ("1y", "2y", "3y")

_GERIYE = {
    "1h": pd.DateOffset(days=7),
    "1a": pd.DateOffset(months=1),
    "3a": pd.DateOffset(months=3),
    "1y": pd.DateOffset(years=1),
    "2y": pd.DateOffset(years=2),
    "3y": pd.DateOffset(years=3),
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


def _sicrama(oran, adim, limit, uzun):
    """İki fiyat arasındaki `oran`, `adim` işlem gününde sınırın izin verdiğinden büyük mü?

    Yıllarca geriye bakınca verideki tek tük eksik günler sık sık yanlış alarm
    verdiği için uzun dönemlerde düşüşe bir gün pay bırakılır ve yükselişte
    yalnız %50'yi aşanlar sayılır.
    """
    pay = limit / 100
    alt = (1 - pay) ** (adim + 1 if uzun else adim)
    ust = (1 + pay) ** adim
    if uzun:
        ust = np.maximum(ust, 1.5)
    return (oran < alt) | (oran > ust)


def gecmis_ozeti(kapanis, son_gun, limit, hatali_gun=None, uzun_supheli=None):
    """Güncel fiyata bağlı olmayan her şey; fiyat değiştikçe yeniden hesaplanmaz.

    `limit` günlük fiyat sınırı olan borsalar içindir; `hatali_gun`
    düzeltilmemiş bir bölünmenin günüdür. `uzun_supheli` verilirse kapanış
    dizisi seyrek demektir (yalnız dönem başları saklanmış): uzun dönemler
    yeniden denetlenmez, önceden bulunan işaretler kullanılır.

    Eksik veri günleri olabileceği için sınır, iki kapanış arasındaki işlem
    günü sayısı kadar genişletilir.
    """
    bugun = pd.Timestamp(son_gun)
    takvim = kapanis.index
    onceki = kapanis[takvim < bugun].dropna()
    ozet = {"ref": {}, "supheli": set(), "onceki": None, "adim": 1, "onceki_gun": None}
    if not onceki.empty:
        gun = onceki.index[-1]
        konum = int((takvim < bugun).sum()) - takvim.get_loc(gun)
        # Dosya birkaç gün eskiyse aradaki günler takvimde de yoktur.
        hafta_ici = int(np.busday_count(gun.date(), bugun.date()))
        ozet.update(onceki=float(onceki.iloc[-1]), onceki_gun=gun, adim=max(konum, hafta_ici, 1))
    for donem in _GERIYE:
        ref = _referans(kapanis, bugun, donem)
        if ref is None or ref[1] <= 0:
            ozet["ref"][donem] = None
            continue
        ozet["ref"][donem] = ref[1]
        uzun = donem in UZUN_DONEMLER
        if uzun and uzun_supheli is not None:
            if donem in uzun_supheli:
                ozet["supheli"].add(donem)
            continue
        if hatali_gun is not None and ref[0] < hatali_gun:
            ozet["supheli"].add(donem)
        elif limit:
            seri = onceki[onceki.index >= ref[0]]
            if len(seri) > 1:
                adim = np.maximum(np.diff(takvim.get_indexer(seri.index)), 1)
                degerler = seri.to_numpy(dtype=float)
                if _sicrama(degerler[1:] / degerler[:-1], adim, limit, uzun).any():
                    ozet["supheli"].add(donem)
    return ozet


def ozetten_degisim(ozet, fiyat, degisim_gun, limit):
    """Geçmiş özeti ve güncel fiyattan bütün dönemlerin değişimi ve şüpheli dönemler."""
    sonuc, supheli = {}, []
    if degisim_gun is None and ozet["onceki"]:
        degisim_gun = (fiyat / ozet["onceki"] - 1) * 100
    sonuc["1g"] = None if degisim_gun is None else round(float(degisim_gun), 2)
    if limit and sonuc["1g"] is not None and abs(sonuc["1g"]) > limit:
        supheli.append("1g")
    for donem in _GERIYE:
        ref = ozet["ref"][donem]
        sonuc[donem] = None if ref is None else round((fiyat / ref - 1) * 100, 2)
        if ref is None:
            continue
        uzun = donem in UZUN_DONEMLER
        sinir_disi = limit and (
            "1g" in supheli
            or (ozet["onceki"] and bool(_sicrama(fiyat / ozet["onceki"], ozet["adim"], limit, uzun))))
        # Uzun dönem son 3 ayı da kapsar: oradaki sorun onu da bozar.
        if sinir_disi or donem in ozet["supheli"] or (uzun and "3a" in supheli):
            supheli.append(donem)
    return sonuc, supheli


def degisimler(kapanis, son_gun, fiyat, degisim_gun, limit, hatali_gun=None, uzun_supheli=None):
    """Bir hissenin bütün dönemlerdeki değişimi ve şüpheli dönemleri."""
    ozet = gecmis_ozeti(kapanis, son_gun, limit, hatali_gun, uzun_supheli)
    return ozetten_degisim(ozet, fiyat, degisim_gun, limit)


def uzun_supheliler(kapanis, son_gun, limit, hatali_gun=None):
    """Bütün günleri olan kapanış dizisinde verisi şüpheli uzun dönemler."""
    ozet = gecmis_ozeti(kapanis, son_gun, limit, hatali_gun)
    return [d for d in UZUN_DONEMLER if d in ozet["supheli"]]


def olcek_uyumsuz(ozet, son_gun, fiyat, degisim_gun, esik=1.33):
    """Geçmiş hazırlandıktan sonra bölünme olduysa True.

    Yahoo'nun bildirdiği günlük değişimden dünkü kapanış hesaplanır; saklanan
    kapanıştan çok farklıysa eski fiyatlar bugünkü fiyatla aynı ölçekte değildir.
    """
    if degisim_gun is None or degisim_gun <= -99 or not ozet["onceki"]:
        return False
    if (pd.Timestamp(son_gun) - ozet["onceki_gun"]).days > 4:
        return False
    oran = ozet["onceki"] / (fiyat / (1 + degisim_gun / 100))
    return oran > esik or oran < 1 / esik


def duzeltilmemis_bolunme(kapanis, bolunmeler, tolerans=0.3):
    """Yahoo'nun geçmişe yansıtmayı unuttuğu bir hisse bölünmesinin günü.

    Kayıtlı bir bölünmenin yakınında fiyat tam bölünme oranı kadar düştüyse
    bu gerçek bir kayıp değildir. Birden çoksa en yenisi, yoksa None döner.
    """
    seri = kapanis.dropna()
    bulunan = None
    for gun, oran in bolunmeler:
        if oran <= 1:
            continue
        yakin = seri[(seri.index >= gun - pd.Timedelta(days=8))
                     & (seri.index <= gun + pd.Timedelta(days=8))]
        degisimler_ = yakin / yakin.shift(1)
        for an, r in degisimler_.dropna().items():
            if r < 0.8 and abs(r * oran - 1) < tolerans:
                bulunan = an if bulunan is None else max(bulunan, an)
    return bulunan


def mini_grafik(kapanis, nokta=29):
    """Son 3 ayın küçük çizgi grafiği için en fazla `nokta` kapanış (güncel fiyat hariç)."""
    seri = kapanis.dropna()
    if seri.empty:
        return []
    degerler = [float(x) for x in seri[seri.index >= referans_tarihi(seri.index[-1], "3a")]]
    if len(degerler) > nokta:
        adim = (len(degerler) - 1) / (nokta - 1)
        degerler = [degerler[round(i * adim)] for i in range(nokta)]
    return [float(f"{x:.5g}") for x in degerler]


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
