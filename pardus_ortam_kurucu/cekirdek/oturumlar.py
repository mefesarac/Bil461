"""Kurulum oturumu kayıtları ve geri alma planı (G-17).

Yetkili yardımcı her gerçek kurulumda (deneme kipi hariç) sistemde neyi
değiştirdiğini bir JSON dosyasına yazar::

    /var/lib/pardus-ortam-kurucu/oturumlar/2026-12-02-103000-hastane.json

Kayıt adım adım güncellenir; kurulum yarıda kesilse bile o ana kadar
yapılan değişiklikler geri alınabilir. Dosya herkes tarafından okunabilir
(0644), böylece arayüz root olmadan "geçmiş kurulumlar" listesini
gösterebilir; geri alma işini ise yine yetkili yardımcı yapar.

Kayıtta tutulanlar:

* ``kurulan_paketler``: kurulumdan önce ve sonra alınan kurulu paket
  listelerinin farkı. Yani profilde yazan paketler değil, bağımlılıklarla
  birlikte **bu oturumda sisteme gelen** paketlerin tamamı.
* ``dosyalar``: kopyalanan her yapılandırma dosyasının hedefi, varsa eski
  halinin yedeği ve yazılan içeriğin sha256 özeti. Özet, dosyanın sonradan
  elle değiştirilip değiştirilmediğini anlamak için kullanılır; değiştiyse
  geri alma o dosyaya dokunmaz.
* ``depo_dosyalari``: depo bileşeni açılırken değiştirilen APT kaynak
  dosyaları (aynı biçimde).
* ``betikler``: çalışan betikler. Betiklerin etkisi otomatik geri
  alınamaz; geri alma önizlemesinde bu ayrıca belirtilir.

Bu modül yalnızca standart kitaplığı kullanır; okuma tarafı root
gerektirmez.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from ..i18n import _
from ..yollar import UYGULAMA_ADI
from .modeller import Adim, AdimTuru

KAYIT_SURUMU = 1

#: Oturum kimliği: zaman damgası + profil kimliği. Komut satırında ve
#: dosya adında kullanıldığı için dar bir desenle doğrulanır.
OTURUM_DESENI = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{6}-[a-z0-9][a-z0-9_-]*$")


def oturum_dizini() -> Path:
    """Oturum kayıtlarının tutulduğu dizin."""
    cevre = os.environ.get("POK_OTURUM_DIZINI")
    if cevre:
        return Path(cevre)
    return Path("/var/lib") / UYGULAMA_ADI / "oturumlar"


@dataclass
class DosyaKaydi:
    hedef: str
    yedek: str | None  # None: dosya bu oturumda yeni oluşturuldu
    sha256: str  # oturumun yazdığı içeriğin özeti


@dataclass
class OturumKaydi:
    oturum: str
    profil: str
    profil_adi: str
    zaman: str
    durum: str = "suruyor"  # suruyor | basarili | basarisiz
    secili_gruplar: list[str] = field(default_factory=list)
    kurulan_paketler: list[str] = field(default_factory=list)
    dosyalar: list[DosyaKaydi] = field(default_factory=list)
    depo_dosyalari: list[DosyaKaydi] = field(default_factory=list)
    betikler: list[str] = field(default_factory=list)
    geri_alindi: str | None = None  # geri alındığı zaman
    surum: int = KAYIT_SURUMU

    # -- türetilmiş bilgiler ----------------------------------------------
    @property
    def geri_alinabilir(self) -> bool:
        """Geri alınacak bir şey var mı ve daha önce geri alınmadı mı?"""
        return self.geri_alindi is None and bool(
            self.kurulan_paketler or self.dosyalar or self.depo_dosyalari
        )

    @property
    def zaman_metni(self) -> str:
        try:
            return datetime.fromisoformat(self.zaman).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            return self.zaman

    def geri_alma_adimlari(self) -> list[Adim]:
        """Geri almanın ilerleme ekranında görünecek adımları.

        Sıra kurulumun tersidir: önce paketler kaldırılır, sonra dosyalar
        geri yüklenir, en son depo kaynakları eski haline döner.
        """
        adimlar: list[Adim] = []
        if self.kurulan_paketler:
            adimlar.append(
                Adim(
                    "geri:paketler",
                    AdimTuru.PAKET,
                    _("Paketler kaldırılıyor"),
                    ", ".join(self.kurulan_paketler),
                )
            )
        for kayit in reversed(self.dosyalar):
            adimlar.append(
                Adim(
                    f"geri:dosya:{kayit.hedef}",
                    AdimTuru.DOSYA,
                    _("Dosya geri yükleniyor") if kayit.yedek else _("Dosya siliniyor"),
                    kayit.hedef,
                )
            )
        for kayit in reversed(self.depo_dosyalari):
            adimlar.append(
                Adim(
                    f"geri:depo:{kayit.hedef}",
                    AdimTuru.DEPO,
                    _("Depo kaynağı geri yükleniyor"),
                    kayit.hedef,
                )
            )
        return adimlar

    # -- serileştirme -----------------------------------------------------
    def sozluk(self) -> dict:
        return asdict(self)

    @classmethod
    def sozlukten(cls, veri: dict) -> OturumKaydi:
        def dosyalar(liste) -> list[DosyaKaydi]:
            sonuc = []
            for oge in liste or []:
                if isinstance(oge, dict) and isinstance(oge.get("hedef"), str):
                    sonuc.append(
                        DosyaKaydi(
                            hedef=oge["hedef"],
                            yedek=oge.get("yedek") if isinstance(oge.get("yedek"), str) else None,
                            sha256=str(oge.get("sha256", "")),
                        )
                    )
            return sonuc

        return cls(
            oturum=str(veri["oturum"]),
            profil=str(veri.get("profil", "")),
            profil_adi=str(veri.get("profil_adi") or veri.get("profil", "")),
            zaman=str(veri.get("zaman", "")),
            durum=str(veri.get("durum", "")),
            secili_gruplar=[str(g) for g in veri.get("secili_gruplar") or []],
            kurulan_paketler=[str(p) for p in veri.get("kurulan_paketler") or []],
            dosyalar=dosyalar(veri.get("dosyalar")),
            depo_dosyalari=dosyalar(veri.get("depo_dosyalari")),
            betikler=[str(b) for b in veri.get("betikler") or []],
            geri_alindi=veri.get("geri_alindi"),
            surum=int(veri.get("surum", KAYIT_SURUMU)),
        )


def kayit_yolu(oturum: str, dizin: Path | None = None) -> Path:
    if not OTURUM_DESENI.match(oturum):
        raise ValueError(_("Geçersiz oturum kimliği: {0}").format(oturum))
    return (dizin or oturum_dizini()) / f"{oturum}.json"


def kayit_oku(oturum: str, dizin: Path | None = None) -> OturumKaydi:
    """Tek bir oturum kaydını okur. Bulunamazsa ``FileNotFoundError``."""
    yol = kayit_yolu(oturum, dizin)
    veri = json.loads(yol.read_text(encoding="utf-8"))
    return OturumKaydi.sozlukten(veri)


def kayit_yaz(kayit: OturumKaydi, dizin: Path | None = None) -> Path:
    """Kaydı atomik olarak (geçici dosya + ``os.replace``) yazar."""
    dizin = dizin or oturum_dizini()
    dizin.mkdir(parents=True, exist_ok=True)
    yol = kayit_yolu(kayit.oturum, dizin)
    fd, gecici = tempfile.mkstemp(prefix=f".{yol.name}.", dir=str(dizin))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as dosya:
            json.dump(kayit.sozluk(), dosya, ensure_ascii=False, indent=2)
            dosya.write("\n")
            dosya.flush()
            os.fsync(dosya.fileno())
        os.chmod(gecici, 0o644)
        os.replace(gecici, yol)
    except BaseException:
        Path(gecici).unlink(missing_ok=True)
        raise
    return yol


def oturumlari_listele(dizin: Path | None = None) -> list[OturumKaydi]:
    """Tüm oturum kayıtlarını en yeniden eskiye döndürür. Bozuk kayıtlar atlanır."""
    dizin = dizin or oturum_dizini()
    if not dizin.is_dir():
        return []
    kayitlar: list[OturumKaydi] = []
    for yol in dizin.glob("*.json"):
        if not OTURUM_DESENI.match(yol.stem):
            continue
        try:
            kayitlar.append(OturumKaydi.sozlukten(json.loads(yol.read_text(encoding="utf-8"))))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(kayitlar, key=lambda k: k.oturum, reverse=True)
