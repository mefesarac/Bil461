"""Profil önizleme sayfası.

Kurulum *başlamadan önce* ne olacağını gösterir (G-02): hangi paket
kurulacak, hangisi zaten kurulu (G-12), hangi dosyanın üzerine yazılacak
(G-07), hangi betik çalışacak (G-06), hangi depo bileşeni açılacak (G-20),
hangi paket kapalı lisanslı (G-21) ve ön koşullar (G-15). Onay verilmeden
sistemde hiçbir şey değişmez (G-03).
"""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ..cekirdek.modeller import Plan, Profil  # noqa: E402
from ..cekirdek.plan import plan_olustur  # noqa: E402
from ..i18n import _, ngettext  # noqa: E402
from .ogeler import basit_satir, bolum, bos_satir, simge_sec  # noqa: E402


class Onizleme:
    """Önizleme sayfasını plan nesnesinden kurar."""

    def __init__(self, insaci: Gtk.Builder, plan_degisti: Callable[[Plan], None]) -> None:
        self._plan_degisti = plan_degisti
        self.bolumler: Gtk.Box = insaci.get_object("onizleme_bolumler")
        self.baslik: Gtk.Label = insaci.get_object("onizleme_baslik")
        self.aciklama: Gtk.Label = insaci.get_object("onizleme_aciklama")
        self.ozet_etiketi: Gtk.Label = insaci.get_object("onizleme_ozet_etiketi")
        self.uyari_cubugu: Gtk.InfoBar = insaci.get_object("onizleme_uyari_cubugu")
        self.uyari_etiketi: Gtk.Label = insaci.get_object("onizleme_uyari_etiketi")
        self.deneme_kutusu: Gtk.CheckButton = insaci.get_object("deneme_kutusu")
        self.kur_dugmesi: Gtk.Button = insaci.get_object("kur_dugmesi")

        self.profil: Profil | None = None
        self.plan: Plan | None = None
        self._secili_gruplar: set[str] = set()
        self._yenilemeyi_durdur = False

        self.deneme_kutusu.connect("toggled", lambda _d: self.plani_yenile())

    # -- dış arayüz ------------------------------------------------------
    def profili_goster(self, profil: Profil) -> None:
        """Profil seçildiğinde çağrılır; planı çıkarıp sayfayı doldurur."""
        self.profil = profil
        self._secili_gruplar = {g.kimlik for g in profil.istege_bagli if g.varsayilan}
        self.plani_yenile()

    def plani_yenile(self) -> None:
        if self.profil is None or self._yenilemeyi_durdur:
            return
        self.plan = plan_olustur(
            self.profil,
            secili_gruplar=sorted(self._secili_gruplar),
            deneme=self.deneme_kutusu.get_active(),
        )
        self._doldur(self.plan)
        self._plan_degisti(self.plan)

    # -- sayfanın kurulması ---------------------------------------------
    def _temizle(self) -> None:
        for cocuk in self.bolumler.get_children():
            self.bolumler.remove(cocuk)

    def _doldur(self, plan: Plan) -> None:
        self._temizle()
        profil = plan.profil

        self.baslik.set_text(profil.ad)
        self.aciklama.set_text(profil.aciklama)

        self._onkosullar_bolumu(plan)
        self._paketler_bolumu(plan)
        self._gruplar_bolumu(plan)
        self._depo_bolumu(plan)
        self._dosyalar_bolumu(plan)
        self._betikler_bolumu(plan)

        self._uyarilari_goster(plan)
        self._alt_cubugu_guncelle(plan)
        self.bolumler.show_all()

    def _onkosullar_bolumu(self, plan: Plan) -> None:
        sorunlular = [o for o in plan.onkosullar if not o.gecti]
        if not sorunlular:
            return
        kap, liste = bolum(_("Ön koşullar"))
        for onkosul in sorunlular:
            liste.add(
                basit_satir(
                    f"{onkosul.baslik} — {onkosul.ileti}" if onkosul.ileti else onkosul.baslik,
                    _("engelliyor") if onkosul.engelleyici else _("uyarı"),
                    simge_sec("dialog-error-symbolic", "dialog-error")
                    if onkosul.engelleyici
                    else simge_sec("dialog-warning-symbolic", "dialog-warning"),
                    "error" if onkosul.engelleyici else "warning",
                )
            )
        self.bolumler.pack_start(kap, False, False, 0)

    def _paketler_bolumu(self, plan: Plan) -> None:
        kurulacak = plan.kurulacak_paketler
        kap, liste = bolum(
            _("Kurulacak paketler ({0})").format(len(kurulacak)),
            _("Kapalı lisanslı paketler ayrıca işaretlenir.")
            if plan.kapali_lisanslilar
            else "",
        )
        for paket in kurulacak:
            etiketler = []
            if paket.kapali_lisans:
                etiketler.append(_("kapalı lisans"))
            if paket.grup:
                etiketler.append(_("grup: {0}").format(paket.grup))
            liste.add(
                basit_satir(
                    paket.ad,
                    " · ".join(etiketler),
                    simge_sec("dialog-warning-symbolic", "dialog-warning")
                    if paket.kapali_lisans
                    else simge_sec("package-x-generic", "application-x-executable"),
                    "warning" if paket.kapali_lisans else None,
                )
            )
        if not kurulacak:
            liste.add(bos_satir(_("Kurulacak yeni paket yok.")))
        self.bolumler.pack_start(kap, False, False, 0)

        kurulu = plan.kurulu_paketler
        if kurulu:
            kap2, liste2 = bolum(
                _("Zaten kurulu ({0})").format(len(kurulu)),
                _("Bu paketler atlanacak."),
            )
            liste2.add(basit_satir(", ".join(p.ad for p in kurulu)))
            self.bolumler.pack_start(kap2, False, False, 0)

        eksik = plan.bulunamayan_paketler
        if eksik:
            kap3, liste3 = bolum(
                _("Depoda bulunamayan ({0})").format(len(eksik)),
                _("Bu paketler için gereken depo bileşeni kapalı olabilir."),
            )
            for paket in eksik:
                liste3.add(
                    basit_satir(
                        paket.ad,
                        _("bulunamadı"),
                        simge_sec("dialog-warning-symbolic", "dialog-warning"),
                        "warning",
                    )
                )
            self.bolumler.pack_start(kap3, False, False, 0)

    def _gruplar_bolumu(self, plan: Plan) -> None:
        """İsteğe bağlı paket grupları: onay kutusuyla seçilir (G-13)."""
        if not plan.profil.istege_bagli:
            return
        kap, liste = bolum(
            _("İsteğe bağlı paket grupları"),
            _("Gerekmiyorsa seçmeyin; seçim listeyi hemen güncelliyor."),
        )
        for grup in plan.profil.istege_bagli:
            satir = Gtk.ListBoxRow()
            satir.set_activatable(False)
            kutu = Gtk.Box(spacing=8)
            kutu.set_margin_start(8)
            kutu.set_margin_end(8)
            kutu.set_margin_top(6)
            kutu.set_margin_bottom(6)
            onay = Gtk.CheckButton(label=grup.aciklama or grup.kimlik)
            onay.set_active(grup.kimlik in self._secili_gruplar)
            onay.connect("toggled", self._grup_degisti, grup.kimlik)
            kutu.pack_start(onay, True, True, 0)
            paketler = Gtk.Label(label=", ".join(grup.paketler), xalign=1.0)
            paketler.get_style_context().add_class("dim-label")
            paketler.set_ellipsize(3)
            kutu.pack_start(paketler, False, False, 0)
            satir.add(kutu)
            liste.add(satir)
        self.bolumler.pack_start(kap, False, False, 0)

    def _grup_degisti(self, dugme: Gtk.CheckButton, kimlik: str) -> None:
        if dugme.get_active():
            self._secili_gruplar.add(kimlik)
        else:
            self._secili_gruplar.discard(kimlik)
        self.plani_yenile()

    def _depo_bolumu(self, plan: Plan) -> None:
        if not plan.acilacak_bilesenler:
            return
        kap, liste = bolum(
            _("Açılacak depo bileşenleri"),
            _("Profil bu bileşenlere ihtiyaç duyuyor; onaylarsanız açılacak."),
        )
        for bilesen in plan.acilacak_bilesenler:
            liste.add(basit_satir(bilesen, "", simge_sec("folder-remote-symbolic", "folder")))
        self.bolumler.pack_start(kap, False, False, 0)

    def _dosyalar_bolumu(self, plan: Plan) -> None:
        degisecek = plan.degisecek_dosyalar
        ayni = [d for d in plan.dosyalar if d.ayni]
        if not plan.dosyalar:
            return
        kap, liste = bolum(
            _("Değişecek yapılandırma dosyaları ({0})").format(len(degisecek)),
            _("Üzerine yazılan dosyaların eski hali yedeklenir."),
        )
        for dosya in degisecek:
            liste.add(
                basit_satir(
                    str(dosya.hedef),
                    _("yedeklenecek") if dosya.hedef_var else _("yeni dosya"),
                    simge_sec("text-x-generic", "text-x-preview"),
                )
            )
        for dosya in ayni:
            liste.add(
                basit_satir(
                    str(dosya.hedef),
                    _("aynı, atlanacak"),
                    simge_sec("media-skip-forward-symbolic", "go-next"),
                    "dim-label",
                )
            )
        self.bolumler.pack_start(kap, False, False, 0)

    def _betikler_bolumu(self, plan: Plan) -> None:
        if not plan.betikler:
            return
        kap, liste = bolum(
            _("Çalışacak betikler ({0})").format(len(plan.betikler)),
            _("Betikler sırayla çalışır; biri hata verirse kurulum durur."),
        )
        for betik in plan.betikler:
            ne_zaman = (
                _("paket kurulumundan önce")
                if betik.tur.value == "betik_once"
                else _("paket kurulumundan sonra")
            )
            liste.add(
                basit_satir(betik.yol.name, ne_zaman, simge_sec("text-x-script", "text-x-generic"))
            )
        self.bolumler.pack_start(kap, False, False, 0)

    def _uyarilari_goster(self, plan: Plan) -> None:
        uyarilar = list(plan.uyarilar)
        if plan.kapali_lisanslilar:
            uyarilar.insert(
                0,
                _("Bu profil kapalı lisanslı paket içeriyor: {0}").format(
                    ", ".join(p.ad for p in plan.kapali_lisanslilar)
                ),
            )
        if uyarilar:
            self.uyari_etiketi.set_text("\n".join(f"• {u}" for u in uyarilar))
            self.uyari_cubugu.set_message_type(Gtk.MessageType.WARNING)
            self.uyari_cubugu.set_no_show_all(False)
            self.uyari_cubugu.show_all()
        else:
            self.uyari_cubugu.hide()

    def _alt_cubugu_guncelle(self, plan: Plan) -> None:
        sayi = len(plan.kurulacak_paketler)
        parcalar = [
            ngettext("{0} paket kurulacak", "{0} paket kurulacak", sayi).format(sayi)
        ]
        dosya_sayisi = len(plan.degisecek_dosyalar)
        if dosya_sayisi:
            parcalar.append(
                ngettext("{0} dosya değişecek", "{0} dosya değişecek", dosya_sayisi).format(
                    dosya_sayisi
                )
            )
        betik_sayisi = len(plan.betikler)
        if betik_sayisi:
            parcalar.append(
                ngettext("{0} betik çalışacak", "{0} betik çalışacak", betik_sayisi).format(
                    betik_sayisi
                )
            )
        self.ozet_etiketi.set_text(" · ".join(parcalar))

        if not plan.baslatilabilir:
            self.kur_dugmesi.set_sensitive(False)
            self.kur_dugmesi.set_tooltip_text(
                _("Ön koşullar sağlanmadığı için kurulum başlatılamıyor.")
            )
        elif plan.bos:
            self.kur_dugmesi.set_sensitive(False)
            self.kur_dugmesi.set_tooltip_text(
                _("Yapılacak bir şey yok; profil bu makinede zaten uygulanmış.")
            )
        else:
            self.kur_dugmesi.set_sensitive(True)
            self.kur_dugmesi.set_tooltip_text(None)
        self.kur_dugmesi.set_label(
            _("Deneme kipinde çalıştır") if plan.deneme else _("Onayla ve kur")
        )
