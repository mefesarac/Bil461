"""Ortak test düzenekleri."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

ORNEK_PROFIL = """
kimlik: deneme
ad: Deneme Profili
aciklama: Testler için
depo_bilesenleri: [main, contrib]
paketler:
  zorunlu: [paket-a, paket-b]
  istege_bagli:
    ek:
      aciklama: Ek araçlar
      paketler: [paket-c]
    varsayilan_grup:
      aciklama: Öntanımlı grup
      paketler: [paket-d]
      varsayilan: true
dosyalar:
  - kaynak: dosyalar/ayar.conf
    hedef: /etc/deneme/ayar.conf
betikler:
  once: [betikler/00-once.sh]
  sonra: [betikler/10-sonra.sh]
"""


@pytest.fixture
def profil_dizini(tmp_path: Path) -> Path:
    """Diskte küçük bir profil ağacı kurar."""
    dizin = tmp_path / "profiller" / "deneme"
    (dizin / "dosyalar").mkdir(parents=True)
    (dizin / "betikler").mkdir()
    (dizin / "profil.yaml").write_text(ORNEK_PROFIL, encoding="utf-8")
    (dizin / "dosyalar" / "ayar.conf").write_text("anahtar=deger\n", encoding="utf-8")
    for ad in ("00-once.sh", "10-sonra.sh"):
        (dizin / "betikler" / ad).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return tmp_path / "profiller"


@pytest.fixture
def sahte_sorgulayici():
    """Paket durumlarını apt'ye gitmeden belirleyen sorgulayıcı."""
    from pardus_ortam_kurucu.cekirdek.paket_sorgu import PaketBilgisi

    class Sahte:
        def __init__(self, kurulu=(), bulunmayan=()):
            self.kurulu = set(kurulu)
            self.bulunmayan = set(bulunmayan)

        def sorgula(self, ad: str) -> PaketBilgisi:
            return PaketBilgisi(
                kurulu=ad in self.kurulu,
                bulundu=ad not in self.bulunmayan,
                surum="1.0" if ad in self.kurulu else None,
            )

    return Sahte
