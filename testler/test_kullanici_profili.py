"""Kullanıcının kendi profil dosyasını yüklemesi (G-16)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from pardus_ortam_kurucu import cli
from pardus_ortam_kurucu.cekirdek.olaylar import satir_coz
from pardus_ortam_kurucu.cekirdek.plan import plan_olustur
from pardus_ortam_kurucu.cekirdek.profil import kullanici_profili_oku, profilleri_yukle
from pardus_ortam_kurucu.cekirdek.yardimci_istemci import plani_serilestir
from pardus_ortam_kurucu.yardimci.guvenlik import GuvenlikHatasi, kullanici_profili_yukle
from pardus_ortam_kurucu.yardimci.yurutucu import KurulumYurutucu, YardimciIstegi

YALNIZ_PAKET = """
kimlik: benim
ad: Benim Profilim
aciklama: yalnızca paket
temel: deneme
paketler:
  zorunlu: [paket-x]
"""

BETIKLI = """
kimlik: betikli
ad: Betikli
aciklama: betik içeriyor
betikler:
  once: [kotu.sh]
"""


@pytest.fixture(autouse=True)
def _ortam(profil_dizini, monkeypatch, tmp_path):
    monkeypatch.setenv("POK_PROFIL_DIZINI", str(profil_dizini))
    monkeypatch.setenv("POK_SAHTE_GECIKME", "0")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("LANGUAGE", "tr")


def test_kullanici_profili_isaretlenir_ve_temeli_cozer(tmp_path: Path):
    yol = tmp_path / "benim.yaml"
    yol.write_text(YALNIZ_PAKET, encoding="utf-8")
    profil = kullanici_profili_oku(yol)
    assert profil.kullanici_profili
    assert profil.ham_veri["kimlik"] == "benim"
    # "deneme" profili temel alındı: onun paketleri ve betikleri de gelir
    assert profil.zorunlu_paketler == ("paket-a", "paket-b", "paket-x")
    assert len(profil.betikler_once) == 1


def test_serilestirmede_icerik_gonderilir(tmp_path: Path, sahte_sorgulayici):
    yol = tmp_path / "benim.yaml"
    yol.write_text(YALNIZ_PAKET, encoding="utf-8")
    plan = plan_olustur(
        kullanici_profili_oku(yol), sorgulayici=sahte_sorgulayici(), onkosul_kontrol=False
    )
    veri = json.loads(plani_serilestir(plan))
    assert veri["kullanici_profili"]["paketler"]["zorunlu"] == ["paket-x"]
    assert any("sistem dizini dışından" in u for u in plan.uyarilar)


def test_betikli_kullanici_profili_engellenir(tmp_path: Path, sahte_sorgulayici):
    yol = tmp_path / "betikli.yaml"
    yol.write_text(BETIKLI, encoding="utf-8")
    plan = plan_olustur(kullanici_profili_oku(yol), sorgulayici=sahte_sorgulayici())
    assert not plan.baslatilabilir
    assert any(o.kimlik == "kullanici_profili" for o in plan.engelleyici_onkosullar)


def test_yardimci_betikli_icerigi_reddeder(profil_dizini: Path):
    import yaml

    with pytest.raises(GuvenlikHatasi, match="yalnızca paket"):
        kullanici_profili_yukle(
            yaml.safe_load(BETIKLI), "betikli", dizinler=[profil_dizini], kok_zorunlu=False
        )


def test_yardimci_gecersiz_icerigi_reddeder(profil_dizini: Path):
    with pytest.raises(GuvenlikHatasi):
        kullanici_profili_yukle(
            {"kimlik": "x", "ad": "X", "paketlr": []}, "x",
            dizinler=[profil_dizini], kok_zorunlu=False,
        )
    with pytest.raises(GuvenlikHatasi, match="uyuşmuyor"):
        kullanici_profili_yukle(
            {"kimlik": "x", "ad": "X", "aciklama": ""}, "y",
            dizinler=[profil_dizini], kok_zorunlu=False,
        )


def test_yardimci_kullanici_profilini_deneme_kipinde_uygular(
    profil_dizini: Path, tmp_path: Path, sahte_sorgulayici
):
    import yaml

    cikis = io.StringIO()
    istek = YardimciIstegi(
        profil_kimlik="benim",
        deneme=True,
        profil_dizinleri=[profil_dizini],
        kok_zorunlu=False,
        gunluk_dizini=tmp_path / "gunluk",
        kilit_dosyasi=tmp_path / "pok.lock",
        onkosul_kontrol=False,
        sorgulayici=sahte_sorgulayici(),
        kullanici_profili=yaml.safe_load(YALNIZ_PAKET),
    )
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 0
    olaylar = [satir_coz(s) for s in cikis.getvalue().splitlines()]
    paket_adimi = next(o for o in olaylar if o.tur == "adim_basladi" and o.kimlik == "paketler")
    assert "paket-x" in paket_adimi.veri["ayrinti"]


def test_kullanici_dizini_profilleri_isaretlenir(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("POK_PROFIL_DIZINI")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    dizin = tmp_path / "xdg" / "pardus-ortam-kurucu" / "profiller"
    dizin.mkdir(parents=True)
    (dizin / "benim.yaml").write_text(
        "kimlik: benim-ozel\nad: Özel\naciklama: kullanıcı\npaketler:\n  zorunlu: [nano]\n",
        encoding="utf-8",
    )
    profiller, _hatalar = profilleri_yukle()
    ozel = next(p for p in profiller if p.kimlik == "benim-ozel")
    assert ozel.kullanici_profili
    hastane = next(p for p in profiller if p.kimlik == "hastane")
    assert not hastane.kullanici_profili


def test_cli_profil_dosyasi(tmp_path: Path, capsys):
    yol = tmp_path / "benim.yaml"
    yol.write_text(YALNIZ_PAKET, encoding="utf-8")
    assert cli.main(["--profil-dosyasi", str(yol), "--plan-goster"]) == 0
    cikti = capsys.readouterr().out
    assert "Benim Profilim" in cikti
    assert "paket-x" in cikti


def test_cli_olmayan_profil_dosyasi(tmp_path: Path, capsys):
    assert cli.main(["--profil-dosyasi", str(tmp_path / "yok.yaml"), "--plan-goster"]) == 2
