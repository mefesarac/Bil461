"""Çekirdek: profil modeli, profil okuma ve kurulum planı.

Bu katman arayüz ile yetkili yardımcı arasındaki *sözleşmedir*; GTK
arayüzü de komut satırı arayüzü de yalnızca buradaki veri tiplerini
kullanır (gereksinim: "hem grafik arayüz hem de komut satırı, aynı
çekirdek kodu").
"""

from .modeller import (
    Adim,
    AdimTuru,
    BetikAdimi,
    DosyaDegisimi,
    IstegeBagliGrup,
    OnkosulSonucu,
    PaketDurumu,
    Plan,
    Profil,
)
from .plan import onkosullari_kontrol_et, plan_olustur
from .profil import ProfilHatasi, profil_bul, profilleri_yukle

__all__ = [
    "Adim",
    "AdimTuru",
    "BetikAdimi",
    "DosyaDegisimi",
    "IstegeBagliGrup",
    "OnkosulSonucu",
    "PaketDurumu",
    "Plan",
    "Profil",
    "ProfilHatasi",
    "onkosullari_kontrol_et",
    "plan_olustur",
    "profil_bul",
    "profilleri_yukle",
]
