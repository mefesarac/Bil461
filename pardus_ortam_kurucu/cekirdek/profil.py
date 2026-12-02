"""YAML profil dosyalarının okunması.

Profil dosyası önce ``dogrulayici`` ile denetlenir; hata varsa profil
reddedilir ve ``ProfilHatasi`` içinde **tüm** hatalar listelenir. Hata
yoksa veri arayüzün kullandığı ``Profil`` nesnesine çevrilir.

Arayüzün ve komut satırının bağlı olduğu sözleşme değişmedi:
``profil_oku``, ``profilleri_yukle``, ``profil_bul`` ve ``ProfilHatasi``
aynı adlarla ve aynı dönüş değerleriyle duruyor.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..yollar import kullanici_profil_dizini, profil_dizinleri, temel_arama_dizinleri
from .dogrulayici import KAPALI_LISANSLI_PAKETLER, Bulgu, dosyayi_dogrula
from .modeller import IstegeBagliGrup, Profil

__all__ = [
    "KAPALI_LISANSLI_PAKETLER",
    "ProfilHatasi",
    "kullanici_profili_oku",
    "profil_bul",
    "profil_oku",
    "profil_verisinden",
    "profilleri_birlestir",
    "profilleri_yukle",
    "temeli_coz",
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


#: Temel alma zincirinin en fazla derinliği (G-14).
EN_FAZLA_TEMEL_DERINLIGI = 5


def _profil_koku(yol: Path) -> Path:
    """Profilin bulunduğu profiller dizini (temel profil burada aranır)."""
    return yol.parent.parent if yol.name == "profil.yaml" else yol.parent


def profil_verisinden(
    veri: dict, kaynak_dizin: Path, kullanici_profili: bool = False
) -> Profil:
    """Doğrulayıcıdan geçmiş veriyi ``Profil`` nesnesine çevirir.

    ``temel`` alanı burada çözülmez; yalnızca kimliği saklanır. Temel
    profilin birleştirilmesi ``profilleri_birlestir`` ile yapılır.
    """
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
        kaynak_dizin=kaynak_dizin,
        kullanici_profili=kullanici_profili,
        temel=veri.get("temel"),
        ham_veri=veri if kullanici_profili else None,
    )


def _sirali_birlesim(*listeler) -> tuple:
    gorulen: dict = {}
    for liste in listeler:
        for oge in liste:
            gorulen.setdefault(oge, None)
    return tuple(gorulen)


def profilleri_birlestir(temel: Profil, cocuk: Profil) -> Profil:
    """``cocuk`` profili ``temel`` profilin üzerine kurar (G-14).

    Kurallar:

    * Paketler, depo bileşenleri ve kapalı lisans işaretleri birleşir
      (önce temelinkiler).
    * Aynı kimlikli isteğe bağlı grup varsa çocuğunki geçerlidir.
    * Dosyalar birleşir; aynı hedefe iki dosya varsa çocuğunki geçerlidir.
    * Betikler: önce temelin betikleri, sonra çocuğunkiler.
    * Kimlik, ad, açıklama çocuktan; simge ve Pardus koşulu yazılmamışsa
      temelden gelir.

    Temelden gelen dosya ve betik yolları mutlak yola çevrilir, çünkü
    birleşik profilin ``kaynak_dizin``i çocuğun klasörüdür.
    """

    def mutlak(yol: str) -> str:
        return yol if Path(yol).is_absolute() else str(temel.kaynak_dizin / yol)

    gruplar: dict[str, IstegeBagliGrup] = {g.kimlik: g for g in temel.istege_bagli}
    for grup in cocuk.istege_bagli:
        gruplar[grup.kimlik] = grup

    dosyalar: dict[str, tuple[str, str]] = {
        hedef: (mutlak(kaynak), hedef) for kaynak, hedef in temel.dosyalar
    }
    for kaynak, hedef in cocuk.dosyalar:
        dosyalar[hedef] = (kaynak, hedef)

    return replace(
        cocuk,
        simge=cocuk.simge or temel.simge,
        pardus=cocuk.pardus or temel.pardus,
        depo_bilesenleri=_sirali_birlesim(temel.depo_bilesenleri, cocuk.depo_bilesenleri),
        zorunlu_paketler=_sirali_birlesim(temel.zorunlu_paketler, cocuk.zorunlu_paketler),
        istege_bagli=tuple(gruplar.values()),
        dosyalar=tuple(dosyalar.values()),
        betikler_once=_sirali_birlesim(
            (mutlak(b) for b in temel.betikler_once), cocuk.betikler_once
        ),
        betikler_sonra=_sirali_birlesim(
            (mutlak(b) for b in temel.betikler_sonra), cocuk.betikler_sonra
        ),
        kapali_lisansli=temel.kapali_lisansli | cocuk.kapali_lisansli,
        temel_dizinleri=(*temel.temel_dizinleri, temel.kaynak_dizin),
    )


def _temel_yolunu_bul(kimlik: str, dizinler: list[Path]) -> Path | None:
    for dizin in dizinler:
        for aday in (dizin / kimlik / "profil.yaml", dizin / f"{kimlik}.yaml"):
            if aday.is_file():
                return aday
    return None


def temeli_coz(
    profil: Profil,
    arama_dizinleri: list[Path],
    _zincir: tuple[str, ...] = (),
) -> Profil:
    """Profilin ``temel`` alanını çözüp birleşik profili döndürür."""
    if not profil.temel:
        return profil
    zincir = (*_zincir, profil.kimlik)
    if profil.temel in zincir:
        raise ProfilHatasi(
            f"{profil.kimlik}: temel alma döngüsü: {' → '.join((*zincir, profil.temel))}"
        )
    if len(zincir) > EN_FAZLA_TEMEL_DERINLIGI:
        raise ProfilHatasi(f"{profil.kimlik}: temel alma zinciri çok uzun")
    yol = _temel_yolunu_bul(profil.temel, arama_dizinleri)
    if yol is None:
        raise ProfilHatasi(
            f"{profil.kimlik}: temel alınan '{profil.temel}' profili bulunamadı"
        )
    temel = profil_oku(yol, arama_dizinleri=arama_dizinleri, _zincir=zincir)
    if temel.kimlik != profil.temel:
        raise ProfilHatasi(
            f"{profil.kimlik}: temel profil kimliği uyuşmuyor "
            f"('{profil.temel}' istendi, '{temel.kimlik}' bulundu)"
        )
    return profilleri_birlestir(temel, profil)


def profil_oku(
    yol: Path,
    kullanici_profili: bool = False,
    arama_dizinleri: list[Path] | None = None,
    _zincir: tuple[str, ...] = (),
) -> Profil:
    """Tek bir ``profil.yaml`` dosyasını okur ve doğrular.

    Doğrulama hatası varsa ``ProfilHatasi`` fırlatır. Uyarılar (ör. betik
    dosyası bulunamadı) profili engellemez; kurulum planı bunları ayrıca
    gösterir.

    Profil ``temel:`` ile başka bir profili temel alıyorsa (G-14) temel
    profil ``arama_dizinleri`` içinde aranır. Verilmezse yalnızca profilin
    kendi profiller dizinine bakılır; böylece yetkili yardımcı temel
    profili de aynı güvenilir dizinden okumuş olur.
    """
    veri, sonuc = dosyayi_dogrula(yol)
    if not sonuc.gecerli:
        raise ProfilHatasi(_hata_iletisi(yol, sonuc.hatalar), sonuc.bulgular)

    # Buradan sonra veri doğrulayıcıdan geçti: alanların türleri doğru.
    profil = profil_verisinden(veri, yol.parent, kullanici_profili)
    if arama_dizinleri is None:
        arama_dizinleri = [_profil_koku(yol)]
    return temeli_coz(profil, arama_dizinleri, _zincir)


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
        kullanici = dizin == kullanici_profil_dizini()
        # Temel profil önce kendi dizininde, sonra sistem dizinlerinde aranır;
        # kullanıcı profilleri için yalnızca sistem dizinlerinde (bkz.
        # yollar.temel_arama_dizinleri).
        arama = temel_arama_dizinleri()
        if not kullanici and dizin not in arama:
            arama = [dizin, *arama]
        for yol in sorted(dizin.glob("*/profil.yaml")) + sorted(dizin.glob("*.yaml")):
            try:
                profil = profil_oku(yol, kullanici_profili=kullanici, arama_dizinleri=arama)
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


def kullanici_profili_oku(yol: Path) -> Profil:
    """Kullanıcının seçtiği bir profil dosyasını okur (G-16).

    Profil "sistem dışı" olarak işaretlenir: önizlemede uyarı gösterilir ve
    yetkili yardımcı yalnızca paket ve depo bileşeni içeren kullanıcı
    profillerini uygular (betik ve dosya içerenleri reddeder).
    """
    return profil_oku(
        yol, kullanici_profili=True, arama_dizinleri=temel_arama_dizinleri()
    )
