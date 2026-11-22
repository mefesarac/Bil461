"""Olay protokolü ve ilerleme takipçisi (arayüz ile yardımcı arasındaki sınır)."""

from __future__ import annotations

import json

from pardus_ortam_kurucu.cekirdek.modeller import AdimDurumu, Plan, Profil
from pardus_ortam_kurucu.cekirdek.olaylar import Olay, olay_yaz, satir_coz
from pardus_ortam_kurucu.cekirdek.takipci import KurulumTakipcisi


def test_olay_yaz_ve_coz():
    satir = olay_yaz("ilerleme", kimlik="paketler", yuzde=42.5, ileti="cups kuruluyor")
    olay = satir_coz(satir)
    assert olay.tur == "ilerleme"
    assert olay.kimlik == "paketler"
    assert olay.yuzde == 42.5
    assert json.loads(satir)["olay"] == "ilerleme"


def test_bos_satir_atlanir():
    assert satir_coz("   \n") is None


def test_protokol_disi_satir_gunluge_dusuyor():
    """Alt süreçten kaçan çıktı kaybolmamalı."""
    olay = satir_coz("Setting up cups (2.4.2) ...")
    assert olay.tur == "gunluk"
    assert "cups" in olay.veri["satir"]


def _plan():
    profil = Profil(kimlik="x", ad="X", zorunlu_paketler=("a", "b"))
    return Plan(profil=profil, paketler=())


def test_takipci_basarili_akis():
    plan = _plan()
    takipci = KurulumTakipcisi(plan, adimlar=plan.adimlar() or None)
    takipci.adimlar = [
        __import__("pardus_ortam_kurucu.cekirdek.modeller", fromlist=["Adim"]).Adim(
            kimlik="paketler",
            tur=__import__(
                "pardus_ortam_kurucu.cekirdek.modeller", fromlist=["AdimTuru"]
            ).AdimTuru.PAKET,
            baslik="Paketler kuruluyor",
        )
    ]
    takipci.ozet.toplam = 1

    for olay in [
        Olay("baslangic", {"gunluk": "/tmp/x.log", "adim_sayisi": 1}),
        Olay("adim_basladi", {"kimlik": "paketler"}),
        Olay("ilerleme", {"kimlik": "paketler", "yuzde": 50.0, "ileti": "a kuruluyor"}),
        Olay("gunluk", {"satir": "Setting up a ..."}),
        Olay("adim_bitti", {"kimlik": "paketler", "durum": "basarili"}),
        Olay("bitti", {"durum": "basarili"}),
    ]:
        takipci.isle(olay)

    assert takipci.bitti is True
    assert takipci.ozet.basarili == 1
    assert takipci.ozet.tamam is True
    assert takipci.toplam_yuzde == 100.0
    assert takipci.adimlar[0].durum is AdimDurumu.BASARILI
    # ilerleme sırasındaki geçici ileti özete sızmamalı
    assert takipci.adimlar[0].ileti == ""
    assert "Setting up a ..." in takipci.gunluk_satirlari


def test_yarida_kesilen_adim_basarisiz_sayilir():
    takipci = KurulumTakipcisi(_plan())
    takipci.isle(Olay("adim_basladi", {"kimlik": "bilinmeyen", "baslik": "Adım"}))
    takipci.isle(Olay("bitti", {"durum": "basarisiz", "ileti": "yardımcı çöktü"}))
    assert takipci.ozet.basarisiz == 1
    assert takipci.ozet.tamam is False
    assert takipci.ozet.hata_iletisi == "yardımcı çöktü"


def test_iptal_edilen_kurulum():
    takipci = KurulumTakipcisi(_plan())
    takipci.isle(Olay("bitti", {"durum": "iptal", "ileti": "Yetkilendirme reddedildi"}))
    assert takipci.ozet.iptal is True
    assert takipci.ozet.tamam is False
