"""Projeyle gelen profillerin testleri.

Bu testler profillerin *içeriğini* denetler: doğrulayıcıdan uyarısız
geçiyorlar mı, betikleri sözdizimsel olarak doğru mu, ``dogrula.sh``
içindeki paket listesi ``profil.yaml`` ile aynı mı?
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from pardus_ortam_kurucu.cekirdek.dogrulayici import dosyayi_dogrula
from pardus_ortam_kurucu.cekirdek.plan import plan_olustur
from pardus_ortam_kurucu.cekirdek.profil import profil_oku

KOK = Path(__file__).resolve().parent.parent
PROFILLER = sorted((KOK / "profiller").glob("*/profil.yaml"))
BEKLENEN_PROFILLER = {"hastane", "ofis", "akilli-tahta", "okul-laboratuvari", "yazilim-gelistirme"}
BETIKLER = sorted((KOK / "profiller").glob("*/betikler/*.sh")) + sorted(
    (KOK / "profiller").glob("*/dogrula.sh")
)


def _kimlik(yol: Path) -> str:
    return yol.parent.name


def test_asgari_urundeki_uc_profil_var():
    """Kabul ölçütü 1: hastane, ofis ve akıllı tahta profilleri."""
    assert BEKLENEN_PROFILLER <= {_kimlik(y) for y in PROFILLER}


@pytest.mark.parametrize("yol", PROFILLER, ids=_kimlik)
def test_profil_hatasiz_ve_uyarisiz(yol):
    _veri, sonuc = dosyayi_dogrula(yol)
    assert sonuc.bulgular == [], "\n".join(str(b) for b in sonuc.bulgular)


@pytest.mark.parametrize("yol", PROFILLER, ids=_kimlik)
def test_dogrula_betigi_var(yol):
    assert (yol.parent / "dogrula.sh").is_file()


@pytest.mark.parametrize("yol", PROFILLER, ids=_kimlik)
def test_dogrula_betigi_zorunlu_paketlerle_ayni(yol):
    """dogrula.sh'deki PAKETLER satırı profil.yaml'deki zorunlu paketlerle aynı olmalı.

    Biri profile paket ekleyip doğrulama betiğini güncellemeyi unutursa
    bu test yakalar.
    """
    metin = (yol.parent / "dogrula.sh").read_text(encoding="utf-8")
    eslesme = re.search(r'^PAKETLER="([^"]*)"', metin, flags=re.MULTILINE)
    assert eslesme, "dogrula.sh içinde PAKETLER=\"...\" satırı yok"
    betikteki = eslesme.group(1).split()
    profil = profil_oku(yol)
    assert betikteki == list(profil.zorunlu_paketler)


@pytest.mark.parametrize("yol", PROFILLER, ids=_kimlik)
def test_plan_cikarilabiliyor(yol, sahte_sorgulayici):
    """Profil, Efe'nin plan koduyla sorunsuz çalışmalı (uyarısız)."""
    plan = plan_olustur(
        profil_oku(yol), sorgulayici=sahte_sorgulayici(), onkosul_kontrol=False
    )
    assert plan.kurulacak_paketler
    assert plan.uyarilar == ()


@pytest.mark.parametrize("betik", BETIKLER, ids=lambda y: f"{y.parent.parent.name if y.parent.name == 'betikler' else y.parent.name}/{y.name}")
def test_betik_kurallari(betik):
    metin = betik.read_text(encoding="utf-8")
    assert metin.startswith("#!/bin/sh\n"), "POSIX sh ile başlamalı"
    if betik.parent.name == "betikler":
        # Kurulum betikleri ilk hatada durmalı (G-06)
        assert re.search(r"^set -eu$", metin, flags=re.MULTILINE), "'set -eu' eksik"


@pytest.mark.parametrize("betik", BETIKLER, ids=lambda y: y.name)
def test_betik_sozdizimi(betik):
    """'sh -n' betiği çalıştırmadan yalnızca sözdizimini denetler."""
    sonuc = subprocess.run(["sh", "-n", str(betik)], capture_output=True, text=True)
    assert sonuc.returncode == 0, sonuc.stderr


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck kurulu değil")
def test_shellcheck():
    sonuc = subprocess.run(
        ["shellcheck", *map(str, BETIKLER)], capture_output=True, text=True
    )
    assert sonuc.returncode == 0, sonuc.stdout
