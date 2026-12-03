"""Komut satırı arayüzü (G-11).

Grafik arayüzle *aynı çekirdeği* kullanır: profiller aynı okuyucuyla
okunur, plan aynı modülle çıkarılır, kurulum aynı yetkili yardımcıyla
yapılır. Böylece "bir makinede arayüzden, kalan 14 makinede komut
satırından" senaryosu iki ayrı kod yolu olmadan karşılanıyor.

    pardus-ortam-kurucu --listele
    pardus-ortam-kurucu --profil hastane --deneme
    pardus-ortam-kurucu --profil hastane --grup eski_java --evet
    pardus-ortam-kurucu --profil-dosyasi ~/benim-profilim.yaml --plan-goster
    pardus-ortam-kurucu --gecmis
    pardus-ortam-kurucu --geri-al 2026-12-02-103000-hastane
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __surum__
from .cekirdek import ProfilHatasi, plan_olustur, profil_bul, profilleri_yukle
from .cekirdek.modeller import AdimDurumu, Plan, Profil
from .cekirdek.oturumlar import OturumKaydi, kayit_oku, oturumlari_listele
from .cekirdek.profil import kullanici_profili_oku
from .cekirdek.takipci import KurulumTakipcisi
from .cekirdek.yardimci_istemci import YardimciHatasi, geri_alma_olaylari, olaylari_akit
from .i18n import _, cevirileri_baslat

# --- küçük biçimlendirme yardımcıları -----------------------------------

_RENKLI = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _renk(metin: str, kod: str) -> str:
    return f"\033[{kod}m{metin}\033[0m" if _RENKLI else metin


def _baslik(metin: str) -> str:
    return _renk(metin, "1")


_DURUM_ISARETI = {
    AdimDurumu.BASARILI: ("+", "32"),
    AdimDurumu.ATLANDI: ("~", "33"),
    AdimDurumu.BASARISIZ: ("!", "31"),
    AdimDurumu.CALISIYOR: (">", "36"),
    AdimDurumu.BEKLIYOR: (" ", "0"),
}


def _durum_isareti(durum: AdimDurumu) -> str:
    isaret, kod = _DURUM_ISARETI[durum]
    return _renk(f"[{isaret}]", kod)


# --- alt komutlar --------------------------------------------------------


def profilleri_listele() -> int:
    profiller, hatalar = profilleri_yukle()
    if not profiller:
        print(_("Hiç profil bulunamadı."), file=sys.stderr)
    genislik = max((len(p.kimlik) for p in profiller), default=0)
    for profil in profiller:
        satir = f"{profil.kimlik.ljust(genislik)}  {profil.ad}"
        if profil.aciklama:
            satir += f" — {profil.aciklama}"
        print(satir)
    for yol, ileti in hatalar:
        print(_("UYARI: {0} okunamadı: {1}").format(yol, ileti), file=sys.stderr)
    return 0 if profiller else 1


def plani_yaz(plan: Plan) -> None:
    """Önizlemenin komut satırı karşılığı (G-02)."""
    profil = plan.profil
    print(_baslik(f"{profil.ad} ({profil.kimlik})"))
    if profil.aciklama:
        print(profil.aciklama)
    print()

    if plan.deneme:
        print(_("DENEME KİPİ: sistemde hiçbir değişiklik yapılmayacak."))
        print()

    kurulacak = plan.kurulacak_paketler
    print(_baslik(_("Kurulacak paketler ({0})").format(len(kurulacak))))
    for paket in kurulacak:
        etiketler = []
        if paket.kapali_lisans:
            etiketler.append(_("kapalı lisans"))
        if paket.grup:
            etiketler.append(_("grup: {0}").format(paket.grup))
        ek = f"  ({', '.join(etiketler)})" if etiketler else ""
        print(f"  {paket.ad}{ek}")
    if not kurulacak:
        print(_("  (yok)"))

    kurulu = plan.kurulu_paketler
    if kurulu:
        print()
        print(_baslik(_("Zaten kurulu ({0})").format(len(kurulu))))
        print("  " + ", ".join(p.ad for p in kurulu))

    eksik = plan.bulunamayan_paketler
    if eksik:
        print()
        print(_baslik(_("Depoda bulunamayan ({0})").format(len(eksik))))
        print("  " + ", ".join(p.ad for p in eksik))

    if plan.acilacak_bilesenler:
        print()
        print(_baslik(_("Açılacak depo bileşenleri")))
        print("  " + ", ".join(plan.acilacak_bilesenler))

    degisecek = plan.degisecek_dosyalar
    if degisecek:
        print()
        print(_baslik(_("Değişecek dosyalar ({0})").format(len(degisecek))))
        for dosya in degisecek:
            not_ = _(" (eski hali yedeklenecek)") if dosya.hedef_var else ""
            print(f"  {dosya.hedef}{not_}")

    if plan.betikler:
        print()
        print(_baslik(_("Çalışacak betikler ({0})").format(len(plan.betikler))))
        for betik in plan.betikler:
            ne_zaman = _("önce") if betik.tur.value == "betik_once" else _("sonra")
            print(f"  [{ne_zaman}] {betik.yol.name}")

    print()
    print(_baslik(_("Ön koşullar")))
    for onkosul in plan.onkosullar:
        isaret = _renk("[+]", "32") if onkosul.gecti else (
            _renk("[!]", "31") if onkosul.engelleyici else _renk("[~]", "33")
        )
        ileti = f" — {onkosul.ileti}" if onkosul.ileti else ""
        print(f"  {isaret} {onkosul.baslik}{ileti}")

    for uyari in plan.uyarilar:
        print(_renk(_("UYARI: ") + uyari, "33"))


def kurulumu_yurut(plan: Plan, sahte: bool | None = None) -> int:
    """Yardımcıyı çalıştırır, ilerlemeyi ve özeti yazar (G-05, G-09)."""
    print()
    print(_baslik(_("Kurulum başlıyor…")))
    return _olaylari_yaz(KurulumTakipcisi(plan), olaylari_akit(plan, sahte=sahte))


def _olaylari_yaz(takipci: KurulumTakipcisi, olaylar, geri_alma: bool = False) -> int:
    son_ileti = None
    try:
        for olay in olaylar:
            onceki = takipci.etkin_adim
            takipci.isle(olay)
            if olay.tur == "adim_basladi" and takipci.etkin_adim is not None:
                adim = takipci.etkin_adim
                ayrinti = f": {adim.ayrinti}" if adim.ayrinti else ""
                print(f"{_durum_isareti(AdimDurumu.CALISIYOR)} {adim.baslik}{ayrinti}")
            elif olay.tur == "ilerleme" and olay.ileti:
                # APT aynı iletiyi (ör. "Retrieving file 1 of 42") yalnızca
                # yüzde değişirken art arda tekrar eder; bir kez yazılır.
                if olay.ileti != son_ileti:
                    print(f"    {olay.ileti}")
                    son_ileti = olay.ileti
            elif olay.tur == "adim_bitti" and onceki is not None:
                ileti = f" — {onceki.ileti}" if onceki.ileti else ""
                print(f"{_durum_isareti(onceki.durum)} {onceki.baslik}{ileti}")
            elif olay.tur == "hata":
                print(_renk(_("HATA: ") + olay.ileti, "31"), file=sys.stderr)
    except YardimciHatasi as hata:
        print(_renk(_("HATA: ") + str(hata), "31"), file=sys.stderr)
        return 3

    ozeti_yaz(takipci, geri_alma=geri_alma)
    if takipci.ozet.iptal:
        return 4
    return 0 if takipci.ozet.tamam else 1


def ozeti_yaz(takipci: KurulumTakipcisi, geri_alma: bool = False) -> None:
    ozet = takipci.ozet
    print()
    print(_baslik(_("Özet")))
    for adim in takipci.adimlar:
        ileti = f" — {adim.ileti}" if adim.ileti else ""
        print(f"  {_durum_isareti(adim.durum)} {adim.baslik} {adim.ayrinti}{ileti}".rstrip())
    print()
    print(
        _("Başarılı: {0}   Atlanan: {1}   Başarısız: {2}").format(
            ozet.basarili, ozet.atlandi, ozet.basarisiz
        )
    )
    if ozet.gunluk:
        print(_("Günlük: {0}").format(ozet.gunluk))
    if ozet.sahte:
        print(
            _renk(
                _("NOT: yetkili yardımcı kurulu olmadığı için benzetim kipinde çalışıldı; "
                  "sistemde değişiklik yapılmadı."),
                "33",
            )
        )
    if ozet.hata_iletisi:
        print(_renk(_("Hata: ") + ozet.hata_iletisi, "31"))
    # Geri almanın özetinde tekrar "geri almak için" komutu yazılmaz
    # (arayüzdeki özet ekranıyla aynı davranış).
    if ozet.oturum and ozet.tamam and not ozet.deneme and not ozet.sahte and not geri_alma:
        print(_("Geri almak için: pardus-ortam-kurucu --geri-al {0}").format(ozet.oturum))


# --- geçmiş ve geri alma (G-17) -----------------------------------------


def gecmisi_listele() -> int:
    kayitlar = oturumlari_listele()
    if not kayitlar:
        print(_("Kayıtlı kurulum oturumu yok."))
        return 0
    for kayit in kayitlar:
        if kayit.geri_alindi:
            durum = _("geri alındı")
        elif kayit.durum == "basarili":
            durum = _("başarılı")
        elif kayit.durum == "basarisiz":
            durum = _("başarısız")
        else:
            durum = _("yarım kaldı")
        print(
            f"{kayit.oturum}  {kayit.zaman_metni}  {kayit.profil_adi}  [{durum}]  "
            + _("{0} paket, {1} dosya").format(
                len(kayit.kurulan_paketler), len(kayit.dosyalar) + len(kayit.depo_dosyalari)
            )
        )
    return 0


def geri_alma_plani_yaz(kayit: OturumKaydi, deneme: bool) -> None:
    print(_baslik(_("Geri alma: {0} ({1})").format(kayit.profil_adi, kayit.zaman_metni)))
    if deneme:
        print(_("DENEME KİPİ: sistemde hiçbir değişiklik yapılmayacak."))
    if kayit.kurulan_paketler:
        print(_baslik(_("Kaldırılacak paketler ({0})").format(len(kayit.kurulan_paketler))))
        print("  " + ", ".join(kayit.kurulan_paketler))
    for dosya in [*kayit.dosyalar, *kayit.depo_dosyalari]:
        ne = _("yedekten geri yüklenecek") if dosya.yedek else _("silinecek")
        print(f"  {dosya.hedef} ({ne})")
    if kayit.betikler:
        print(
            _renk(
                _("UYARI: betiklerin yaptığı değişiklikler otomatik geri alınmaz: ")
                + ", ".join(kayit.betikler),
                "33",
            )
        )
    print(_("Kurulumdan sonra elle değiştirilen dosyalara dokunulmaz."))


def geri_al(oturum: str, deneme: bool, evet: bool, sahte: bool | None) -> int:
    try:
        kayit = kayit_oku(oturum)
    except ValueError as hata:
        print(_("HATA: ") + str(hata), file=sys.stderr)
        return 2
    except OSError:
        print(_("HATA: oturum kaydı bulunamadı: {0}").format(oturum), file=sys.stderr)
        return 2
    if kayit.geri_alindi:
        print(_("Bu oturum zaten geri alınmış."), file=sys.stderr)
        return 2
    if not kayit.geri_alinabilir:
        print(_("Bu oturumda geri alınacak bir değişiklik yok."))
        return 0
    geri_alma_plani_yaz(kayit, deneme)
    if not deneme and not evet:
        try:
            yanit = input(_("Geri alma başlatılsın mı? [e/H] "))
        except (EOFError, KeyboardInterrupt):
            yanit = ""
        if yanit.strip().lower() not in ("e", "evet", "y", "yes"):
            print(_("İptal edildi; sistemde hiçbir değişiklik yapılmadı."))
            return 4
    plan = Plan(profil=Profil(kimlik=kayit.profil, ad=kayit.profil_adi), deneme=deneme)
    takipci = KurulumTakipcisi(plan, adimlar=kayit.geri_alma_adimlari())
    print()
    print(_baslik(_("Geri alma başlıyor…")))
    return _olaylari_yaz(
        takipci, geri_alma_olaylari(kayit, deneme=deneme, sahte=sahte), geri_alma=True
    )


def _onay_al(plan: Plan) -> bool:
    """G-03: onay olmadan hiçbir şey değişmez."""
    if plan.deneme:
        return True
    soru = _("Kuruluma devam edilsin mi? [e/H] ")
    try:
        yanit = input(soru)
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return yanit.strip().lower() in ("e", "evet", "y", "yes")


# --- argüman çözümleme ---------------------------------------------------


def ayristirici_olustur() -> argparse.ArgumentParser:
    ayristirici = argparse.ArgumentParser(
        prog="pardus-ortam-kurucu",
        description=_("Kullanım alanına göre paket ve yapılandırma kurulumu."),
    )
    ayristirici.add_argument(
        "--listele", "-l", action="store_true", help=_("tanımlı profilleri listeler")
    )
    ayristirici.add_argument(
        "--profil", "-p", metavar=_("KİMLİK"), help=_("kurulacak profilin kimliği")
    )
    ayristirici.add_argument(
        "--profil-dosyasi",
        metavar=_("YOL"),
        help=_("sistem dışı bir profil dosyasını (.yaml) kullanır"),
    )
    ayristirici.add_argument(
        "--gecmis", action="store_true", help=_("önceki kurulum oturumlarını listeler")
    )
    ayristirici.add_argument(
        "--geri-al",
        metavar=_("OTURUM"),
        help=_("bir kurulum oturumunun değişikliklerini geri alır"),
    )
    ayristirici.add_argument(
        "--grup",
        "-g",
        action="append",
        default=None,
        metavar=_("KİMLİK"),
        help=_("isteğe bağlı paket grubunu seçer (birden fazla kez verilebilir)"),
    )
    ayristirici.add_argument(
        "--deneme",
        "-n",
        action="store_true",
        help=_("hiçbir şey kurmadan ne yapılacağını gösterir"),
    )
    ayristirici.add_argument(
        "--evet", "-y", action="store_true", help=_("onay sormaz")
    )
    ayristirici.add_argument(
        "--plan-goster",
        action="store_true",
        help=_("yalnızca planı yazar, kurulum başlatmaz"),
    )
    ayristirici.add_argument(
        "--dil", metavar=_("KOD"), help=_("arayüz dilini zorlar (tr, en)")
    )
    ayristirici.add_argument(
        "--sahte-yardimci",
        action="store_true",
        help=_("yetkili yardımcı yerine benzetimi kullanır (geliştirme)"),
    )
    ayristirici.add_argument(
        "--surum", "-V", action="version", version=f"pardus-ortam-kurucu {__surum__}"
    )
    return ayristirici


def main(argumanlar: list[str] | None = None) -> int:
    ham = sys.argv[1:] if argumanlar is None else argumanlar
    # --dil'i çeviriler kurulmadan önce görmek gerekiyor
    dil = None
    for sira, deger in enumerate(ham):
        if deger == "--dil" and sira + 1 < len(ham):
            dil = ham[sira + 1]
        elif deger.startswith("--dil="):
            dil = deger.split("=", 1)[1]
    cevirileri_baslat(dil)

    ayristirici = ayristirici_olustur()
    secenekler = ayristirici.parse_args(ham)

    sahte = True if secenekler.sahte_yardimci else None

    if secenekler.listele:
        return profilleri_listele()

    if secenekler.gecmis:
        return gecmisi_listele()

    if secenekler.geri_al:
        return geri_al(secenekler.geri_al, secenekler.deneme, secenekler.evet, sahte)

    if not secenekler.profil and not secenekler.profil_dosyasi:
        ayristirici.print_help()
        return 2

    try:
        if secenekler.profil_dosyasi:
            profil = kullanici_profili_oku(Path(secenekler.profil_dosyasi).expanduser())
        else:
            profil = profil_bul(secenekler.profil)
    except ProfilHatasi as hata:
        print(_("HATA: ") + str(hata), file=sys.stderr)
        return 2

    bilinmeyen = [
        g for g in (secenekler.grup or []) if profil.grup(g) is None
    ]
    if bilinmeyen:
        print(
            _("HATA: profilde böyle bir grup yok: {0}").format(", ".join(bilinmeyen)),
            file=sys.stderr,
        )
        return 2

    plan = plan_olustur(profil, secili_gruplar=secenekler.grup, deneme=secenekler.deneme)
    plani_yaz(plan)

    if secenekler.plan_goster:
        return 0

    if not plan.baslatilabilir:
        print()
        for onkosul in plan.engelleyici_onkosullar:
            print(
                _renk(_("Kurulum başlatılamıyor: ") + f"{onkosul.baslik} — {onkosul.ileti}", "31"),
                file=sys.stderr,
            )
        return 5

    if plan.bos:
        print()
        print(_("Yapılacak bir şey yok; profil bu makinede zaten uygulanmış."))
        return 0

    if not secenekler.evet and not _onay_al(plan):
        print(_("İptal edildi; sistemde hiçbir değişiklik yapılmadı."))
        return 4

    return kurulumu_yurut(plan, sahte=sahte)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
