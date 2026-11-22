"""Komut satırı arayüzü (G-11).

Grafik arayüzle *aynı çekirdeği* kullanır: profiller aynı okuyucuyla
okunur, plan aynı modülle çıkarılır, kurulum aynı yetkili yardımcıyla
yapılır. Böylece "bir makinede arayüzden, kalan 14 makinede komut
satırından" senaryosu iki ayrı kod yolu olmadan karşılanıyor.

    pardus-ortam-kurucu --listele
    pardus-ortam-kurucu --profil hastane --deneme
    pardus-ortam-kurucu --profil hastane --grup eski_java --evet
"""

from __future__ import annotations

import argparse
import os
import sys

from . import __surum__
from .cekirdek import ProfilHatasi, plan_olustur, profil_bul, profilleri_yukle
from .cekirdek.modeller import AdimDurumu, Plan
from .cekirdek.takipci import KurulumTakipcisi
from .cekirdek.yardimci_istemci import YardimciHatasi, olaylari_akit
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
    takipci = KurulumTakipcisi(plan)
    print()
    print(_baslik(_("Kurulum başlıyor…")))
    try:
        for olay in olaylari_akit(plan, sahte=sahte):
            onceki = takipci.etkin_adim
            takipci.isle(olay)
            if olay.tur == "adim_basladi" and takipci.etkin_adim is not None:
                adim = takipci.etkin_adim
                ayrinti = f": {adim.ayrinti}" if adim.ayrinti else ""
                print(f"{_durum_isareti(AdimDurumu.CALISIYOR)} {adim.baslik}{ayrinti}")
            elif olay.tur == "ilerleme" and olay.ileti:
                print(f"    {olay.ileti}")
            elif olay.tur == "adim_bitti" and onceki is not None:
                ileti = f" — {onceki.ileti}" if onceki.ileti else ""
                print(f"{_durum_isareti(onceki.durum)} {onceki.baslik}{ileti}")
            elif olay.tur == "hata":
                print(_renk(_("HATA: ") + olay.ileti, "31"), file=sys.stderr)
    except YardimciHatasi as hata:
        print(_renk(_("HATA: ") + str(hata), "31"), file=sys.stderr)
        return 3

    ozeti_yaz(takipci)
    if takipci.ozet.iptal:
        return 4
    return 0 if takipci.ozet.tamam else 1


def ozeti_yaz(takipci: KurulumTakipcisi) -> None:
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

    if secenekler.listele:
        return profilleri_listele()

    if not secenekler.profil:
        ayristirici.print_help()
        return 2

    try:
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

    sahte = True if secenekler.sahte_yardimci else None
    return kurulumu_yurut(plan, sahte=sahte)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
