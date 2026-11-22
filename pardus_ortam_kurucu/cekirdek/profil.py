"""YAML profil dosyalarının okunması.

NOT (görev dağılımı): Profil biçiminin kesinleşmesi ve asıl doğrulayıcı
Merve'nin işi. Burada arayüzün ve komut satırının çalışabilmesi için
*geçici* ve temkinli bir okuyucu var: doğrulayıcı hazır olduğunda bu
modülün gövdesi onunla değiştirilecek, ``profilleri_yukle`` / ``Profil``
imzaları (arayüzün bağlı olduğu sözleşme) aynı kalacak.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from ..yollar import profil_dizinleri
from .modeller import IstegeBagliGrup, Profil

#: Pardus 25 depolarında kapalı lisanslı olduğu bilinen paketler (G-21).
#: Kesin liste profil dosyalarında ``kapali_lisansli:`` ile verilir; bu
#: küme yalnızca varsayılan.
KAPALI_LISANSLI_PAKETLER = frozenset(
    {
        "akia",
        "arksigner-pub",
        "oracle-java8-jre",
        "jdk-11",
        "uyapeditor",
        "ebyn",
        "anydesk",
        "pictoblox",
        "eba-certs",
    }
)


class ProfilHatasi(Exception):
    """Profil dosyası okunamadı ya da doğrulamayı geçemedi."""


def _dize_listesi(deger, nerede: str) -> tuple[str, ...]:
    if deger is None:
        return ()
    if not isinstance(deger, list) or not all(isinstance(d, str) for d in deger):
        raise ProfilHatasi(f"{nerede}: dize listesi bekleniyordu")
    return tuple(deger)


def _goreli_yol_dogrula(deger: str, nerede: str) -> str:
    """Profil dizininden çıkan yolları reddeder (güvenlik gereksinimi)."""
    yol = Path(deger)
    if yol.is_absolute() or ".." in yol.parts:
        raise ProfilHatasi(f"{nerede}: profil dizini dışına çıkan yol: {deger}")
    return deger


def _hedef_yol_dogrula(deger: str, nerede: str) -> str:
    yol = Path(deger)
    if not yol.is_absolute() or ".." in yol.parts:
        raise ProfilHatasi(f"{nerede}: hedef mutlak ve '..' içermeyen bir yol olmalı: {deger}")
    return deger


def profil_oku(yol: Path, kullanici_profili: bool = False) -> Profil:
    """Tek bir ``profil.yaml`` dosyasını okur."""
    try:
        with yol.open(encoding="utf-8") as dosya:
            veri = yaml.safe_load(dosya)
    except (OSError, yaml.YAMLError) as hata:
        raise ProfilHatasi(f"{yol}: okunamadı: {hata}") from hata

    if not isinstance(veri, dict):
        raise ProfilHatasi(f"{yol}: dosyanın kökü bir eşleme olmalı")

    kimlik = veri.get("kimlik")
    ad = veri.get("ad")
    if not isinstance(kimlik, str) or not kimlik:
        raise ProfilHatasi(f"{yol}: 'kimlik' alanı zorunlu")
    if not isinstance(ad, str) or not ad:
        raise ProfilHatasi(f"{yol}: 'ad' alanı zorunlu")

    paketler = veri.get("paketler") or {}
    if not isinstance(paketler, dict):
        raise ProfilHatasi(f"{yol}: 'paketler' bir eşleme olmalı")
    zorunlu = _dize_listesi(paketler.get("zorunlu"), f"{yol}: paketler.zorunlu")

    gruplar: list[IstegeBagliGrup] = []
    istege_bagli = paketler.get("istege_bagli") or {}
    if not isinstance(istege_bagli, dict):
        raise ProfilHatasi(f"{yol}: 'paketler.istege_bagli' bir eşleme olmalı")
    for grup_kimlik, govde in istege_bagli.items():
        if isinstance(govde, list):  # kısa biçim: grup: [paket, paket]
            govde = {"paketler": govde}
        if not isinstance(govde, dict):
            raise ProfilHatasi(f"{yol}: istege_bagli.{grup_kimlik} okunamadı")
        gruplar.append(
            IstegeBagliGrup(
                kimlik=str(grup_kimlik),
                aciklama=str(govde.get("aciklama", grup_kimlik)),
                paketler=_dize_listesi(
                    govde.get("paketler"), f"{yol}: istege_bagli.{grup_kimlik}.paketler"
                ),
                varsayilan=bool(govde.get("varsayilan", False)),
            )
        )

    dosyalar: list[tuple[str, str]] = []
    for sira, girdi in enumerate(veri.get("dosyalar") or []):
        if not isinstance(girdi, dict) or "kaynak" not in girdi or "hedef" not in girdi:
            raise ProfilHatasi(f"{yol}: dosyalar[{sira}] 'kaynak' ve 'hedef' içermeli")
        dosyalar.append(
            (
                _goreli_yol_dogrula(str(girdi["kaynak"]), f"{yol}: dosyalar[{sira}].kaynak"),
                _hedef_yol_dogrula(str(girdi["hedef"]), f"{yol}: dosyalar[{sira}].hedef"),
            )
        )

    betikler = veri.get("betikler") or {}
    if not isinstance(betikler, dict):
        raise ProfilHatasi(f"{yol}: 'betikler' bir eşleme olmalı")
    once = tuple(
        _goreli_yol_dogrula(b, f"{yol}: betikler.once")
        for b in _dize_listesi(betikler.get("once"), f"{yol}: betikler.once")
    )
    sonra = tuple(
        _goreli_yol_dogrula(b, f"{yol}: betikler.sonra")
        for b in _dize_listesi(betikler.get("sonra"), f"{yol}: betikler.sonra")
    )

    tum_paketler = set(zorunlu)
    for grup in gruplar:
        tum_paketler.update(grup.paketler)
    bildirilen_kapali = set(_dize_listesi(veri.get("kapali_lisansli"), f"{yol}: kapali_lisansli"))

    return Profil(
        kimlik=kimlik,
        ad=ad,
        aciklama=str(veri.get("aciklama", "")),
        simge=veri.get("simge"),
        surum=int(veri.get("surum", 1)),
        pardus=veri.get("pardus"),
        depo_bilesenleri=_dize_listesi(
            veri.get("depo_bilesenleri"), f"{yol}: depo_bilesenleri"
        ),
        zorunlu_paketler=zorunlu,
        istege_bagli=tuple(gruplar),
        dosyalar=tuple(dosyalar),
        betikler_once=once,
        betikler_sonra=sonra,
        kapali_lisansli=frozenset(
            bildirilen_kapali | (tum_paketler & KAPALI_LISANSLI_PAKETLER)
        ),
        kaynak_dizin=yol.parent,
        kullanici_profili=kullanici_profili,
    )


def profilleri_yukle(
    dizinler: list[Path] | None = None,
) -> tuple[list[Profil], list[tuple[Path, str]]]:
    """Verilen dizinlerdeki tüm profilleri okur (G-01).

    Döndürdüğü ikinci değer okunamayan dosyaların listesidir; arayüz
    bunları sessizce yutmak yerine kullanıcıya gösterir.
    """
    dizinler = dizinler or profil_dizinleri()
    profiller: dict[str, Profil] = {}
    hatalar: list[tuple[Path, str]] = []

    for dizin in dizinler:
        if not dizin.is_dir():
            continue
        kullanici = not str(dizin).startswith("/usr/share")
        for yol in sorted(dizin.glob("*/profil.yaml")) + sorted(dizin.glob("*.yaml")):
            try:
                profil = profil_oku(yol, kullanici_profili=kullanici)
            except ProfilHatasi as hata:
                hatalar.append((yol, str(hata)))
                continue
            profiller.setdefault(profil.kimlik, profil)  # ilk dizin öncelikli

    return sorted(profiller.values(), key=lambda p: p.ad.casefold()), hatalar


def profil_bul(kimlik: str, dizinler: list[Path] | None = None) -> Profil:
    """Kimliğe göre tek profil döndürür (komut satırı ``--profil``)."""
    profiller, _hatalar = profilleri_yukle(dizinler)
    for profil in profiller:
        if profil.kimlik == kimlik:
            return profil
    bilinen = ", ".join(p.kimlik for p in profiller) or "-"
    raise ProfilHatasi(f"'{kimlik}' adlı profil yok. Bilinen profiller: {bilinen}")
