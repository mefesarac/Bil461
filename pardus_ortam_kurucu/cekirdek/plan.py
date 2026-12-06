"""Kurulum planının çıkarılması (G-02) ve ön koşul kontrolleri (G-15).

Plan *okuma işlemleriyle* çıkarılır; sistemde hiçbir şey değiştirmez.
Değiştiren her şey yetkili yardımcıda (Mahmut).
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path

from ..i18n import _
from .dosya_araclari import icerik_ayni
from .dogrulayici import pardus_kosulu_saglaniyor_mu
from .modeller import (
    AdimTuru,
    BetikAdimi,
    DosyaDegisimi,
    OnkosulSonucu,
    PaketDurumu,
    Plan,
    Profil,
)
from .paket_sorgu import PaketSorgulayici

#: Kurulum için en az bu kadar boş alan beklenir (G-15).
ASGARI_BOS_ALAN_MB = 1024


def _dosya_degisimi(profil: Profil, kaynak: str, hedef: str) -> DosyaDegisimi:
    kaynak_yolu = (profil.kaynak_dizin / kaynak).resolve()
    hedef_yolu = Path(hedef)
    hedef_var = hedef_yolu.exists()
    ayni = False
    if hedef_var and kaynak_yolu.is_file():
        try:
            ayni = icerik_ayni(kaynak_yolu, hedef_yolu)
        except OSError:
            ayni = False
    return DosyaDegisimi(
        kaynak=kaynak_yolu, hedef=hedef_yolu, hedef_var=hedef_var, ayni=ayni
    )


def _acik_depo_bilesenleri() -> set[str]:
    """``/etc/apt/sources.list*`` içinde açık görünen bileşenler (G-20)."""
    bilesenler: set[str] = set()
    kaynaklar = [Path("/etc/apt/sources.list")]
    kaynaklar += sorted(Path("/etc/apt/sources.list.d").glob("*.list"))
    kaynaklar += sorted(Path("/etc/apt/sources.list.d").glob("*.sources"))
    for yol in kaynaklar:
        try:
            metin = yol.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for satir in metin.splitlines():
            satir = satir.strip()
            if satir.startswith("#"):
                continue
            if satir.startswith(("deb ", "deb-src ")):
                parcalar = satir.split()
                bilesenler.update(parcalar[3:])  # deb URI süit bileşen...
            elif satir.lower().startswith("components:"):  # deb822
                bilesenler.update(satir.split(":", 1)[1].split())
    return bilesenler


def plan_olustur(
    profil: Profil,
    secili_gruplar: list[str] | None = None,
    deneme: bool = False,
    sorgulayici: PaketSorgulayici | None = None,
    onkosul_kontrol: bool = True,
) -> Plan:
    """Profilden, sistemi değiştirmeyen bir kurulum planı çıkarır."""
    sorgulayici = sorgulayici or PaketSorgulayici()
    secili = list(secili_gruplar) if secili_gruplar is not None else [
        g.kimlik for g in profil.istege_bagli if g.varsayilan
    ]

    istenen: list[tuple[str, str | None]] = [(ad, None) for ad in profil.zorunlu_paketler]
    for grup in profil.istege_bagli:
        if grup.kimlik in secili:
            istenen += [(ad, grup.kimlik) for ad in grup.paketler]

    paketler: list[PaketDurumu] = []
    gorulen: set[str] = set()
    for ad, grup in istenen:
        if ad in gorulen:
            continue
        gorulen.add(ad)
        bilgi = sorgulayici.sorgula(ad)
        paketler.append(
            PaketDurumu(
                ad=ad,
                kurulu=bilgi.kurulu,
                kapali_lisans=ad in profil.kapali_lisansli,
                grup=grup,
                surum=bilgi.surum,
                bulunamadi=not bilgi.bulundu,
            )
        )

    dosyalar = tuple(
        _dosya_degisimi(profil, kaynak, hedef) for kaynak, hedef in profil.dosyalar
    )

    betikler: list[BetikAdimi] = []
    for yol in profil.betikler_once:
        betikler.append(BetikAdimi(yol=profil.kaynak_dizin / yol, tur=AdimTuru.BETIK_ONCE))
    for yol in profil.betikler_sonra:
        betikler.append(BetikAdimi(yol=profil.kaynak_dizin / yol, tur=AdimTuru.BETIK_SONRA))

    acik = _acik_depo_bilesenleri()
    acilacak = tuple(
        b for b in profil.depo_bilesenleri if acik and b not in acik
    )

    uyarilar: list[str] = []
    for betik in betikler:
        if not betik.yol.is_file():
            uyarilar.append(_("Betik bulunamadı: {0}").format(betik.yol))
    for dosya in dosyalar:
        if not dosya.kaynak.is_file():
            uyarilar.append(_("Kaynak dosya bulunamadı: {0}").format(dosya.kaynak))
    if profil.kullanici_profili:
        uyarilar.append(
            _("Bu profil sistem dizini dışından okundu; içeriğini kurulumdan önce denetleyin.")
        )

    plan = Plan(
        profil=profil,
        paketler=tuple(paketler),
        dosyalar=dosyalar,
        betikler=tuple(betikler),
        acilacak_bilesenler=acilacak,
        secili_gruplar=tuple(secili),
        deneme=deneme,
        uyarilar=tuple(uyarilar),
    )
    if onkosul_kontrol:
        plan.onkosullar = tuple(onkosullari_kontrol_et(plan))
    return plan


# --- ön koşullar (G-15) --------------------------------------------------


def _pardus_surumu() -> tuple[str, str]:
    """``/etc/os-release`` içinden (kimlik, sürüm) döndürür."""
    veri: dict[str, str] = {}
    try:
        for satir in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" in satir:
                anahtar, deger = satir.split("=", 1)
                veri[anahtar] = deger.strip().strip('"')
    except OSError:
        pass
    return veri.get("ID", ""), veri.get("VERSION_ID", "")


def _depoya_erisim_var(zaman_asimi: float = 4.0) -> bool:
    for sunucu in ("depo.pardus.org.tr", "deb.debian.org"):
        try:
            with socket.create_connection((sunucu, 80), timeout=zaman_asimi):
                return True
        except OSError:
            continue
    return False


def _apt_kilidi_mesgul() -> bool:
    """dpkg kilidi başka bir süreçte mi? (raporda "eşzamanlılık" başlığı)"""
    if shutil.which("fuser"):
        for kilit in ("/var/lib/dpkg/lock-frontend", "/var/lib/dpkg/lock"):
            if not os.path.exists(kilit):
                continue
            try:
                sonuc = subprocess.run(
                    ["fuser", kilit], capture_output=True, text=True, timeout=10
                )
            except (OSError, subprocess.SubprocessError):
                continue
            if sonuc.stdout.strip():
                return True
    return False


def onkosullari_kontrol_et(plan: Plan) -> list[OnkosulSonucu]:
    """Kurulumdan önce yapılan, sistemi değiştirmeyen kontroller."""
    sonuclar: list[OnkosulSonucu] = []

    kimlik, surum = _pardus_surumu()
    pardus_mu = kimlik in ("pardus", "etap")
    sonuclar.append(
        OnkosulSonucu(
            kimlik="isletim_sistemi",
            baslik=_("İşletim sistemi"),
            gecti=pardus_mu,
            ileti=(
                _("Pardus {0}").format(surum)
                if pardus_mu
                else _("Pardus dışı bir sistem ({0}); kurulum denenmemiş olabilir").format(
                    kimlik or _("bilinmiyor")
                )
            ),
            engelleyici=False,
        )
    )
    # Profil belirli bir Pardus sürümü istiyorsa çalışan sürümle karşılaştır
    # (Aşama 1, çalışma akışı 2. adım). Uymazsa uyarır, kurulumu engellemez.
    kosul = plan.profil.pardus
    if kosul and pardus_mu:
        uyuyor = pardus_kosulu_saglaniyor_mu(kosul, surum)
        if uyuyor is not None:
            sonuclar.append(
                OnkosulSonucu(
                    kimlik="pardus_surumu",
                    baslik=_("Pardus sürümü"),
                    gecti=uyuyor,
                    ileti=""
                    if uyuyor
                    else _("Profil Pardus {0} için hazırlandı; bu sistem {1}").format(
                        kosul, surum
                    ),
                    engelleyici=False,
                )
            )
    erisim = _depoya_erisim_var()
    sonuclar.append(
        OnkosulSonucu(
            kimlik="depo_erisimi",
            baslik=_("Depo erişimi"),
            gecti=erisim or plan.deneme,
            ileti=""
            if erisim
            else _("Paket deposuna ulaşılamıyor; ağ bağlantınızı denetleyin"),
            engelleyici=not plan.deneme,
        )
    )

    try:
        bos_mb = shutil.disk_usage("/").free // (1024 * 1024)
    except OSError:
        bos_mb = ASGARI_BOS_ALAN_MB
    sonuclar.append(
        OnkosulSonucu(
            kimlik="disk_alani",
            baslik=_("Boş disk alanı"),
            gecti=bos_mb >= ASGARI_BOS_ALAN_MB,
            ileti=_("{0} MB boş").format(bos_mb),
            engelleyici=not plan.deneme,
        )
    )

    mesgul = _apt_kilidi_mesgul()
    sonuclar.append(
        OnkosulSonucu(
            kimlik="apt_kilidi",
            baslik=_("Paket yöneticisi"),
            gecti=not mesgul,
            ileti=_("Başka bir paket işlemi sürüyor; bitmesini bekleyin") if mesgul else "",
            engelleyici=not plan.deneme,
        )
    )

    ham = plan.profil.ham_veri or {}
    if plan.profil.kullanici_profili and (ham.get("dosyalar") or ham.get("betikler")):
        # G-16: sistem dışı profil root olarak betik çalıştıramaz, dosya
        # yazamaz; yetkili yardımcı bunu zaten reddeder, burada önceden söylenir.
        sonuclar.append(
            OnkosulSonucu(
                kimlik="kullanici_profili",
                baslik=_("Sistem dışı profil"),
                gecti=False,
                ileti=_(
                    "Betik ya da dosya içeren profiller yalnızca "
                    "/etc/pardus-ortam-kurucu/profiller/ altından uygulanabilir"
                ),
                engelleyici=True,
            )
        )

    eksik = plan.bulunamayan_paketler
    sonuclar.append(
        OnkosulSonucu(
            kimlik="paketler_bulundu",
            baslik=_("Paketlerin depoda bulunması"),
            gecti=not eksik,
            ileti=(
                _("Depoda bulunamayan paketler: {0}").format(", ".join(p.ad for p in eksik))
                if eksik
                else ""
            ),
            engelleyici=False,
        )
    )
    return sonuclar
