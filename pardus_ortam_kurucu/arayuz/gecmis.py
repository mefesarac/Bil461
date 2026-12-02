"""Geçmiş kurulumlar penceresi ve geri alma onayı (G-17).

Oturum kayıtları herkesin okuyabildiği dosyalar olduğu için liste root
olmadan gösterilir; geri alma ise kurulum gibi yetkili yardımcıda yapılır.
"""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..cekirdek.oturumlar import OturumKaydi, oturumlari_listele  # noqa: E402
from ..i18n import _  # noqa: E402


def _durum_metni(kayit: OturumKaydi) -> str:
    if kayit.geri_alindi:
        return _("geri alındı")
    return {
        "basarili": _("başarılı"),
        "basarisiz": _("başarısız"),
    }.get(kayit.durum, _("yarım kaldı"))


class GecmisPenceresi:
    """Oturumları listeler; seçilen oturum için geri alma isteğini iletir."""

    def __init__(
        self,
        ebeveyn: Gtk.Window,
        geri_al: Callable[[OturumKaydi, bool], None],
    ) -> None:
        self._geri_al = geri_al
        self.iletisim = Gtk.Dialog(
            title=_("Geçmiş kurulumlar"), transient_for=ebeveyn, modal=True
        )
        self.iletisim.set_default_size(640, 420)
        self.iletisim.add_button(_("Kapat"), Gtk.ResponseType.CLOSE)

        icerik = self.iletisim.get_content_area()
        icerik.set_spacing(8)
        icerik.set_border_width(12)
        aciklama = Gtk.Label(
            label=_(
                "Geri alma, oturumda kurulan paketleri kaldırır ve değişen "
                "yapılandırma dosyalarını eski hallerine döndürür. Kurulumdan "
                "sonra elle değiştirilen dosyalara dokunulmaz; betiklerin "
                "etkileri geri alınmaz."
            ),
            wrap=True,
            xalign=0.0,
        )
        aciklama.get_style_context().add_class("dim-label")
        icerik.pack_start(aciklama, False, False, 0)

        kaydirma = Gtk.ScrolledWindow()
        kaydirma.set_vexpand(True)
        self.liste = Gtk.ListBox()
        self.liste.set_selection_mode(Gtk.SelectionMode.NONE)
        kaydirma.add(self.liste)
        cerceve = Gtk.Frame()
        cerceve.add(kaydirma)
        icerik.pack_start(cerceve, True, True, 0)
        self._doldur()

    def _doldur(self) -> None:
        kayitlar = oturumlari_listele()
        if not kayitlar:
            etiket = Gtk.Label(label=_("Kayıtlı kurulum oturumu yok."), margin=24)
            etiket.get_style_context().add_class("dim-label")
            self.liste.add(etiket)
        for kayit in kayitlar:
            self.liste.add(self._satir(kayit))
        self.liste.show_all()

    def _satir(self, kayit: OturumKaydi) -> Gtk.ListBoxRow:
        satir = Gtk.ListBoxRow()
        satir.set_activatable(False)
        kutu = Gtk.Box(spacing=12, margin=8)
        metinler = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ust = Gtk.Label(xalign=0.0)
        ust.set_markup(
            f"<b>{GLib.markup_escape_text(kayit.profil_adi)}</b>  "
            f"{GLib.markup_escape_text(kayit.zaman_metni)}"
        )
        metinler.pack_start(ust, False, False, 0)
        alt = Gtk.Label(
            label=_("{0} · {1} paket, {2} dosya").format(
                _durum_metni(kayit),
                len(kayit.kurulan_paketler),
                len(kayit.dosyalar) + len(kayit.depo_dosyalari),
            ),
            xalign=0.0,
        )
        alt.get_style_context().add_class("dim-label")
        metinler.pack_start(alt, False, False, 0)
        kutu.pack_start(metinler, True, True, 0)

        dugme = Gtk.Button(label=_("Geri al…"))
        dugme.set_valign(Gtk.Align.CENTER)
        dugme.set_sensitive(kayit.geri_alinabilir)
        if not kayit.geri_alinabilir:
            dugme.set_tooltip_text(
                _("Bu oturum zaten geri alınmış.")
                if kayit.geri_alindi
                else _("Bu oturumda geri alınacak bir değişiklik yok.")
            )
        dugme.connect("clicked", lambda _d: self._onayla(kayit))
        kutu.pack_start(dugme, False, False, 0)
        satir.add(kutu)
        return satir

    def _onayla(self, kayit: OturumKaydi) -> None:
        """Ne geri alınacağını gösterip onay ister (G-03 ile aynı ilke)."""
        onay = Gtk.MessageDialog(
            transient_for=self.iletisim,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=_("{0} kurulumu geri alınsın mı?").format(kayit.profil_adi),
        )
        satirlar = []
        if kayit.kurulan_paketler:
            satirlar.append(
                _("Kaldırılacak paketler ({0}): {1}").format(
                    len(kayit.kurulan_paketler), ", ".join(kayit.kurulan_paketler)
                )
            )
        for dosya in [*kayit.dosyalar, *kayit.depo_dosyalari]:
            ne = _("yedekten geri yüklenecek") if dosya.yedek else _("silinecek")
            satirlar.append(f"• {dosya.hedef} ({ne})")
        if kayit.betikler:
            satirlar.append(
                _("Betiklerin yaptığı değişiklikler geri alınmaz: {0}").format(
                    ", ".join(kayit.betikler)
                )
            )
        onay.format_secondary_text("\n".join(satirlar))
        deneme = Gtk.CheckButton(label=_("Deneme kipi (hiçbir şeyi değiştirme)"))
        deneme.set_margin_start(12)
        onay.get_message_area().pack_start(deneme, False, False, 0)
        deneme.show()
        onay.add_button(_("Vazgeç"), Gtk.ResponseType.CANCEL)
        dugme = onay.add_button(_("Geri al"), Gtk.ResponseType.OK)
        dugme.get_style_context().add_class("destructive-action")
        yanit = onay.run()
        deneme_kipi = deneme.get_active()
        onay.destroy()
        if yanit == Gtk.ResponseType.OK:
            self.iletisim.destroy()
            self._geri_al(kayit, deneme_kipi)

    def goster(self) -> None:
        self.iletisim.show_all()
        self.iletisim.run()
        # Geri alma başlatıldıysa pencere zaten kapatıldı
        try:
            self.iletisim.destroy()
        except Exception:
            pass


__all__ = ["GecmisPenceresi"]
