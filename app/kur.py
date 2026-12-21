"""Dolar, euro ve gram altın kurunu internetten okur. Yalnızca genel fiyat listesini indirir, dışarıya hiçbir veri göndermez."""

import json
import math
import time
import urllib.request

ADRES = "https://finans.truncgil.com/v4/today.json"
KODLAR = {"USD": "USD", "EUR": "EUR", "XAU": "GRA"}       # analiz.BIRIMLER -> kaynaktaki ad


def ayikla(veri: dict) -> tuple[dict[str, int], str]:
    """({birim: kuruş}, kaynağın güncelleme zamanı). Alış fiyatı alınır: varlık bozdurulsa eline geçecek para.
    Okunamayan birim sözlükte olmaz; hiçbiri okunamazsa ValueError."""
    kurlar = {}
    for birim, kod in KODLAR.items():
        try:
            fiyat = float(veri[kod]["Buying"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(fiyat) and fiyat >= 0.01:
            kurlar[birim] = round(fiyat * 100)
    if not kurlar:
        raise ValueError("kaynakta kur bulunamadı")
    return kurlar, str(veri.get("Update_Date") or "")[:16]


def cek(timeout: float = 10, deneme: int = 3) -> tuple[dict[str, int], str]:
    """Kaynak, bir süre sonra gelen ilk bağlantıyı cevapsız kapatabiliyor; o yüzden kısa arayla yeniden denenir."""
    istek = urllib.request.Request(ADRES, headers={"User-Agent": "Mozilla/5.0"})
    for kalan in reversed(range(deneme)):
        try:
            with urllib.request.urlopen(istek, timeout=timeout) as r:
                return ayikla(json.loads(r.read()))
        except (OSError, ValueError):
            if not kalan:
                raise
            time.sleep(1)
