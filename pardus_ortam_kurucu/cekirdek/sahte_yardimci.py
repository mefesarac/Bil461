"""Yardımcı sürecin benzetimi (yalnızca geliştirme ve demo içindir).

Yetkili yardımcı Mahmut'un bileşeni ve ayrı bir takvim kaleminde
tamamlanıyor. Arayüz ve komut satırı onu beklemek zorunda kalmasın diye
burada aynı olay protokolünü üreten, **sistemde hiçbir şey
değiştirmeyen** bir benzetim var. Gerçek yardımcı kurulu olduğunda
``yardimci_istemci`` otomatik olarak onu kullanır.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator

from .modeller import AdimTuru, Plan
from .olaylar import Olay
from .oturumlar import OturumKaydi

#: Benzetimde her adım arasında beklenecek süre (saniye).
#: Testlerde ve hızlı denemelerde POK_SAHTE_GECIKME=0 ile sıfırlanabilir.
try:
    GECIKME = float(os.environ.get("POK_SAHTE_GECIKME", "0.35"))
except ValueError:
    GECIKME = 0.35


def _bekle(sure: float) -> None:
    if sure > 0:
        time.sleep(sure)


def sahte_olaylar(plan: Plan, gecikme: float | None = None) -> Iterator[Olay]:
    gecikme = GECIKME if gecikme is None else gecikme
    adimlar = plan.adimlar()
    etiket = "deneme" if plan.deneme else "benzetim"
    gunluk = f"/tmp/pardus-ortam-kurucu-{etiket}.log"

    yield Olay(
        "baslangic",
        {"gunluk": gunluk, "adim_sayisi": len(adimlar), "sahte": True, "deneme": plan.deneme},
    )
    yield Olay(
        "gunluk",
        {
            "satir": "UYARI: yetkili yardımcı bulunamadı, benzetim kipinde çalışılıyor; "
            "sistemde değişiklik yapılmayacak",
            "akis": "arayuz",
        },
    )

    for adim in adimlar:
        yield Olay(
            "adim_basladi",
            {"kimlik": adim.kimlik, "tur": adim.tur.value, "baslik": adim.baslik,
             "ayrinti": adim.ayrinti},
        )
        if adim.tur is AdimTuru.PAKET:
            paketler = [p.ad for p in plan.kurulacak_paketler]
            for sira, ad in enumerate(paketler, start=1):
                _bekle(gecikme)
                yield Olay(
                    "ilerleme",
                    {
                        "kimlik": adim.kimlik,
                        "yuzde": 100.0 * sira / max(len(paketler), 1),
                        "ileti": f"{ad} kuruluyor",
                    },
                )
                yield Olay(
                    "gunluk",
                    {"kimlik": adim.kimlik, "akis": "stdout", "satir": f"Setting up {ad} ..."},
                )
        else:
            _bekle(gecikme)
            yield Olay(
                "gunluk",
                {"kimlik": adim.kimlik, "akis": "stdout", "satir": f"{adim.ayrinti}: tamam"},
            )

        if plan.deneme:
            yield Olay(
                "adim_bitti",
                {"kimlik": adim.kimlik, "durum": "atlandi", "ileti": "deneme kipi"},
            )
        else:
            yield Olay("adim_bitti", {"kimlik": adim.kimlik, "durum": "basarili"})

    yield Olay(
        "bitti",
        {
            "durum": "basarili",
            "gunluk": gunluk,
            "ozet": {"toplam": len(adimlar), "deneme": plan.deneme},
        },
    )


def sahte_geri_alma_olaylari(
    kayit: OturumKaydi, deneme: bool = False, gecikme: float | None = None
) -> Iterator[Olay]:
    """Geri almanın benzetimi (G-17); sistemde hiçbir şey değiştirmez."""
    gecikme = GECIKME if gecikme is None else gecikme
    adimlar = kayit.geri_alma_adimlari()
    gunluk = "/tmp/pardus-ortam-kurucu-geri-alma-benzetim.log"
    yield Olay(
        "baslangic",
        {"gunluk": gunluk, "adim_sayisi": len(adimlar), "sahte": True, "deneme": deneme},
    )
    for adim in adimlar:
        yield Olay(
            "adim_basladi",
            {"kimlik": adim.kimlik, "tur": adim.tur.value, "baslik": adim.baslik,
             "ayrinti": adim.ayrinti},
        )
        _bekle(gecikme)
        durum = "atlandi" if deneme else "basarili"
        yield Olay("adim_bitti", {"kimlik": adim.kimlik, "durum": durum,
                                  "ileti": "deneme kipi" if deneme else ""})
    yield Olay("bitti", {"durum": "basarili", "gunluk": gunluk, "oturum": kayit.oturum})
