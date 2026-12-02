"""Dosya yolları.

Uygulama hem kurulu (``/usr/share/pardus-ortam-kurucu``) hem de kaynak
ağacından çalıştırılabilir olmalı; hangi kipte olduğumuzu burada bir kez
çözüp diğer modüllere tek bir arayüz sunuyoruz.
"""

from __future__ import annotations

import os
from pathlib import Path

UYGULAMA_KIMLIGI = "tr.org.pardus.OrtamKurucu"
UYGULAMA_ADI = "pardus-ortam-kurucu"
CEVIRI_ALANI = UYGULAMA_ADI

# .../pardus-ortam-kurucu/pardus_ortam_kurucu/yollar.py -> .../pardus-ortam-kurucu
_KAYNAK_KOKU = Path(__file__).resolve().parent.parent

SISTEM_VERI = Path("/usr/share") / UYGULAMA_ADI


def _kaynaktan_mi() -> bool:
    """Kaynak ağacından mı çalışıyoruz?"""
    return (_KAYNAK_KOKU / "veri" / "arayuz").is_dir()


def veri_dizini() -> Path:
    """Glade dosyaları, simgeler ve örnek profillerin bulunduğu dizin."""
    cevre = os.environ.get("POK_VERI_DIZINI")
    if cevre:
        return Path(cevre)
    if _kaynaktan_mi():
        return _KAYNAK_KOKU / "veri"
    return SISTEM_VERI


def arayuz_dosyasi(ad: str) -> Path:
    """Glade (GtkBuilder) dosyasının tam yolu."""
    return veri_dizini() / "arayuz" / ad


def simge_dizini() -> Path:
    return veri_dizini() / "simgeler"


def ceviri_dizini() -> Path:
    """gettext ``.mo`` dosyalarının kökü (``<kok>/tr/LC_MESSAGES/...``)."""
    cevre = os.environ.get("POK_CEVIRI_DIZINI")
    if cevre:
        return Path(cevre)
    yerel = _KAYNAK_KOKU / "po" / "yerel"
    if yerel.is_dir():  # `make -C po` ile derlenmiş yerel çeviriler
        return yerel
    return Path("/usr/share/locale")


#: Kurumun kendi profillerini paket yapmadan ekleyebileceği, yalnızca
#: root'un yazabildiği dizin. Yetkili yardımcı burayı da güvenilir sayar.
YEREL_SISTEM_PROFILLERI = Path("/etc") / UYGULAMA_ADI / "profiller"


def sistem_profil_dizinleri() -> list[Path]:
    """Yetkili yardımcının güvendiği (root'a ait) profil dizinleri."""
    return [YEREL_SISTEM_PROFILLERI, SISTEM_VERI / "profiller"]


def kullanici_profil_dizini() -> Path:
    """Kullanıcının kendi profillerini koyabileceği dizin (G-16)."""
    xdg = os.environ.get("XDG_DATA_HOME")
    kok = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return kok / UYGULAMA_ADI / "profiller"


def temel_arama_dizinleri() -> list[Path]:
    """``temel:`` ile anılan profillerin arandığı dizinler (G-14).

    Kullanıcı dizini bilerek yok: kullanıcı profili sistem profilini temel
    alabilir ama sistem profilinin yerine kendi kopyasını koyamaz. Böylece
    önizlemede görülen temel ile yetkili yardımcının okuduğu temel aynıdır.
    """
    cevre = os.environ.get("POK_PROFIL_DIZINI")
    if cevre:
        return [Path(p) for p in cevre.split(os.pathsep) if p]
    dizinler = sistem_profil_dizinleri()
    if _kaynaktan_mi():
        dizinler.insert(0, _KAYNAK_KOKU / "profiller")
    return dizinler


def profil_dizinleri() -> list[Path]:
    """Profillerin aranacağı dizinler, öncelik sırasıyla.

    Aynı kimlikte iki profil varsa listede önce gelen kullanılır:
    kaynak ağacı (geliştirme) → ``/etc`` (kurumun yerel profilleri) →
    ``/usr/share`` (paketle gelenler) → kullanıcı dizini (G-16).
    """
    cevre = os.environ.get("POK_PROFIL_DIZINI")
    if cevre:
        return [Path(p) for p in cevre.split(os.pathsep) if p]
    return [*temel_arama_dizinleri(), kullanici_profil_dizini()]


def gunluk_dizini() -> Path:
    return Path("/var/log") / UYGULAMA_ADI


def yardimci_yolu() -> Path:
    """pkexec ile çalıştırılacak yetkili yardımcı (Mahmut'un bileşeni)."""
    cevre = os.environ.get("POK_YARDIMCI")
    if cevre:
        return Path(cevre)
    if _kaynaktan_mi():
        return _KAYNAK_KOKU / "bin" / "pardus-ortam-kurucu-yardimci"
    return Path("/usr/libexec") / f"{UYGULAMA_ADI}-yardimci"
