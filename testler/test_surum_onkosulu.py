"""Profildeki ``pardus`` koşulunun ön koşullarda denetlenmesi.

Aşama 1 raporu: "Ön koşullar (depo erişimi, disk alanı, Pardus sürümü)
kontrol edilir." Karşılaştırmayı ``dogrulayici.pardus_kosulu_saglaniyor_mu``
yapar; bu testler ``plan.onkosullari_kontrol_et`` içinde çağrıldığını denetler.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pardus_ortam_kurucu.cekirdek import plan as plan_modulu
from pardus_ortam_kurucu.cekirdek.modeller import Plan
from pardus_ortam_kurucu.cekirdek.profil import profil_oku

HASTANE = Path(__file__).resolve().parent.parent / "profiller" / "hastane" / "profil.yaml"


def _surum_sonucu(monkeypatch, kosul, sistem):
    """Verilen sistemde ``pardus_surumu`` ön koşulunu döndürür (yoksa None)."""
    monkeypatch.setattr(plan_modulu, "_pardus_surumu", lambda: sistem)
    monkeypatch.setattr(plan_modulu, "_depoya_erisim_var", lambda *a, **k: True)
    profil = replace(profil_oku(HASTANE), pardus=kosul)
    for sonuc in plan_modulu.onkosullari_kontrol_et(Plan(profil=profil)):
        if sonuc.kimlik == "pardus_surumu":
            return sonuc
    return None


def test_uyan_surum_gecer(monkeypatch):
    sonuc = _surum_sonucu(monkeypatch, ">=23.0", ("pardus", "25.1"))
    assert sonuc is not None and sonuc.gecti
    assert not sonuc.engelleyici


def test_uymayan_surum_uyari_verir(monkeypatch):
    sonuc = _surum_sonucu(monkeypatch, ">=23.0", ("pardus", "21.4"))
    assert sonuc is not None and not sonuc.gecti
    assert not sonuc.engelleyici  # yalnızca uyarı, kurulumu engellemez
    assert ">=23.0" in sonuc.ileti and "21.4" in sonuc.ileti


@pytest.mark.parametrize(
    "kosul, sistem",
    [
        (None, ("pardus", "25.1")),        # profil koşul yazmamış
        (">=23.0", ("ubuntu", "24.04")),   # Pardus değil: işletim sistemi uyarısı yeterli
        (">=23.0", ("pardus", "")),        # sürüm okunamadı
    ],
)
def test_karar_verilemiyorsa_eklenmez(monkeypatch, kosul, sistem):
    assert _surum_sonucu(monkeypatch, kosul, sistem) is None