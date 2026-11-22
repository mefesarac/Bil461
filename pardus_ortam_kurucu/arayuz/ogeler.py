"""Arayüzde tekrar eden küçük parçalar.

Glade'de tanımlanamayan, sayısı çalışma anında belli olan satırlar
(paket satırı, adım satırı, bölüm başlığı) burada üretilir.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..cekirdek.modeller import AdimDurumu  # noqa: E402
from ..i18n import N_, _  # noqa: E402


def simge_sec(*adaylar: str) -> str:
    """Simge temasında bulunan ilk adı döndürür.

    Pardus'un GNOME ve XFCE masaüstleri farklı simge temaları kullanıyor;
    birinde olan bir simge diğerinde olmayabiliyor. Bulunamayan simge adı
    GTK'da "bozuk resim" kutusu olarak çizildiği için burada sırayla
    deneyip ilk bulunanı kullanıyoruz.
    """
    tema = Gtk.IconTheme.get_default()
    for ad in adaylar:
        if tema.has_icon(ad):
            return ad
    return adaylar[-1]


#: Adım durumu -> (simge adayları, CSS sınıfı)
DURUM_SIMGELERI = {
    AdimDurumu.BEKLIYOR: (("content-loading-symbolic", "document-open-recent"), None),
    AdimDurumu.CALISIYOR: (("content-loading-symbolic", "document-open-recent"), None),
    AdimDurumu.BASARILI: (("emblem-ok-symbolic", "object-select-symbolic", "gtk-ok"), "success"),
    AdimDurumu.ATLANDI: (("media-skip-forward-symbolic", "go-next"), "dim-label"),
    AdimDurumu.BASARISIZ: (("dialog-error-symbolic", "dialog-error"), "error"),
}

#: Durum adları: çeviri *kullanıldığı anda* yapılmalı (modül yüklenirken
#: gettext henüz kurulmamış ya da dil değişmiş olabilir).
_DURUM_ADLARI = {
    AdimDurumu.BEKLIYOR: N_("bekliyor"),
    AdimDurumu.CALISIYOR: N_("çalışıyor"),
    AdimDurumu.BASARILI: N_("başarılı"),
    AdimDurumu.ATLANDI: N_("atlandı"),
    AdimDurumu.BASARISIZ: N_("başarısız"),
}


def durum_adi(durum: AdimDurumu) -> str:
    return _(_DURUM_ADLARI[durum])


def bolum(baslik: str, alt_baslik: str = "") -> tuple[Gtk.Box, Gtk.Box]:
    """Başlıklı bir bölüm kabı döndürür: (kap, içeriğin eklenecek kutusu)."""
    kap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    etiket = Gtk.Label(xalign=0.0)
    etiket.set_markup(f"<b>{GLib.markup_escape_text(baslik)}</b>")
    kap.pack_start(etiket, False, False, 0)
    if alt_baslik:
        alt = Gtk.Label(label=alt_baslik, xalign=0.0, wrap=True)
        alt.get_style_context().add_class("dim-label")
        kap.pack_start(alt, False, False, 0)
    cerceve = Gtk.Frame()
    liste = Gtk.ListBox()
    liste.set_selection_mode(Gtk.SelectionMode.NONE)
    cerceve.add(liste)
    kap.pack_start(cerceve, False, False, 0)
    kap.show_all()
    return kap, liste


def basit_satir(metin: str, ikincil: str = "", simge: str | None = None,
                sinif: str | None = None) -> Gtk.ListBoxRow:
    """Tek satırlık liste öğesi."""
    satir = Gtk.ListBoxRow()
    satir.set_activatable(False)
    kutu = Gtk.Box(spacing=8)
    kutu.set_margin_start(8)
    kutu.set_margin_end(8)
    kutu.set_margin_top(6)
    kutu.set_margin_bottom(6)
    if simge:
        gorsel = Gtk.Image.new_from_icon_name(simge, Gtk.IconSize.BUTTON)
        if sinif:
            gorsel.get_style_context().add_class(sinif)
        kutu.pack_start(gorsel, False, False, 0)
    etiket = Gtk.Label(label=metin, xalign=0.0)
    etiket.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
    kutu.pack_start(etiket, True, True, 0)
    if ikincil:
        yan = Gtk.Label(label=ikincil, xalign=1.0)
        yan.get_style_context().add_class("dim-label")
        kutu.pack_start(yan, False, False, 0)
    satir.add(kutu)
    satir.show_all()
    return satir


def adim_satiri(baslik: str, ayrinti: str, durum: AdimDurumu,
                ileti: str = "") -> Gtk.ListBoxRow:
    """İlerleme ve özet ekranlarının paylaştığı adım satırı."""
    adaylar, sinif = DURUM_SIMGELERI[durum]
    simge = simge_sec(*adaylar)
    metin = baslik
    if ayrinti:
        metin = f"{baslik}: {ayrinti}"
    yan = ileti or durum_adi(durum)
    return basit_satir(metin, yan, simge, sinif)


def bos_satir(metin: str) -> Gtk.ListBoxRow:
    satir = basit_satir(metin)
    for cocuk in satir.get_child().get_children():
        cocuk.get_style_context().add_class("dim-label")
    return satir
