"""Profil listesi sayfası (G-01).

``/usr/share/pardus-ortam-kurucu/profiller/`` altındaki her profil için
simge, ad ve kısa açıklama içeren bir düğme gösterir.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, Gtk  # noqa: E402

from ..cekirdek.modeller import Profil  # noqa: E402
from ..cekirdek.profil import profilleri_yukle  # noqa: E402
from ..i18n import _  # noqa: E402
from ..yollar import arayuz_dosyasi, profil_dizinleri  # noqa: E402

#: Profil kimliğine göre yedek simge adları (profil kendi simgesini
#: vermezse kullanılır).
VARSAYILAN_SIMGELER = {
    "hastane": "applications-science",
    "ofis": "applications-office",
    "akilli-tahta": "video-display",
    "akilli_tahta": "video-display",
    "okul-laboratuvari": "applications-education",
    "yazilim-gelistirme": "applications-development",
}
GENEL_SIMGE = "application-x-executable"


class ProfilListesi:
    """FlowBox'ı profil düğmeleriyle doldurur."""

    def __init__(self, insaci: Gtk.Builder, secildi: Callable[[Profil], None]) -> None:
        self._secildi = secildi
        self.kutu: Gtk.FlowBox = insaci.get_object("profil_kutusu")
        self.hata_cubugu: Gtk.InfoBar = insaci.get_object("profil_hata_cubugu")
        self.hata_etiketi: Gtk.Label = insaci.get_object("profil_hata_etiketi")
        self.dizin_etiketi: Gtk.Label = insaci.get_object("profil_dizin_etiketi")
        self.profiller: list[Profil] = []

    # -- yükleme ---------------------------------------------------------
    def yenile(self) -> None:
        for cocuk in self.kutu.get_children():
            self.kutu.remove(cocuk)

        self.profiller, hatalar = profilleri_yukle()
        for profil in self.profiller:
            self.kutu.add(self._dugme(profil))
        self.kutu.show_all()

        if not self.profiller:
            bos = Gtk.Label(
                label=_("Hiç profil bulunamadı. Profiller şu dizinlerde aranıyor:\n{0}").format(
                    "\n".join(str(d) for d in profil_dizinleri())
                ),
                wrap=True,
            )
            bos.get_style_context().add_class("dim-label")
            bos.show()
            self.kutu.add(bos)

        if hatalar:
            self.hata_etiketi.set_text(
                _("Okunamayan profil dosyaları:\n") +
                "\n".join(f"• {yol}: {ileti}" for yol, ileti in hatalar)
            )
            self.hata_cubugu.set_no_show_all(False)
            self.hata_cubugu.show_all()
        else:
            self.hata_cubugu.hide()

        dizinler = ", ".join(str(d) for d in profil_dizinleri())
        self.dizin_etiketi.set_text(_("Profil dizini: {0}").format(dizinler))
        self.dizin_etiketi.set_tooltip_text(dizinler)

    # -- tek düğme -------------------------------------------------------
    def _dugme(self, profil: Profil) -> Gtk.Widget:
        insaci = Gtk.Builder()
        insaci.add_from_file(str(arayuz_dosyasi("profil_dugmesi.ui")))
        dugme: Gtk.Button = insaci.get_object("profil_dugmesi")
        insaci.get_object("profil_adi").set_text(profil.ad)
        insaci.get_object("profil_aciklamasi").set_text(profil.aciklama)

        etiketler = []
        if profil.kapali_lisansli:
            etiketler.append(_("kapalı lisanslı paket içerir"))
        if profil.kullanici_profili:
            etiketler.append(_("sistem dışı profil"))
        if etiketler:
            etiket: Gtk.Label = insaci.get_object("profil_etiketi")
            etiket.set_text(" · ".join(etiketler))
            etiket.set_no_show_all(False)
            etiket.show()

        self._simgeyi_ata(insaci.get_object("profil_simgesi"), profil)
        dugme.set_tooltip_text(profil.aciklama or profil.ad)
        dugme.connect("clicked", lambda _d: self._secildi(profil))
        return dugme

    def _simgeyi_ata(self, gorsel: Gtk.Image, profil: Profil) -> None:
        if profil.simge:
            yol = Path(profil.simge)
            if not yol.is_absolute():
                yol = profil.kaynak_dizin / profil.simge
            if yol.is_file():
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(str(yol), 48, 48)
                except Exception:
                    pixbuf = None
                if pixbuf is not None:
                    gorsel.set_from_pixbuf(pixbuf)
                    return
            if Gtk.IconTheme.get_default().has_icon(profil.simge):
                gorsel.set_from_icon_name(profil.simge, Gtk.IconSize.DIALOG)
                return
        ad = VARSAYILAN_SIMGELER.get(profil.kimlik, GENEL_SIMGE)
        if not Gtk.IconTheme.get_default().has_icon(ad):
            ad = GENEL_SIMGE
        gorsel.set_from_icon_name(ad, Gtk.IconSize.DIALOG)
