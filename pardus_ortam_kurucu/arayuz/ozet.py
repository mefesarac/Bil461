"""Özet sayfası (G-09).

Kurulum bittiğinde başarılı / atlanan / başarısız adımları ve günlük
dosyasının yolunu gösterir.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ..cekirdek.takipci import KurulumTakipcisi  # noqa: E402
from ..i18n import _  # noqa: E402
from .ogeler import adim_satiri, simge_sec  # noqa: E402


class Ozet:
    def __init__(self, insaci: Gtk.Builder) -> None:
        self.simge: Gtk.Image = insaci.get_object("ozet_simgesi")
        self.baslik: Gtk.Label = insaci.get_object("ozet_baslik")
        self.sayilar: Gtk.Label = insaci.get_object("ozet_sayilar")
        self.liste: Gtk.ListBox = insaci.get_object("ozet_adimlari")
        self.gunluk_etiketi: Gtk.Label = insaci.get_object("ozet_gunluk_etiketi")
        self.gunluk_dugmesi: Gtk.Button = insaci.get_object("gunluk_dugmesi")
        self.gunluk_yolu: Path | None = None

        self.gunluk_dugmesi.connect("clicked", lambda _d: self.gunlugu_ac())

    def _simgeyi_ata(self, *adaylar: str) -> None:
        self.simge.set_from_icon_name(simge_sec(*adaylar), Gtk.IconSize.DIALOG)
        self.simge.set_pixel_size(48)

    def doldur(self, takipci: KurulumTakipcisi, geri_alma: bool = False) -> None:
        ozet = takipci.ozet

        if ozet.iptal:
            self._simgeyi_ata("dialog-information-symbolic", "dialog-information")
            self.baslik.set_text(
                _("Geri alma iptal edildi") if geri_alma else _("Kurulum iptal edildi")
            )
        elif geri_alma and ozet.tamam and ozet.deneme:
            self._simgeyi_ata("emblem-ok-symbolic", "object-select-symbolic", "gtk-ok")
            self.baslik.set_text(_("Geri alma denemesi tamamlandı; sistemde hiçbir şey değişmedi"))
        elif geri_alma and ozet.tamam:
            self._simgeyi_ata("emblem-ok-symbolic", "object-select-symbolic", "gtk-ok")
            self.baslik.set_text(
                _("{0} profilinin değişiklikleri geri alındı").format(takipci.plan.profil.ad)
            )
        elif geri_alma:
            self._simgeyi_ata("dialog-error-symbolic", "dialog-error")
            self.baslik.set_text(_("Geri alma tamamlanamadı"))
        elif ozet.tamam and ozet.deneme:
            self._simgeyi_ata("emblem-ok-symbolic", "object-select-symbolic", "gtk-ok")
            self.baslik.set_text(_("Deneme tamamlandı; sistemde hiçbir şey değişmedi"))
        elif ozet.tamam:
            self._simgeyi_ata("emblem-ok-symbolic", "object-select-symbolic", "gtk-ok")
            self.baslik.set_text(
                _("{0} hazır").format(takipci.plan.profil.ad)
            )
        else:
            self._simgeyi_ata("dialog-error-symbolic", "dialog-error")
            self.baslik.set_text(_("Kurulum tamamlanamadı"))

        satirlar = [
            _("Başarılı: {0}").format(ozet.basarili),
            _("Atlanan: {0}").format(ozet.atlandi),
            _("Başarısız: {0}").format(ozet.basarisiz),
        ]
        metin = "   ".join(satirlar)
        if ozet.hata_iletisi:
            metin += "\n" + _("Hata: {0}").format(ozet.hata_iletisi)
        if ozet.oturum and ozet.tamam and not ozet.deneme and not geri_alma:
            metin += "\n" + _(
                "Bu kurulum menüdeki \"Geçmiş kurulumlar\" bölümünden geri alınabilir."
            )
        if ozet.sahte:
            metin += "\n" + _(
                "Yetkili yardımcı kurulu olmadığı için benzetim kipinde çalışıldı; "
                "sistemde değişiklik yapılmadı."
            )
        self.sayilar.set_text(metin)

        for cocuk in self.liste.get_children():
            self.liste.remove(cocuk)
        for adim in takipci.adimlar:
            self.liste.add(adim_satiri(adim.baslik, adim.ayrinti, adim.durum, adim.ileti))
        self.liste.show_all()

        self.gunluk_yolu = Path(ozet.gunluk) if ozet.gunluk else None
        if self.gunluk_yolu:
            self.gunluk_etiketi.set_text(_("Günlük: {0}").format(self.gunluk_yolu))
            self.gunluk_etiketi.set_tooltip_text(str(self.gunluk_yolu))
            self.gunluk_dugmesi.set_sensitive(True)
        else:
            self.gunluk_etiketi.set_text("")
            self.gunluk_dugmesi.set_sensitive(False)

    def gunlugu_ac(self) -> None:
        """Günlük dosyasını varsayılan uygulamayla açar."""
        if not self.gunluk_yolu:
            return
        try:
            Gtk.show_uri_on_window(None, self.gunluk_yolu.as_uri(), 0)
        except Exception:
            try:
                subprocess.Popen(["xdg-open", str(self.gunluk_yolu)])
            except OSError:
                pass
