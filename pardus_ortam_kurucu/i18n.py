"""Çeviri altyapısı (G-18).

Kaynak kodundaki dizeler Türkçedir; ``po/en.po`` bunları İngilizceye
çevirir, ``po/tr.po`` kimlik çevirisi olarak tutulur. Böylece çeviri
bulunamazsa arayüz Türkçe kalır.

Kullanım::

    from pardus_ortam_kurucu.i18n import _, C_, cevirileri_baslat

    cevirileri_baslat()
    print(_("Kurulum tamamlandı"))
"""

from __future__ import annotations

import gettext
import locale
import os

from .yollar import CEVIRI_ALANI, ceviri_dizini

_ceviri: gettext.NullTranslations = gettext.NullTranslations()
_baslatildi = False


def cevirileri_baslat(dil: str | None = None) -> gettext.NullTranslations:
    """gettext'i kurar. ``dil`` verilirse (ör. ``"en"``) o dili zorlar.

    GtkBuilder (Glade) dosyalarındaki ``translatable="yes"`` dizeleri C
    kütüphanesi tarafından çevrildiği için ``bindtextdomain`` da ayarlanır.
    """
    global _ceviri, _baslatildi

    kok = str(ceviri_dizini())
    diller = None
    if dil:
        diller = [dil]
        # Glade dosyalarındaki dizeler için C kütüphanesi de yönlendirilsin.
        for anahtar in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
            os.environ[anahtar] = dil

    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass  # sistemde yerel ayar üretilmemişse arayüz Türkçe kalır

    for modul in (locale, gettext):
        bagla = getattr(modul, "bindtextdomain", None)
        ayarla = getattr(modul, "textdomain", None)
        if bagla:
            bagla(CEVIRI_ALANI, kok)
        if ayarla:
            ayarla(CEVIRI_ALANI)

    _ceviri = gettext.translation(
        CEVIRI_ALANI, localedir=kok, languages=diller, fallback=True
    )
    _baslatildi = True
    return _ceviri


def _(metin: str) -> str:
    """Tek dizeyi çevirir."""
    if not _baslatildi:
        cevirileri_baslat()
    return _ceviri.gettext(metin)


def N_(metin: str) -> str:
    """Çeviriyi geciktirir (modül düzeyinde sabitler için işaretleme)."""
    return metin


def C_(baglam: str, metin: str) -> str:
    """Bağlamlı çeviri (``pgettext``)."""
    if not _baslatildi:
        cevirileri_baslat()
    return _ceviri.pgettext(baglam, metin)


def ngettext(tekil: str, cogul: str, sayi: int) -> str:
    """Çoğul biçim."""
    if not _baslatildi:
        cevirileri_baslat()
    return _ceviri.ngettext(tekil, cogul, sayi)


def kullanilabilir_diller() -> list[str]:
    """Derlenmiş ``.mo`` dosyası bulunan diller."""
    kok = ceviri_dizini()
    bulunan = []
    if kok.is_dir():
        for yol in sorted(kok.glob(f"*/LC_MESSAGES/{CEVIRI_ALANI}.mo")):
            bulunan.append(yol.parent.parent.name)
    return bulunan
