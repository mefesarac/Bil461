"""Çekirdek veri tipleri.

Arayüz katmanı yalnızca bu tiplere bakar. Profil dosyasının ayrıştırılması
(Merve) ve adımların yürütülmesi (Mahmut) değişse de arayüzün
değişmemesi için alanlar burada sabitlendi.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from pathlib import Path

from ..i18n import _


class AdimTuru(enum.Enum):
    """Kurulum planındaki adım türleri (yürütülme sırasıyla)."""

    ONKOSUL = "onkosul"
    DEPO = "depo"
    BETIK_ONCE = "betik_once"
    PAKET = "paket"
    DOSYA = "dosya"
    BETIK_SONRA = "betik_sonra"


@dataclass(frozen=True)
class PaketDurumu:
    """Profilde istenen tek bir paket ve sistemdeki durumu."""

    ad: str
    kurulu: bool = False
    kapali_lisans: bool = False
    grup: str | None = None  # None -> zorunlu paket, aksi halde grup kimliği
    surum: str | None = None
    bulunamadi: bool = False

    @property
    def kurulacak(self) -> bool:
        return not self.kurulu and not self.bulunamadi


@dataclass(frozen=True)
class DosyaDegisimi:
    """Kopyalanacak yapılandırma dosyası (G-07)."""

    kaynak: Path
    hedef: Path
    hedef_var: bool = False  # varsa yedeklenecek
    ayni: bool = False  # içerik aynıysa adım atlanır (G-12)


@dataclass(frozen=True)
class BetikAdimi:
    """Kurulum öncesi/sonrası çalışacak betik (G-06)."""

    yol: Path
    tur: AdimTuru
    aciklama: str = ""


@dataclass(frozen=True)
class IstegeBagliGrup:
    """Onay kutusuyla seçilebilen paket grubu (G-13)."""

    kimlik: str
    aciklama: str
    paketler: tuple[str, ...]
    varsayilan: bool = False


@dataclass(frozen=True)
class Profil:
    """Bir kullanım alanını tarif eden profil (YAML dosyasının karşılığı)."""

    kimlik: str
    ad: str
    aciklama: str = ""
    simge: str | None = None
    surum: int = 1
    pardus: str | None = None
    depo_bilesenleri: tuple[str, ...] = ()
    zorunlu_paketler: tuple[str, ...] = ()
    istege_bagli: tuple[IstegeBagliGrup, ...] = ()
    dosyalar: tuple[tuple[str, str], ...] = ()  # (kaynak, hedef)
    betikler_once: tuple[str, ...] = ()
    betikler_sonra: tuple[str, ...] = ()
    kapali_lisansli: frozenset[str] = frozenset()  # G-21
    kaynak_dizin: Path = Path(".")
    kullanici_profili: bool = False  # G-16: ek uyarı gösterilir
    temel: str | None = None  # G-14: temel alınan profilin kimliği
    #: Temel profillerin klasörleri. Temelden gelen dosya ve betik yolları
    #: mutlak tutulur; yetkili yardımcı bunların yalnızca bu klasörlerde
    #: durduğunu doğrular.
    temel_dizinleri: tuple[Path, ...] = ()
    #: Kullanıcı profilinin YAML'dan okunmuş hali (G-16). Yetkili yardımcı
    #: kullanıcının dosyasını kendisi açmaz; önizlemede onaylanan içerik
    #: bununla gönderilir ve yardımcıda yeniden doğrulanır.
    ham_veri: dict | None = field(default=None, compare=False, hash=False, repr=False)

    def grup(self, kimlik: str) -> IstegeBagliGrup | None:
        for g in self.istege_bagli:
            if g.kimlik == kimlik:
                return g
        return None


class AdimDurumu(enum.Enum):
    BEKLIYOR = "bekliyor"
    CALISIYOR = "calisiyor"
    BASARILI = "basarili"
    ATLANDI = "atlandi"
    BASARISIZ = "basarisiz"


@dataclass
class Adim:
    """Planın tek bir satırı; ilerleme ve özet ekranları bunu gösterir."""

    kimlik: str
    tur: AdimTuru
    baslik: str
    ayrinti: str = ""
    durum: AdimDurumu = AdimDurumu.BEKLIYOR
    ileti: str = ""


@dataclass(frozen=True)
class OnkosulSonucu:
    """Kurulum öncesi kontrol (G-15)."""

    kimlik: str
    baslik: str
    gecti: bool
    ileti: str = ""
    engelleyici: bool = True


@dataclass
class Plan:
    """Onaydan önce kullanıcıya gösterilen kurulum planı (G-02, G-03)."""

    profil: Profil
    paketler: tuple[PaketDurumu, ...] = ()
    dosyalar: tuple[DosyaDegisimi, ...] = ()
    betikler: tuple[BetikAdimi, ...] = ()
    acilacak_bilesenler: tuple[str, ...] = ()  # G-20
    secili_gruplar: tuple[str, ...] = ()
    deneme: bool = False
    onkosullar: tuple[OnkosulSonucu, ...] = ()
    uyarilar: tuple[str, ...] = field(default_factory=tuple)

    # --- arayüzün kullandığı türetilmiş bilgiler -------------------------
    @property
    def kurulacak_paketler(self) -> tuple[PaketDurumu, ...]:
        return tuple(p for p in self.paketler if p.kurulacak)

    @property
    def kurulu_paketler(self) -> tuple[PaketDurumu, ...]:
        return tuple(p for p in self.paketler if p.kurulu)

    @property
    def bulunamayan_paketler(self) -> tuple[PaketDurumu, ...]:
        return tuple(p for p in self.paketler if p.bulunamadi)

    @property
    def kapali_lisanslilar(self) -> tuple[PaketDurumu, ...]:
        return tuple(p for p in self.paketler if p.kapali_lisans)

    @property
    def degisecek_dosyalar(self) -> tuple[DosyaDegisimi, ...]:
        return tuple(d for d in self.dosyalar if not d.ayni)

    @property
    def engelleyici_onkosullar(self) -> tuple[OnkosulSonucu, ...]:
        return tuple(o for o in self.onkosullar if not o.gecti and o.engelleyici)

    @property
    def baslatilabilir(self) -> bool:
        return not self.engelleyici_onkosullar

    @property
    def bos(self) -> bool:
        """Yapılacak hiçbir şey yoksa (ikinci çalıştırma, G-12)."""
        return not (
            self.kurulacak_paketler
            or self.degisecek_dosyalar
            or self.betikler
            or self.acilacak_bilesenler
        )

    def adimlar(self) -> list[Adim]:
        """Planı ilerleme ekranının göstereceği adım listesine çevirir."""
        adimlar: list[Adim] = []
        for bilesen in self.acilacak_bilesenler:
            adimlar.append(
                Adim(f"depo:{bilesen}", AdimTuru.DEPO, _("Depo bileşeni açılıyor"), bilesen)
            )
        for betik in self.betikler:
            if betik.tur is AdimTuru.BETIK_ONCE:
                adimlar.append(
                    Adim(f"betik:{betik.yol}", AdimTuru.BETIK_ONCE, _("Betik"), betik.yol.name)
                )
        if self.kurulacak_paketler:
            adimlar.append(
                Adim(
                    "paketler",
                    AdimTuru.PAKET,
                    _("Paketler kuruluyor"),
                    ", ".join(p.ad for p in self.kurulacak_paketler),
                )
            )
        for dosya in self.degisecek_dosyalar:
            adimlar.append(
                Adim(f"dosya:{dosya.hedef}", AdimTuru.DOSYA, _("Dosya"), str(dosya.hedef))
            )
        for betik in self.betikler:
            if betik.tur is AdimTuru.BETIK_SONRA:
                adimlar.append(
                    Adim(f"betik:{betik.yol}", AdimTuru.BETIK_SONRA, _("Betik"), betik.yol.name)
                )
        return adimlar
