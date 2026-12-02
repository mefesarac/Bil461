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

import json
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..cekirdek.dosya_araclari import icerik_ayni as _icerik_ayni
from ..cekirdek.dosya_araclari import sha256 as _sha256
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


def _dizinleri_olustur(dizin: Path) -> None:
    """Eksik hedef dizinlerini 0755 izinle oluşturur.

    ``mkdir(parents=True)`` çağıran sürecin umask'ını kullanır; pkexec
    altında bu 002 olabiliyor ve /etc altında grup yazılabilir dizin
    oluşuyordu (Pardus/Debian makinesinde yapılan gerçek denemede görüldü).
    """
    eksikler = []
    while not dizin.exists():
        eksikler.append(dizin)
        dizin = dizin.parent
    for yeni in reversed(eksikler):
        yeni.mkdir(exist_ok=True)
        os.chmod(yeni, 0o755)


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
                if _icerik_ayni(kaynak, hedef):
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
            _dizinleri_olustur(hedef.parent)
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


def dosya_geri_yukle(
    hedef: Path,
    yedek: Path | None,
    beklenen_sha256: str,
    yedek_koku: Path | None = None,
    deneme: bool = False,
) -> DosyaKopyaSonucu:
    """Bir oturumun yazdığı dosyayı eski haline döndürür (G-17).

    * Dosya oturumun yazdığı içerikte değilse (sonradan elle değiştirilmiş
      ya da silinmişse) dokunulmaz; kullanıcının emeği ezilmez.
    * Oturumdan önce dosya yoksa (``yedek`` None) dosya silinir.
    * Yoksa yedek atomik olarak (geçici dosya + ``os.replace``) geri konur.
    """
    hedef_yol_guvenli_mi(hedef)
    if yedek is not None:
        kok = (yedek_koku or yedek_kok_dizini()).resolve()
        if not yedek.resolve().is_relative_to(kok):
            raise YedeklemeHatasi(f"Yedek dosyası yedek dizininin dışında: {yedek}")
        if not yedek.is_file():
            raise YedeklemeHatasi(f"Yedek dosyası bulunamadı: {yedek}")

    if not hedef.is_file():
        return DosyaKopyaSonucu("atlandi", hedef, yedek, "dosya artık yok; dokunulmadı")
    try:
        mevcut = _sha256(hedef)
    except OSError as hata:
        raise YedeklemeHatasi(f"'{hedef}' okunamadı: {hata}") from hata
    if mevcut != beklenen_sha256:
        return DosyaKopyaSonucu(
            "atlandi", hedef, yedek, "dosya kurulumdan sonra değiştirilmiş; dokunulmadı"
        )

    if deneme:
        ileti = "deneme kipi (yedekten geri yüklenecek)" if yedek else "deneme kipi (silinecek)"
        return DosyaKopyaSonucu("atlandi", hedef, yedek, ileti)

    try:
        if yedek is None:
            hedef.unlink()
            return DosyaKopyaSonucu("basarili", hedef, None, "silindi")
        fd, gecici_ad = tempfile.mkstemp(
            prefix=f".{hedef.name}.", suffix=".pok-tmp", dir=str(hedef.parent)
        )
        gecici = Path(gecici_ad)
        try:
            with os.fdopen(fd, "wb") as cikis, yedek.open("rb") as giris:
                shutil.copyfileobj(giris, cikis)
                cikis.flush()
                os.fsync(cikis.fileno())
            os.chmod(gecici, stat.S_IMODE(os.stat(yedek).st_mode))
            os.replace(gecici, hedef)
        except BaseException:
            gecici.unlink(missing_ok=True)
            raise
    except OSError as hata:
        raise YedeklemeHatasi(f"'{hedef}' geri yüklenemedi: {hata}") from hata
    return DosyaKopyaSonucu("basarili", hedef, yedek, f"yedekten geri yüklendi: {yedek}")
