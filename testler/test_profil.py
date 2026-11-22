"""Profil okuyucusunun testleri (arayüzün bağlı olduğu sözleşme)."""

from __future__ import annotations

import pytest

from pardus_ortam_kurucu.cekirdek.profil import (
    ProfilHatasi,
    profil_bul,
    profil_oku,
    profilleri_yukle,
)


def test_profil_okunur(profil_dizini):
    profil = profil_oku(profil_dizini / "deneme" / "profil.yaml")
    assert profil.kimlik == "deneme"
    assert profil.ad == "Deneme Profili"
    assert profil.zorunlu_paketler == ("paket-a", "paket-b")
    assert {g.kimlik for g in profil.istege_bagli} == {"ek", "varsayilan_grup"}
    assert profil.grup("varsayilan_grup").varsayilan is True
    assert profil.betikler_once == ("betikler/00-once.sh",)
    assert profil.dosyalar == (("dosyalar/ayar.conf", "/etc/deneme/ayar.conf"),)


def test_dizin_taranir(profil_dizini):
    profiller, hatalar = profilleri_yukle([profil_dizini])
    assert [p.kimlik for p in profiller] == ["deneme"]
    assert hatalar == []


def test_bilinmeyen_kimlik_hata_verir(profil_dizini):
    with pytest.raises(ProfilHatasi):
        profil_bul("yok", [profil_dizini])


def test_bozuk_yaml_hata_listesine_dusuyor(profil_dizini):
    (profil_dizini / "bozuk").mkdir()
    (profil_dizini / "bozuk" / "profil.yaml").write_text("kimlik: [", encoding="utf-8")
    profiller, hatalar = profilleri_yukle([profil_dizini])
    assert [p.kimlik for p in profiller] == ["deneme"]
    assert len(hatalar) == 1


@pytest.mark.parametrize(
    "govde",
    [
        "ad: Eksik Kimlik\n",  # kimlik yok
        "kimlik: a\n",  # ad yok
        "kimlik: a\nad: A\npaketler:\n  zorunlu: 'dize'\n",  # liste değil
    ],
)
def test_eksik_alanlar_reddedilir(tmp_path, govde):
    yol = tmp_path / "profil.yaml"
    yol.write_text(govde, encoding="utf-8")
    with pytest.raises(ProfilHatasi):
        profil_oku(yol)


@pytest.mark.parametrize(
    "hedef",
    ["../../etc/parola", "etc/goreli", "/etc/../../kaçış"],
)
def test_tehlikeli_hedef_yollari_reddedilir(tmp_path, hedef):
    """Güvenlik gereksinimi: '..' içeren ya da göreli hedef yolları."""
    yol = tmp_path / "profil.yaml"
    yol.write_text(
        f"kimlik: a\nad: A\ndosyalar:\n  - kaynak: a.conf\n    hedef: {hedef}\n",
        encoding="utf-8",
    )
    with pytest.raises(ProfilHatasi):
        profil_oku(yol)


def test_profil_disina_cikan_kaynak_reddedilir(tmp_path):
    yol = tmp_path / "profil.yaml"
    yol.write_text(
        "kimlik: a\nad: A\nbetikler:\n  once: ['../kotu.sh']\n", encoding="utf-8"
    )
    with pytest.raises(ProfilHatasi):
        profil_oku(yol)


def test_kapali_lisansli_paketler_isaretlenir(tmp_path):
    yol = tmp_path / "profil.yaml"
    yol.write_text(
        "kimlik: a\nad: A\npaketler:\n  zorunlu: [akia, cups]\n", encoding="utf-8"
    )
    profil = profil_oku(yol)
    assert "akia" in profil.kapali_lisansli
    assert "cups" not in profil.kapali_lisansli
