"""İlerleme sayfası (G-05).

Yetkili yardımcı ayrı bir süreçte çalışır; olayları okuyan döngü ayrı bir
iş parçacığındadır ve arayüzü yalnızca ``GLib.idle_add`` ile günceller.
Böylece uzun süren kurulum sırasında pencere donmaz (işlevsel olmayan
gereksinim: "arayüz kurulum sırasında donmamalı").
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..cekirdek.modeller import AdimDurumu, Plan, Profil  # noqa: E402
from ..cekirdek.olaylar import Olay  # noqa: E402
from ..cekirdek.oturumlar import OturumKaydi  # noqa: E402
from ..cekirdek.takipci import KurulumTakipcisi  # noqa: E402
from ..cekirdek.yardimci_istemci import (  # noqa: E402
    YardimciHatasi,
    geri_alma_olaylari,
    olaylari_akit,
)
from ..i18n import _  # noqa: E402
from .ogeler import adim_satiri  # noqa: E402

#: Günlük görünümünde tutulacak en fazla satır sayısı.
GUNLUK_SINIRI = 2000


class Ilerleme:
    """Olay akışını ilerleme çubuğuna, adım listesine ve günlüğe bağlar."""

    def __init__(self, insaci: Gtk.Builder, bitti: Callable[[KurulumTakipcisi], None]) -> None:
        self._bitti_geri_cagrisi = bitti
        self.baslik: Gtk.Label = insaci.get_object("ilerleme_baslik")
        self.cubuk: Gtk.ProgressBar = insaci.get_object("ilerleme_cubugu")
        self.durum: Gtk.Label = insaci.get_object("ilerleme_durum")
        self.adim_listesi: Gtk.ListBox = insaci.get_object("ilerleme_adimlari")
        self.gunluk_goruntusu: Gtk.TextView = insaci.get_object("gunluk_goruntusu")
        self.gunluk_acici: Gtk.Expander = insaci.get_object("gunluk_acici")

        self.takipci: KurulumTakipcisi | None = None
        self._is_parcasi: threading.Thread | None = None

    # -- başlatma --------------------------------------------------------
    def baslat(self, plan: Plan, sahte: bool | None = None) -> None:
        """Kurulumu başlatır. Arayüz iş parçacığından çağrılır."""
        self._baslat(
            KurulumTakipcisi(plan),
            lambda: olaylari_akit(plan, sahte=sahte),
            _("Deneme kipi sürüyor…") if plan.deneme else _("Kurulum sürüyor…"),
        )

    def geri_almayi_baslat(
        self, kayit: OturumKaydi, deneme: bool, sahte: bool | None = None
    ) -> None:
        """Bir oturumun geri alınmasını başlatır (G-17)."""
        plan = Plan(profil=Profil(kimlik=kayit.profil, ad=kayit.profil_adi), deneme=deneme)
        self._baslat(
            KurulumTakipcisi(plan, adimlar=kayit.geri_alma_adimlari()),
            lambda: geri_alma_olaylari(kayit, deneme=deneme, sahte=sahte),
            _("Geri alma sürüyor…"),
        )

    def _baslat(
        self,
        takipci: KurulumTakipcisi,
        uretec: Callable[[], Iterator[Olay]],
        baslik: str,
    ) -> None:
        plan = takipci.plan
        self.takipci = takipci
        self.baslik.set_text(baslik)
        self.durum.set_text(
            _("Ne yapılacağı hesaplanıyor…")
            if plan.deneme
            else _("Yetkilendirme bekleniyor…")
        )
        self.cubuk.set_fraction(0.0)
        self.cubuk.set_text("0%")
        self._gunlugu_temizle()
        self._adimlari_ciz()

        self._is_parcasi = threading.Thread(
            target=self._okuma_dongusu, args=(uretec,), daemon=True
        )
        self._is_parcasi.start()

    # -- ayrı iş parçacığı ----------------------------------------------
    def _okuma_dongusu(self, uretec: Callable[[], Iterator[Olay]]) -> None:
        try:
            for olay in uretec():
                GLib.idle_add(self._olayi_isle, olay)
        except YardimciHatasi as hata:
            GLib.idle_add(self._olayi_isle, Olay("hata", {"ileti": str(hata)}))
            GLib.idle_add(
                self._olayi_isle,
                Olay("bitti", {"durum": "basarisiz", "ileti": str(hata)}),
            )

    # -- arayüz iş parçacığı --------------------------------------------
    def _olayi_isle(self, olay) -> bool:
        if self.takipci is None:
            return False
        onceki_adim_sayisi = len(self.takipci.adimlar)
        self.takipci.isle(olay)

        if olay.tur in ("adim_basladi", "adim_bitti") or len(
            self.takipci.adimlar
        ) != onceki_adim_sayisi:
            self._adimlari_ciz()

        self.cubuk.set_fraction(self.takipci.toplam_yuzde / 100.0)
        self.cubuk.set_text(f"{self.takipci.toplam_yuzde:.0f}%")

        etkin = self.takipci.etkin_adim
        if etkin is not None:
            metin = etkin.baslik
            if etkin.ileti:
                metin = f"{metin}: {etkin.ileti}"
            elif etkin.ayrinti:
                metin = f"{metin}: {etkin.ayrinti}"
            self.durum.set_text(metin)

        if olay.tur == "gunluk":
            self._gunluge_ekle(str(olay.veri.get("satir", "")))
        elif olay.tur == "hata":
            self._gunluge_ekle(_("HATA: ") + olay.ileti)
            self.gunluk_acici.set_expanded(True)

        if olay.tur == "bitti":
            self.durum.set_text(_("Tamamlandı."))
            self._bitti_geri_cagrisi(self.takipci)
        return False

    def _adimlari_ciz(self) -> None:
        for cocuk in self.adim_listesi.get_children():
            self.adim_listesi.remove(cocuk)
        if self.takipci is None:
            return
        for adim in self.takipci.adimlar:
            self.adim_listesi.add(
                adim_satiri(adim.baslik, adim.ayrinti, adim.durum, adim.ileti)
            )
        self.adim_listesi.show_all()

    def _gunlugu_temizle(self) -> None:
        self.gunluk_goruntusu.get_buffer().set_text("")

    def _gunluge_ekle(self, satir: str) -> None:
        if not satir:
            return
        tampon = self.gunluk_goruntusu.get_buffer()
        if tampon.get_line_count() > GUNLUK_SINIRI:
            bas = tampon.get_start_iter()
            kes = tampon.get_iter_at_line(tampon.get_line_count() - GUNLUK_SINIRI // 2)
            tampon.delete(bas, kes)
        tampon.insert(tampon.get_end_iter(), satir + "\n")
        # Son satırı görünür tut
        isaret = tampon.create_mark(None, tampon.get_end_iter(), False)
        self.gunluk_goruntusu.scroll_to_mark(isaret, 0.0, False, 0.0, 0.0)
        tampon.delete_mark(isaret)

    @property
    def calisiyor(self) -> bool:
        if self.takipci is None:
            return False
        return not self.takipci.bitti

    @property
    def basarisiz_adim_var(self) -> bool:
        if self.takipci is None:
            return False
        return any(a.durum is AdimDurumu.BASARISIZ for a in self.takipci.adimlar)
