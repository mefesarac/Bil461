"""Ana pencere: sayfalar arası geçiş ve ortak durum.

Kullanılabilirlik gereksinimi "en fazla üç tıklama": profil seç →
önizlemeyi gör → onayla.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .. import __surum__  # noqa: E402
from pathlib import Path  # noqa: E402

from ..cekirdek.modeller import Plan, Profil  # noqa: E402
from ..cekirdek.oturumlar import OturumKaydi  # noqa: E402
from ..cekirdek.profil import ProfilHatasi, kullanici_profili_oku  # noqa: E402
from ..cekirdek.takipci import KurulumTakipcisi  # noqa: E402
from ..i18n import _, kullanilabilir_diller  # noqa: E402
from ..yollar import arayuz_dosyasi  # noqa: E402
from .gecmis import GecmisPenceresi  # noqa: E402
from .ilerleme import Ilerleme  # noqa: E402
from .onizleme import Onizleme  # noqa: E402
from .ozet import Ozet  # noqa: E402
from .profil_listesi import ProfilListesi  # noqa: E402

SAYFA_PROFILLER = "profiller"
SAYFA_ONIZLEME = "onizleme"
SAYFA_ILERLEME = "ilerleme"
SAYFA_OZET = "ozet"


class AnaPencere:
    """Glade'den yüklenen pencereyi ve sayfa denetçilerini bağlar."""

    def __init__(self, uygulama: Gtk.Application, sahte_yardimci: bool | None = None) -> None:
        self.uygulama = uygulama
        self._sahte_yardimci = sahte_yardimci
        self.plan: Plan | None = None
        self._geri_alma_suruyor = False

        self.insaci = Gtk.Builder()
        self.insaci.set_translation_domain("pardus-ortam-kurucu")
        self.insaci.add_from_file(str(arayuz_dosyasi("ana_pencere.ui")))

        self.pencere: Gtk.ApplicationWindow = self.insaci.get_object("ana_pencere")
        self.pencere.set_application(uygulama)
        self.yigin: Gtk.Stack = self.insaci.get_object("yigin")
        self.baslik_cubugu: Gtk.HeaderBar = self.insaci.get_object("baslik_cubugu")
        self.geri_dugmesi: Gtk.Button = self.insaci.get_object("geri_dugmesi")

        self.profil_listesi = ProfilListesi(self.insaci, self._profil_secildi)
        self.onizleme = Onizleme(self.insaci, self._plan_degisti)
        self.ilerleme = Ilerleme(self.insaci, self._kurulum_bitti)
        self.ozet = Ozet(self.insaci)

        self._menuyu_kur()
        self._sinyalleri_bagla()
        self.profil_listesi.yenile()
        self._sayfaya_git(SAYFA_PROFILLER)

    # -- kurulum ---------------------------------------------------------
    def _sinyalleri_bagla(self) -> None:
        self.insaci.get_object("yenile_dugmesi").connect(
            "clicked", lambda _d: self.profil_listesi.yenile()
        )
        self.insaci.get_object("profil_dosyasi_dugmesi").connect(
            "clicked", lambda _d: self._profil_dosyasi_sec()
        )
        self.insaci.get_object("vazgec_dugmesi").connect(
            "clicked", lambda _d: self._sayfaya_git(SAYFA_PROFILLER)
        )
        self.insaci.get_object("kur_dugmesi").connect("clicked", self._kur_tiklandi)
        self.insaci.get_object("basa_don_dugmesi").connect(
            "clicked", lambda _d: self._basa_don()
        )
        self.insaci.get_object("kapat_dugmesi").connect(
            "clicked", lambda _d: self.pencere.close()
        )
        self.geri_dugmesi.connect("clicked", lambda _d: self._geri())
        self.pencere.connect("delete-event", self._kapatiliyor)

    def _menuyu_kur(self) -> None:
        menu = Gio.Menu()
        dil_menusu = Gio.Menu()
        dil_menusu.append(_("Sistem dili"), "pencere.dil::")
        for kod in kullanilabilir_diller():
            dil_menusu.append(kod, f"pencere.dil::{kod}")
        menu.append(_("Geçmiş kurulumlar…"), "pencere.gecmis")
        menu.append(_("Profil dosyası aç…"), "pencere.profil_dosyasi")
        menu.append_submenu(_("Dil"), dil_menusu)
        menu.append(_("Hakkında"), "pencere.hakkinda")

        eylemler = Gio.SimpleActionGroup()
        hakkinda = Gio.SimpleAction.new("hakkinda", None)
        hakkinda.connect("activate", lambda *_a: self._hakkinda_goster())
        eylemler.add_action(hakkinda)
        gecmis = Gio.SimpleAction.new("gecmis", None)
        gecmis.connect("activate", lambda *_a: self._gecmisi_goster())
        eylemler.add_action(gecmis)
        profil_dosyasi = Gio.SimpleAction.new("profil_dosyasi", None)
        profil_dosyasi.connect("activate", lambda *_a: self._profil_dosyasi_sec())
        eylemler.add_action(profil_dosyasi)
        dil = Gio.SimpleAction.new("dil", GLib.VariantType.new("s"))
        dil.connect("activate", self._dil_secildi)
        eylemler.add_action(dil)
        self.pencere.insert_action_group("pencere", eylemler)

        self.insaci.get_object("menu_dugmesi").set_menu_model(menu)

    # -- sayfa geçişleri -------------------------------------------------
    def _sayfaya_git(self, ad: str) -> None:
        self.yigin.set_visible_child_name(ad)
        alt_basliklar = {
            SAYFA_PROFILLER: _("Kullanım alanını seçin"),
            SAYFA_ONIZLEME: _("Kurulumdan önce gözden geçirin"),
            SAYFA_ILERLEME: _("İşlem sürüyor"),
            SAYFA_OZET: _("Özet"),
        }
        self.baslik_cubugu.set_subtitle(alt_basliklar.get(ad, ""))
        self.geri_dugmesi.set_visible(ad == SAYFA_ONIZLEME)

    def _geri(self) -> None:
        if self.yigin.get_visible_child_name() == SAYFA_ONIZLEME:
            self._sayfaya_git(SAYFA_PROFILLER)

    def _basa_don(self) -> None:
        self.profil_listesi.yenile()
        self._sayfaya_git(SAYFA_PROFILLER)

    # -- geri çağrılar ---------------------------------------------------
    def _profil_secildi(self, profil: Profil) -> None:
        self.onizleme.profili_goster(profil)
        self._sayfaya_git(SAYFA_ONIZLEME)

    def _plan_degisti(self, plan: Plan) -> None:
        self.plan = plan

    def _kur_tiklandi(self, _dugme: Gtk.Button) -> None:
        if self.plan is None:
            return
        if not self.plan.baslatilabilir:
            self._uyari_gosterge(
                _("Kurulum başlatılamıyor"),
                "\n".join(
                    f"• {o.baslik}: {o.ileti}" for o in self.plan.engelleyici_onkosullar
                ),
            )
            return
        self._geri_alma_suruyor = False
        self._sayfaya_git(SAYFA_ILERLEME)
        self.ilerleme.baslat(self.plan, sahte=self._sahte_yardimci)

    def _kurulum_bitti(self, takipci: KurulumTakipcisi) -> None:
        self.ozet.doldur(takipci, geri_alma=self._geri_alma_suruyor)
        self._sayfaya_git(SAYFA_OZET)

    # -- sistem dışı profil (G-16) ---------------------------------------
    def _profil_dosyasi_sec(self) -> None:
        if self.ilerleme.calisiyor:
            return
        secici = Gtk.FileChooserNative.new(
            _("Profil dosyası seçin"),
            self.pencere,
            Gtk.FileChooserAction.OPEN,
            _("Aç"),
            _("Vazgeç"),
        )
        suzgec = Gtk.FileFilter()
        suzgec.set_name(_("Profil dosyaları (*.yaml)"))
        suzgec.add_pattern("*.yaml")
        suzgec.add_pattern("*.yml")
        secici.add_filter(suzgec)
        yanit = secici.run()
        yol = secici.get_filename() if yanit == Gtk.ResponseType.ACCEPT else None
        secici.destroy()
        if not yol:
            return
        try:
            profil = kullanici_profili_oku(Path(yol))
        except ProfilHatasi as hata:
            self._uyari_gosterge(_("Profil dosyası kullanılamıyor"), str(hata))
            return
        self._profil_secildi(profil)

    # -- geçmiş ve geri alma (G-17) --------------------------------------
    def _gecmisi_goster(self) -> None:
        if self.ilerleme.calisiyor:
            self._uyari_gosterge(
                _("Kurulum sürüyor"), _("Geçmişi görmek için işlemin bitmesini bekleyin.")
            )
            return
        GecmisPenceresi(self.pencere, self._geri_almayi_baslat).goster()

    def _geri_almayi_baslat(self, kayit: OturumKaydi, deneme: bool) -> None:
        self._geri_alma_suruyor = True
        self._sayfaya_git(SAYFA_ILERLEME)
        self.ilerleme.geri_almayi_baslat(kayit, deneme, sahte=self._sahte_yardimci)

    # -- yardımcı pencereler ---------------------------------------------
    def _uyari_gosterge(self, baslik: str, govde: str) -> None:
        iletisim = Gtk.MessageDialog(
            transient_for=self.pencere,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.CLOSE,
            text=baslik,
        )
        if govde:
            iletisim.format_secondary_text(govde)
        iletisim.run()
        iletisim.destroy()

    def _hakkinda_goster(self) -> None:
        iletisim = Gtk.AboutDialog(transient_for=self.pencere, modal=True)
        iletisim.set_program_name(_("Pardus Ortam Kurucu"))
        iletisim.set_version(__surum__)
        iletisim.set_comments(
            _("Kullanım alanına göre tek tıkla bağımlılık ve yapılandırma kurulumu.")
        )
        iletisim.set_license_type(Gtk.License.GPL_3_0)
        iletisim.set_logo_icon_name("system-software-install")
        iletisim.set_authors(["Mahmut Tosun", "Mehmet Efe Saraç", "Merve Gül Yıldız"])
        iletisim.run()
        iletisim.destroy()

    def _dil_secildi(self, _eylem, parametre) -> None:
        from ..i18n import cevirileri_baslat

        kod = parametre.get_string() or None
        cevirileri_baslat(kod)
        self._uyari_gosterge(
            _("Dil değiştirildi"),
            _("Yeni dilin tüm arayüze uygulanması için uygulamayı yeniden açın."),
        )

    def _kapatiliyor(self, *_a) -> bool:
        """Kurulum sürerken pencereyi kapatmayı onaylatır."""
        if not self.ilerleme.calisiyor:
            return False
        iletisim = Gtk.MessageDialog(
            transient_for=self.pencere,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text=_("Kurulum sürüyor. Pencereyi kapatmak istiyor musunuz?"),
        )
        iletisim.format_secondary_text(
            _("Yetkili yardımcı süreç çalışmaya devam eder; ilerlemeyi göremezsiniz.")
        )
        yanit = iletisim.run()
        iletisim.destroy()
        return yanit != Gtk.ResponseType.YES

    def goster(self) -> None:
        self.pencere.show_all()
        self.geri_dugmesi.set_visible(
            self.yigin.get_visible_child_name() == SAYFA_ONIZLEME
        )
