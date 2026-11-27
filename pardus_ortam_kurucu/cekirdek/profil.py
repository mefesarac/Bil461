"""YAML profil dosyalarının okunması.

Profil dosyası önce ``dogrulayici`` ile denetlenir; hata varsa profil
reddedilir ve ``ProfilHatasi`` içinde **tüm** hatalar listelenir. Hata
yoksa veri arayüzün kullandığı ``Profil`` nesnesine çevrilir.

Arayüzün ve komut satırının bağlı olduğu sözleşme değişmedi:
``profil_oku``, ``profilleri_yukle``, ``profil_bul`` ve ``ProfilHatasi``
aynı adlarla ve aynı dönüş değerleriyle duruyor.
"""

from __future__ import annotations

from pathlib import Path

from ..yollar import profil_dizinleri
from .dogrulayici import KAPALI_LISANSLI_PAKETLER, Bulgu, dosyayi_dogrula
from .modeller import IstegeBagliGrup, Profil

__all__ = [
    "KAPALI_LISANSLI_PAKETLER",
    "ProfilHatasi",
    "profil_bul",
    "profil_oku",
    "profilleri_yukle",
]


class ProfilHatasi(Exception):
    """Profil dosyası okunamadı ya da doğrulamayı geçemedi.

    ``bulgular`` alanında doğrulayıcının bulduğu hatalar ve uyarılar durur;
    ileti ise hepsini okunur biçimde içerir.
    """

    def __init__(self, ileti: str, bulgular: list[Bulgu] | None = None) -> None:
        super().__init__(ileti)
        self.bulgular = list(bulgular or [])


def _hata_iletisi(yol: Path, hatalar: list[Bulgu]) -> str:
    if len(hatalar) == 1:
        return f"{yol}: {_bulgu_metni(hatalar[0])}"
    satirlar = [f"{yol}: {len(hatalar)} hata"]
    satirlar += [f"  - {_bulgu_metni(b)}" for b in hatalar]
    return "\n".join(satirlar)


def _bulgu_metni(bulgu: Bulgu) -> str:
    return f"{bulgu.alan}: {bulgu.ileti}" if bulgu.alan else bulgu.ileti


def _gruplar(paketler: dict) -> tuple[IstegeBagliGrup, ...]:
    gruplar = []
    for kimlik, govde in (paketler.get("istege_bagli") or {}).items():
        if isinstance(govde, list):  # kısa biçim: grup: [paket, paket]
            govde = {"paketler": govde}
        gruplar.append(
            IstegeBagliGrup(
                kimlik=str(kimlik),
                aciklama=str(govde.get("aciklama") or kimlik),
                paketler=tuple(govde.get("paketler") or ()),
                varsayilan=bool(govde.get("varsayilan", False)),
            )
        )
    return tuple(gruplar)


def profil_oku(yol: Path, kullanici_profili: bool = False) -> Profil:
    """Tek bir ``profil.yaml`` dosyasını okur ve doğrular.

    Doğrulama hatası varsa ``ProfilHatasi`` fırlatır. Uyarılar (ör. betik
    dosyası bulunamadı) profili engellemez; kurulum planı bunları ayrıca
    gösterir.
    """
    veri, sonuc = dosyayi_dogrula(yol)
    if not sonuc.gecerli:
        raise ProfilHatasi(_hata_iletisi(yol, sonuc.hatalar), sonuc.bulgular)

    # Buradan sonra veri doğrulayıcıdan geçti: alanların türleri doğru.
    paketler = veri.get("paketler") or {}
    zorunlu = tuple(paketler.get("zorunlu") or ())
    gruplar = _gruplar(paketler)
    betikler = veri.get("betikler") or {}

    tum_paketler = set(zorunlu)
    for grup in gruplar:
        tum_paketler.update(grup.paketler)
    bildirilen_kapali = set(veri.get("kapali_lisansli") or ())

    pardus = veri.get("pardus")
    return Profil(
        kimlik=veri["kimlik"],
        ad=veri["ad"],
        aciklama=str(veri.get("aciklama") or ""),
        simge=veri.get("simge"),
        surum=int(veri.get("surum", 1)),
        pardus=None if pardus is None else str(pardus),
        depo_bilesenleri=tuple(veri.get("depo_bilesenleri") or ()),
        zorunlu_paketler=zorunlu,
        istege_bagli=gruplar,
        dosyalar=tuple(
            (girdi["kaynak"], girdi["hedef"]) for girdi in (veri.get("dosyalar") or ())
        ),
        betikler_once=tuple(betikler.get("once") or ()),
        betikler_sonra=tuple(betikler.get("sonra") or ()),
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
