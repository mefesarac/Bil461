"""Yetkili yardımcı için güvenlik kontrolleri.

Yardımcı süreç root yetkisiyle çalıştığı için saldırı yüzeyini daraltmak
amacıyla yalnızca root'a ait ve başkası tarafından yazılamayan dizinlerdeki
profilleri, kaynak dosyalarını ve betikleri kabul eder; hedef yolları ve
sembolik bağ kaçışlarını doğrular.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from ..cekirdek.modeller import Profil
from ..cekirdek.dogrulayici import dogrula
from ..cekirdek.profil import (
    ProfilHatasi,
    profil_oku,
    profil_verisinden,
    profilleri_birlestir,
)
from ..yollar import profil_dizinleri, sistem_profil_dizinleri

#: Üzerine yazılmasına kesinlikle izin verilmeyen sanal / kritik kökler.
YASAKLI_HEDEF_ONEKLERI = ("/proc", "/sys", "/dev", "/run/systemd")


class GuvenlikHatasi(Exception):
    """Profil, dosya veya yol güvenlik doğrulamasından geçemedi."""


def _sahip_ve_izin_kontrol(yol: Path, kok_zorunlu: bool) -> None:
    """Yolun root'a ait ve grup/diğer kullanıcılarca yazılamaz olduğunu doğrular."""
    try:
        bilgi = os.lstat(yol)
    except OSError as hata:
        raise GuvenlikHatasi(f"Yol okunamadı ({yol}): {hata}") from hata

    if not kok_zorunlu:
        return

    if bilgi.st_uid != 0:
        raise GuvenlikHatasi(
            f"Güvenlik ihlali: '{yol}' root kullanıcısına ait değil (uid={bilgi.st_uid})"
        )
    if bilgi.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise GuvenlikHatasi(
            f"Güvenlik ihlali: '{yol}' başkaları tarafından yazılabilir "
            f"(izin={oct(stat.S_IMODE(bilgi.st_mode))})"
        )


def dizin_guvenli_mi(dizin: Path, kok_zorunlu: bool = True) -> Path:
    """Profil dizininin ve tüm üst dizinlerinin güvenli olduğunu doğrular."""
    if not dizin.exists():
        raise GuvenlikHatasi(f"Profil dizini bulunamadı: {dizin}")
    if not dizin.is_dir():
        raise GuvenlikHatasi(f"Profil yolu bir dizin değil: {dizin}")

    cozulmus = dizin.resolve()
    if kok_zorunlu:
        # Kökten hedefe kadar her üst dizinin sahipliğini ve yazma izinlerini denetle
        for parca in [cozulmus, *cozulmus.parents]:
            _sahip_ve_izin_kontrol(parca, kok_zorunlu=True)
    return cozulmus


def dosya_guvenli_mi(
    dosya: Path, profil_dizini: Path, kok_zorunlu: bool = True
) -> Path:
    """Kaynak dosyanın profil dizini içinde kalan güvenli bir dosya olduğunu doğrular."""
    kok = profil_dizini.resolve()
    if not dosya.exists():
        raise GuvenlikHatasi(f"Dosya bulunamadı: {dosya}")

    cozulmus = dosya.resolve()
    try:
        cozulmus.relative_to(kok)
    except ValueError as hata:
        raise GuvenlikHatasi(
            f"Güvenlik ihlali: '{dosya}' profil dizini ({kok}) dışına taşıyor"
        ) from hata

    if not cozulmus.is_file():
        raise GuvenlikHatasi(f"Yol normal bir dosya değil: {cozulmus}")

    if kok_zorunlu:
        _sahip_ve_izin_kontrol(cozulmus, kok_zorunlu=True)
        # Profil dizini ile dosya arasındaki alt dizinleri de denetle
        su_an = cozulmus.parent
        while True:
            _sahip_ve_izin_kontrol(su_an, kok_zorunlu=True)
            if su_an == kok or su_an == su_an.parent:
                break
            su_an = su_an.parent

    return cozulmus


def hedef_yol_guvenli_mi(hedef: Path) -> Path:
    """Kopyalanacak hedef yolun mutlak, '..' içermeyen ve güvenli olduğunu doğrular."""
    if not hedef.is_absolute():
        raise GuvenlikHatasi(f"Hedef yol mutlak değil: {hedef}")
    if ".." in hedef.parts:
        raise GuvenlikHatasi(f"Hedef yol '..' içeremez: {hedef}")
    if hedef == Path("/"):
        raise GuvenlikHatasi("Kök dizin ('/') hedef olarak kullanılamaz")

    metin = str(hedef)
    for onek in YASAKLI_HEDEF_ONEKLERI:
        if metin == onek or metin.startswith(onek + "/"):
            raise GuvenlikHatasi(f"Yasaklı hedef yolu: {hedef}")

    if hedef.is_symlink():
        raise GuvenlikHatasi(f"Hedef yol sembolik bağ olamaz: {hedef}")

    return hedef


def guvenilir_profil_dizinleri(kok_zorunlu: bool) -> list[Path]:
    """Yetkili yardımcının profil arayacağı güvenilir dizin listesini döndürür."""
    cevre = os.environ.get("POK_PROFIL_DIZINI")
    if cevre:
        return [Path(p) for p in cevre.split(os.pathsep) if p]
    if kok_zorunlu:
        return sistem_profil_dizinleri()
    return profil_dizinleri()


def guvenilir_profil_yukle(
    kimlik: str,
    dizinler: list[Path] | None = None,
    kok_zorunlu: bool | None = None,
) -> Profil:
    """Profili yalnızca güvenilir dizinden okur ve tüm dosya/betik yollarını doğrular.

    ``kok_zorunlu`` belirtilmezse, süreç root (euid == 0) olarak çalışıyorsa
    True, geliştirme/test için normal kullanıcı olarak çalışıyorsa False olur.
    """
    if not kimlik or "/" in kimlik or "\\" in kimlik or ".." in kimlik:
        raise GuvenlikHatasi(f"Geçersiz profil kimliği: '{kimlik}'")

    if kok_zorunlu is None:
        kok_zorunlu = os.geteuid() == 0 and os.environ.get("POK_GUVENLIK_ESNEK") != "1"

    aranacak = dizinler if dizinler is not None else guvenilir_profil_dizinleri(kok_zorunlu)

    bulunan_yol: Path | None = None
    for dizin in aranacak:
        if not dizin.is_dir():
            continue
        adaylar = [dizin / kimlik / "profil.yaml", dizin / f"{kimlik}.yaml"]
        for aday in adaylar:
            if aday.is_file():
                bulunan_yol = aday
                break
        if bulunan_yol is not None:
            break

    if bulunan_yol is None:
        raise GuvenlikHatasi(
            f"'{kimlik}' profili güvenilir dizinlerde bulunamadı "
            f"({', '.join(str(d) for d in aranacak)})"
        )

    profil_dizin = dizin_guvenli_mi(bulunan_yol.parent, kok_zorunlu=kok_zorunlu)
    dosya_guvenli_mi(bulunan_yol, profil_dizin, kok_zorunlu=kok_zorunlu)

    # Temel profil (G-14) yalnızca aynı güvenilir dizinlerde aranır.
    kok = bulunan_yol.parent.parent if bulunan_yol.name == "profil.yaml" else bulunan_yol.parent
    arama = [kok, *[d for d in aranacak if d != kok]]
    try:
        profil = profil_oku(bulunan_yol, kullanici_profili=False, arama_dizinleri=arama)
    except ProfilHatasi as hata:
        raise GuvenlikHatasi(f"Profil doğrulama hatası: {hata}") from hata

    if profil.kimlik != kimlik:
        raise GuvenlikHatasi(
            f"Profil kimliği uyuşmuyor: istenen '{kimlik}', dosyadaki '{profil.kimlik}'"
        )

    _profil_yollarini_dogrula(profil, profil_dizin, kok_zorunlu)
    return profil


def _profil_yollarini_dogrula(profil: Profil, profil_dizin: Path, kok_zorunlu: bool) -> None:
    """Profildeki tüm kaynak dosyaları, hedef yolları ve betikleri doğrular.

    Temel profilden gelen yollar mutlaktır; bunlar yalnızca temel profilin
    (kendisi de güvenilir olan) klasöründe durabilir.
    """
    izinli = [profil_dizin] + [
        dizin_guvenli_mi(d, kok_zorunlu=kok_zorunlu) for d in profil.temel_dizinleri
    ]

    def dogrula_yol(goreli_ya_da_mutlak: str) -> None:
        yol = profil_dizin / goreli_ya_da_mutlak  # mutlaksa olduğu gibi kalır
        cozulmus = yol.resolve()
        for dizin in izinli:
            if cozulmus.is_relative_to(dizin.resolve()):
                dosya_guvenli_mi(yol, dizin, kok_zorunlu=kok_zorunlu)
                return
        raise GuvenlikHatasi(
            f"Güvenlik ihlali: '{yol}' profil dizinlerinin dışına taşıyor"
        )

    for kaynak, hedef in profil.dosyalar:
        dogrula_yol(kaynak)
        hedef_yol_guvenli_mi(Path(hedef))

    for betik in (*profil.betikler_once, *profil.betikler_sonra):
        dogrula_yol(betik)


def kullanici_profili_yukle(
    veri: object,
    kimlik: str,
    dizinler: list[Path] | None = None,
    kok_zorunlu: bool | None = None,
) -> Profil:
    """Arayüzden gönderilen sistem dışı profili doğrular (G-16).

    Kullanıcının profil dosyası root olarak *açılmaz*; önizlemede onaylanan
    içerik JSON olarak gelir ve burada baştan doğrulanır. Sistem dışı
    profil root olarak çalışacak betik ya da sisteme yazılacak dosya
    getiremez; yalnızca yapılandırılmış depolardan paket kurdurabilir ve
    depo bileşeni açtırabilir. Bu, yönetici parolasıyla ``apt install``
    çalıştırmakla aynı yetkidir. ``temel:`` verilmişse temel profil güvenilir
    dizinden okunur; onun betik ve dosyaları kullanılabilir.
    """
    sonuc = dogrula(veri)
    if not sonuc.gecerli:
        metin = "; ".join(str(b) for b in sonuc.hatalar)
        raise GuvenlikHatasi(f"Sistem dışı profil doğrulanamadı: {metin}")
    assert isinstance(veri, dict)
    if veri.get("dosyalar") or veri.get("betikler"):
        raise GuvenlikHatasi(
            "Sistem dışı profiller yalnızca paket ve depo bileşeni içerebilir; "
            "betik ya da dosya içeren bir profili kullanmak için onu "
            "/etc/pardus-ortam-kurucu/profiller/ altına (root'a ait olarak) kopyalayın"
        )
    if veri.get("kimlik") != kimlik:
        raise GuvenlikHatasi(
            f"Profil kimliği uyuşmuyor: istenen '{kimlik}', içerikteki '{veri.get('kimlik')}'"
        )
    profil = profil_verisinden(veri, Path("/nonexistent"), kullanici_profili=True)
    if profil.temel:
        temel = guvenilir_profil_yukle(profil.temel, dizinler=dizinler, kok_zorunlu=kok_zorunlu)
        profil = profilleri_birlestir(temel, profil)
    return profil
