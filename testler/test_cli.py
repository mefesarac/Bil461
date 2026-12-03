"""Komut satırı arayüzü (G-11)."""

from __future__ import annotations

import os

import pytest

from pardus_ortam_kurucu import cli


@pytest.fixture(autouse=True)
def _profil_dizinini_ayarla(profil_dizini, monkeypatch):
    monkeypatch.setenv("POK_PROFIL_DIZINI", str(profil_dizini))
    monkeypatch.setenv("POK_SAHTE_GECIKME", "0")
    monkeypatch.setenv("NO_COLOR", "1")
    # Testler Türkçe çıktıya bakıyor; makinenin yerel ayarı ne olursa olsun
    # arayüz dili sabitlensin.
    monkeypatch.setenv("LANGUAGE", "tr")


def test_listele(capsys):
    assert cli.main(["--listele"]) == 0
    cikti = capsys.readouterr().out
    assert "deneme" in cikti
    assert "Deneme Profili" in cikti


def test_argumansiz_calistirma_yardim_yazar(capsys):
    assert cli.main([]) == 2
    assert "--profil" in capsys.readouterr().out


def test_bilinmeyen_profil(capsys):
    assert cli.main(["--profil", "yok"]) == 2
    assert "yok" in capsys.readouterr().err


def test_bilinmeyen_grup(capsys):
    assert cli.main(["--profil", "deneme", "--grup", "olmayan"]) == 2
    assert "olmayan" in capsys.readouterr().err


def test_plan_goster_kurulum_baslatmaz(capsys):
    assert cli.main(["--profil", "deneme", "--plan-goster"]) == 0
    cikti = capsys.readouterr().out
    assert "Deneme Profili" in cikti
    assert "Kurulum başlıyor" not in cikti


def test_deneme_kipi_bastan_sona_calisir(capsys):
    kod = cli.main(["--profil", "deneme", "--deneme", "--evet", "--sahte-yardimci"])
    cikti = capsys.readouterr().out
    assert kod == 0
    assert "DENEME KİPİ" in cikti
    assert "Özet" in cikti


def test_onay_verilmezse_hicbir_sey_yapilmaz(capsys, monkeypatch):
    """G-03: onay olmadan kurulum başlamaz."""
    monkeypatch.setattr("builtins.input", lambda *_a: "h")
    kod = cli.main(["--profil", "deneme", "--sahte-yardimci"])
    cikti = capsys.readouterr().out
    assert kod == 4
    assert "İptal edildi" in cikti
    assert "Kurulum başlıyor" not in cikti


def test_evet_ile_onay_sorulmaz(capsys, monkeypatch):
    def _sorma(*_a):
        raise AssertionError("onay sorulmamalıydı")

    monkeypatch.setattr("builtins.input", _sorma)
    kod = cli.main(["--profil", "deneme", "--evet", "--sahte-yardimci"])
    assert kod == 0
    assert "Özet" in capsys.readouterr().out


def test_dil_secenegi_ingilizceye_cevirir(capsys):
    cli.main(["--dil", "en", "--profil", "deneme", "--plan-goster"])
    cikti = capsys.readouterr().out
    assert "Packages to install" in cikti
    # Türkçeye geri dön (diğer testleri etkilemesin)
    cli.main(["--dil", "tr", "--profil", "deneme", "--plan-goster"])
    assert "Kurulacak paketler" in capsys.readouterr().out


def _ozetli_takipci():
    from pardus_ortam_kurucu.cekirdek.modeller import Plan, Profil
    from pardus_ortam_kurucu.cekirdek.takipci import KurulumTakipcisi

    takipci = KurulumTakipcisi(Plan(profil=Profil(kimlik="deneme", ad="Deneme")))
    takipci.ozet.oturum = "2026-12-02-100000-deneme"
    return takipci


def test_kurulum_ozeti_geri_alma_komutunu_yazar(capsys):
    cli.ozeti_yaz(_ozetli_takipci())
    assert "--geri-al 2026-12-02-100000-deneme" in capsys.readouterr().out


def test_geri_alma_ozeti_tekrar_geri_alma_komutu_yazmaz(capsys):
    cli.ozeti_yaz(_ozetli_takipci(), geri_alma=True)
    assert "--geri-al" not in capsys.readouterr().out


def test_art_arda_ayni_ilerleme_iletisi_bir_kez_yazilir(capsys):
    from pardus_ortam_kurucu.cekirdek.olaylar import Olay

    olaylar = [
        Olay("ilerleme", {"kimlik": "paketler", "yuzde": 1.0, "ileti": "Retrieving file 1 of 2"}),
        Olay("ilerleme", {"kimlik": "paketler", "yuzde": 2.0, "ileti": "Retrieving file 1 of 2"}),
        Olay("ilerleme", {"kimlik": "paketler", "yuzde": 3.0, "ileti": "Retrieving file 2 of 2"}),
    ]
    cli._olaylari_yaz(_ozetli_takipci(), olaylar)
    cikti = capsys.readouterr().out
    assert cikti.count("Retrieving file 1 of 2") == 1
    assert cikti.count("Retrieving file 2 of 2") == 1
