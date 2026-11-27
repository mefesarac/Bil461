"""Kalıcı kurulum günlüğü mekanizması.

Her kurulum oturumu için ``/var/log/pardus-ortam-kurucu`` (veya testlerde
``POK_GUNLUK_DIZINI``) altında zaman damgalı bir günlük dosyası oluşturulur.
Dosya izinleri ``0o644`` olarak ayarlanır; böylece root olmayan grafik
arayüz kullanıcısı özet ekranındaki "Günlüğü aç" düğmesiyle dosyayı
okuyabilir.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import TextIO

from ..yollar import gunluk_dizini


def gunluk_kok_dizini() -> Path:
    cevre = os.environ.get("POK_GUNLUK_DIZINI")
    if cevre:
        return Path(cevre)
    if os.geteuid() == 0:
        return gunluk_dizini()
    return Path("/tmp/pardus-ortam-kurucu-gunluk")


class KurulumGunlugu:
    """Tek bir kurulum oturumunun tüm adımlarını ve çıktılarını dosyaya yazar."""

    def __init__(
        self,
        profil_kimlik: str,
        kok_dizin: Path | None = None,
        zaman: datetime | None = None,
    ) -> None:
        self.profil_kimlik = profil_kimlik
        self.kok_dizin = kok_dizin or gunluk_kok_dizini()
        self.zaman = zaman or datetime.now()
        damga = self.zaman.strftime("%Y-%m-%d-%H%M%S")
        guvenli_ad = "".join(c if (c.isalnum() or c in "-_") else "_" for c in profil_kimlik)
        self.yol = self.kok_dizin / f"{damga}-{guvenli_ad}.log"
        self._dosya: TextIO | None = None

    def ac(self) -> Path:
        try:
            self.kok_dizin.mkdir(parents=True, exist_ok=True)
            os.chmod(self.kok_dizin, 0o755)
        except OSError:
            # İzin yoksa /tmp altına düş (ör. root olmayan deneme çalıştırması)
            self.kok_dizin = Path("/tmp/pardus-ortam-kurucu-gunluk")
            self.kok_dizin.mkdir(parents=True, exist_ok=True)
            self.yol = self.kok_dizin / self.yol.name

        self._dosya = self.yol.open("a", encoding="utf-8", buffering=1)
        try:
            os.chmod(self.yol, 0o644)
        except OSError:
            pass
        return self.yol

    def kapat(self) -> None:
        if self._dosya is not None:
            try:
                self._dosya.flush()
                self._dosya.close()
            except OSError:
                pass
            self._dosya = None

    def _damga(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def yaz(self, ileti: str, seviye: str = "BILGI") -> None:
        if self._dosya is None:
            return
        self._dosya.write(f"[{self._damga()}] [{seviye}] {ileti}\n")
        self._dosya.flush()

    def baslik_yaz(
        self,
        profil_kimlik: str,
        secili_gruplar: tuple[str, ...],
        deneme: bool,
    ) -> None:
        self.yaz("=== Pardus Ortam Kurucu — Kurulum Oturumu ===")
        self.yaz(f"Profil: {profil_kimlik}")
        self.yaz(f"Seçili gruplar: {', '.join(secili_gruplar) if secili_gruplar else '(yok)'}")
        self.yaz(f"Deneme kipi: {'evet' if deneme else 'hayır'}")
        self.yaz(f"UID/EUID: {os.getuid()}/{os.geteuid()}  PID: {os.getpid()}")

    def satir_ekle(self, adim_kimlik: str, akis: str, satir: str) -> None:
        if self._dosya is None:
            return
        temiz = satir.rstrip("\r\n")
        if not temiz:
            return
        self._dosya.write(f"[{self._damga()}] [{adim_kimlik}/{akis}] {temiz}\n")
        self._dosya.flush()

    def ozet_yaz(
        self,
        basarili: int,
        atlandi: int,
        basarisiz: int,
        durum: str,
        hata_iletisi: str = "",
    ) -> None:
        self.yaz("--- Oturum Özeti ---")
        self.yaz(
            f"Durum: {durum} | Başarılı: {basarili}, Atlanan: {atlandi}, Başarısız: {basarisiz}"
        )
        if hata_iletisi:
            self.yaz(f"Hata: {hata_iletisi}", seviye="HATA")
        self.yaz("=== Oturum Sonu ===")

    def __enter__(self) -> KurulumGunlugu:
        self.ac()
        return self

    def __exit__(self, *_hata) -> None:
        self.kapat()
