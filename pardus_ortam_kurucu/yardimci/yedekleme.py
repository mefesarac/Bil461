"""Yapılandırma dosyalarının yedeklenmesi ve atomik, tekrarlanabilir kopyalanması.

Özellikler:
* Hedef dosya kaynakla birebir aynıysa (içerik karşılaştırması) hiçbir şey
  yapılmaz ve yeniden yedek alınmaz (idempotentlik, G-12).
* Hedef dosya varsa ve farklıysa, üzerine yazılmadan önce
  ``/var/backups/pardus-ortam-kurucu/<oturum>/`` altına izinleri korunarak
  yedeklenir ve ``yedek-ozeti.json`` dosyasına kaydedilir (G-07).
* Kopyalama geçici dosya + ``os.replace`` ile atomik yapılır; elektrik
  kesintisinde yarı yazılmış yapılandırma dosyası kalmaz.
* Deneme kipinde dosya sisteminde hiçbir değişiklik yapılmaz.
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .guvenlik import hedef_yol_guvenli_mi

VARSAYILAN_YEDEK_DIZINI = Path("/var/backups/pardus-ortam-kurucu")


class YedeklemeHatasi(Exception):
    """Dosya yedekleme veya kopyalama başarısız oldu."""


@dataclass(frozen=True)
class DosyaKopyaSonucu:
    durum: str  # "basarili" | "atlandi"
    hedef: Path
    yedek_yolu: Path | None = None
    ileti: str = ""


def _sha256(yol: Path) -> str:
    ozet = hashlib.sha256()
    with yol.open("rb") as dosya:
        for parca in iter(lambda: dosya.read(65536), b""):
            ozet.update(parca)
    return ozet.hexdigest()


def yedek_kok_dizini() -> Path:
    cevre = os.environ.get("POK_YEDEK_DIZINI")
    if cevre:
        return Path(cevre)
    return VARSAYILAN_YEDEK_DIZINI


class YedekYoneticisi:
    """Bir kurulum oturumunda değişen dosyaların yedeğini yönetir."""

    def __init__(
        self,
        profil_kimlik: str,
        kok_dizin: Path | None = None,
        zaman: datetime | None = None,
    ) -> None:
        self.profil_kimlik = profil_kimlik
        self.kok_dizin = kok_dizin or yedek_kok_dizini()
        self.zaman = zaman or datetime.now()
        damga = self.zaman.strftime("%Y-%m-%d-%H%M%S")
        guvenli_ad = "".join(c if (c.isalnum() or c in "-_") else "_" for c in profil_kimlik)
        self.oturum_dizini = self.kok_dizin / f"{damga}-{guvenli_ad}"
        self._kayitlar: list[dict[str, str]] = []

    @property
    def kayitlar(self) -> list[dict[str, str]]:
        return list(self._kayitlar)

    def _ozeti_guncelle(self) -> None:
        ozet_dosyasi = self.oturum_dizini / "yedek-ozeti.json"
        icerik = {
            "profil": self.profil_kimlik,
            "zaman": self.zaman.isoformat(timespec="seconds"),
            "yedekler": self._kayitlar,
        }
        ozet_dosyasi.write_text(
            json.dumps(icerik, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def dosya_yedekle(self, hedef: Path) -> Path | None:
        """Var olan hedef dosyasını oturum yedek dizinine kopyalar."""
        if not hedef.exists():
            return None

        goreli = hedef.relative_to("/") if hedef.is_absolute() else hedef
        yedek_hedef = self.oturum_dizini / goreli
        try:
            yedek_hedef.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(hedef, yedek_hedef)
            self._kayitlar.append(
                {
                    "hedef": str(hedef),
                    "yedek": str(yedek_hedef),
                    "sha256": _sha256(yedek_hedef),
                }
            )
            self._ozeti_guncelle()
        except OSError as hata:
            raise YedeklemeHatasi(
                f"'{hedef}' yedeklenemedi ({yedek_hedef}): {hata}"
            ) from hata
        return yedek_hedef

    def dosya_kopyala(
        self,
        kaynak: Path,
        hedef: Path,
        deneme: bool = False,
    ) -> DosyaKopyaSonucu:
        """Kaynak dosyayı hedefe yedekli ve atomik olarak kopyalar."""
        hedef_yol_guvenli_mi(hedef)
        if not kaynak.is_file():
            raise YedeklemeHatasi(f"Kaynak dosya bulunamadı: {kaynak}")

        hedef_var = hedef.exists()
        if hedef_var:
            try:
                if filecmp.cmp(kaynak, hedef, shallow=False):
                    return DosyaKopyaSonucu(
                        durum="atlandi",
                        hedef=hedef,
                        yedek_yolu=None,
                        ileti="dosya zaten güncel",
                    )
            except OSError as hata:
                raise YedeklemeHatasi(f"Dosya karşılaştırılamadı ({hedef}): {hata}") from hata

        if deneme:
            ileti = (
                "deneme kipi (mevcut dosya yedeklenip güncellenecek)"
                if hedef_var
                else "deneme kipi (yeni dosya oluşturulacak)"
            )
            return DosyaKopyaSonucu(
                durum="atlandi",
                hedef=hedef,
                yedek_yolu=None,
                ileti=ileti,
            )

        mevcut_izin: int | None = None
        if hedef_var:
            try:
                mevcut_izin = stat.S_IMODE(os.stat(hedef).st_mode)
            except OSError:
                mevcut_izin = None

        yedek_yolu = self.dosya_yedekle(hedef) if hedef_var else None

        try:
            hedef.parent.mkdir(parents=True, exist_ok=True)
            fd, gecici_ad = tempfile.mkstemp(
                prefix=f".{hedef.name}.",
                suffix=".pok-tmp",
                dir=str(hedef.parent),
            )
            gecici_yol = Path(gecici_ad)
            try:
                with os.fdopen(fd, "wb") as cikis, kaynak.open("rb") as giris:
                    shutil.copyfileobj(giris, cikis)
                    cikis.flush()
                    os.fsync(cikis.fileno())

                if mevcut_izin is not None:
                    os.chmod(gecici_yol, mevcut_izin)
                else:
                    os.chmod(gecici_yol, 0o644)

                os.replace(gecici_yol, hedef)
            except Exception:
                try:
                    gecici_yol.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        except OSError as hata:
            raise YedeklemeHatasi(f"'{hedef}' yazılamadı: {hata}") from hata

        ileti = f"yedek: {yedek_yolu}" if yedek_yolu else "oluşturuldu"
        return DosyaKopyaSonucu(
            durum="basarili",
            hedef=hedef,
            yedek_yolu=yedek_yolu,
            ileti=ileti,
        )
