"""Bir profilin başka bir profili temel alması (G-14)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pardus_ortam_kurucu.cekirdek.dogrulayici import dogrula
from pardus_ortam_kurucu.cekirdek.plan import plan_olustur
from pardus_ortam_kurucu.cekirdek.profil import ProfilHatasi, profil_oku, profilleri_yukle
from pardus_ortam_kurucu.yardimci.guvenlik import GuvenlikHatasi, guvenilir_profil_yukle

TEMEL = """
kimlik: taban
ad: Taban
aciklama: temel profil
pardus: ">=23.0"
depo_bilesenleri: [main]
paketler:
  zorunlu: [paket-a, paket-b]
  istege_bagli:
    ortak:
      aciklama: Tabandaki grup
      paketler: [paket-c]
    degisecek:
      aciklama: Çocukta ezilecek
      paketler: [paket-d]
dosyalar:
  - kaynak: dosyalar/ortak.conf
    hedef: /etc/deneme/ortak.conf
  - kaynak: dosyalar/ezilecek.conf
    hedef: /etc/deneme/ezilecek.conf
betikler:
  once: [betikler/00-taban.sh]
"""

COCUK = """
kimlik: cocuk
ad: Çocuk
aciklama: tabanı kullanır
temel: taban
depo_bilesenleri: [main, contrib]
paketler:
  zorunlu: [paket-b, paket-e]
  istege_bagli:
    degisecek:
      aciklama: Çocuğun sürümü
      paketler: [paket-f]
dosyalar:
  - kaynak: dosyalar/ezilecek.conf
    hedef: /etc/deneme/ezilecek.conf
betikler:
  sonra: [betikler/10-cocuk.sh]
"""


def _profil(kok: Path, kimlik: str, metin: str, dosyalar=(), betikler=()) -> Path:
    dizin = kok / kimlik
    (dizin / "dosyalar").mkdir(parents=True)
    (dizin / "betikler").mkdir()
    (dizin / "profil.yaml").write_text(metin, encoding="utf-8")
    for ad in dosyalar:
        (dizin / "dosyalar" / ad).write_text(f"{kimlik}:{ad}\n", encoding="utf-8")
    for ad in betikler:
        (dizin / "betikler" / ad).write_text("#!/bin/sh\nset -eu\nexit 0\n", encoding="utf-8")
    return dizin / "profil.yaml"


@pytest.fixture
def kok(tmp_path: Path) -> Path:
    kok = tmp_path / "profiller"
    _profil(kok, "taban", TEMEL, ("ortak.conf", "ezilecek.conf"), ("00-taban.sh",))
    _profil(kok, "cocuk", COCUK, ("ezilecek.conf",), ("10-cocuk.sh",))
    return kok


def test_birlesik_profil(kok: Path):
    profil = profil_oku(kok / "cocuk" / "profil.yaml")
    taban = kok / "taban"

    assert profil.kimlik == "cocuk"
    assert profil.temel == "taban"
    assert profil.pardus == ">=23.0"  # temelden
    assert profil.depo_bilesenleri == ("main", "contrib")
    assert profil.zorunlu_paketler == ("paket-a", "paket-b", "paket-e")
    gruplar = {g.kimlik: g for g in profil.istege_bagli}
    assert gruplar["ortak"].paketler == ("paket-c",)
    assert gruplar["degisecek"].paketler == ("paket-f",)  # çocuğunki geçerli

    dosyalar = dict((h, k) for k, h in profil.dosyalar)
    assert dosyalar["/etc/deneme/ortak.conf"] == str(taban / "dosyalar/ortak.conf")
    assert dosyalar["/etc/deneme/ezilecek.conf"] == "dosyalar/ezilecek.conf"
    assert profil.betikler_once == (str(taban / "betikler/00-taban.sh"),)
    assert profil.betikler_sonra == ("betikler/10-cocuk.sh",)
    assert profil.temel_dizinleri == (taban,)


def test_birlesik_profilin_plani(kok: Path, sahte_sorgulayici):
    profil = profil_oku(kok / "cocuk" / "profil.yaml")
    plan = plan_olustur(profil, sorgulayici=sahte_sorgulayici(), onkosul_kontrol=False)
    assert plan.uyarilar == ()  # temelden gelen betik ve dosyalar bulunuyor
    kaynaklar = {d.hedef.name: d.kaynak for d in plan.dosyalar}
    assert kaynaklar["ortak.conf"].read_text() == "taban:ortak.conf\n"
    assert kaynaklar["ezilecek.conf"].read_text() == "cocuk:ezilecek.conf\n"
    assert [b.yol.name for b in plan.betikler] == ["00-taban.sh", "10-cocuk.sh"]


def test_profilleri_yukle_temeli_cozer(kok: Path):
    profiller, hatalar = profilleri_yukle([kok])
    assert hatalar == []
    cocuk = next(p for p in profiller if p.kimlik == "cocuk")
    assert "paket-a" in cocuk.zorunlu_paketler


def test_bulunamayan_temel(tmp_path: Path):
    yol = _profil(tmp_path, "yetim", "kimlik: yetim\nad: Y\naciklama: a\ntemel: olmayan\n")
    with pytest.raises(ProfilHatasi, match="olmayan"):
        profil_oku(yol)


def test_temel_dongusu(tmp_path: Path):
    _profil(tmp_path, "a", "kimlik: a\nad: A\naciklama: a\ntemel: b\n")
    _profil(tmp_path, "b", "kimlik: b\nad: B\naciklama: b\ntemel: a\n")
    with pytest.raises(ProfilHatasi, match="döngü"):
        profil_oku(tmp_path / "a" / "profil.yaml")


def test_dogrulayici_temel_alani():
    assert dogrula({"kimlik": "x", "ad": "X", "aciklama": "", "temel": "ofis"}).gecerli
    sonuc = dogrula({"kimlik": "x", "ad": "X", "aciklama": "", "temel": "Ofis Profili"})
    assert not sonuc.gecerli
    sonuc = dogrula({"kimlik": "x", "ad": "X", "aciklama": "", "temel": "x"})
    assert any("kendisini" in b.ileti for b in sonuc.hatalar)


def test_yardimci_temelden_gelen_yollari_kabul_eder(kok: Path):
    profil = guvenilir_profil_yukle("cocuk", dizinler=[kok], kok_zorunlu=False)
    assert "paket-a" in profil.zorunlu_paketler


def test_yardimci_temel_disina_tasan_yolu_reddeder(kok: Path, tmp_path: Path):
    """Temel profilin dosyası sembolik bağla profil dizininin dışına çıkarsa reddedilir."""
    disari = tmp_path / "gizli.conf"
    disari.write_text("gizli\n", encoding="utf-8")
    hedef = kok / "taban" / "dosyalar" / "ortak.conf"
    hedef.unlink()
    hedef.symlink_to(disari)
    with pytest.raises(GuvenlikHatasi):
        guvenilir_profil_yukle("cocuk", dizinler=[kok], kok_zorunlu=False)
