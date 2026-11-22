"""Paket durumu sorgulama.

``python3-apt`` varsa onu, yoksa ``dpkg-query``/``apt-cache`` alt
süreçlerini kullanır. Hiçbiri yoksa (ör. Pardus dışı bir makinede
arayüz geliştirirken) her paket "kurulu değil" kabul edilir; böylece
arayüz Pardus olmayan bir sistemde de denenebilir.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

try:  # pragma: no cover - ortama bağlı
    import apt  # type: ignore

    _APT_VAR = True
except Exception:  # pragma: no cover
    apt = None  # type: ignore
    _APT_VAR = False


@dataclass(frozen=True)
class PaketBilgisi:
    kurulu: bool
    bulundu: bool
    surum: str | None = None


class PaketSorgulayici:
    """Paket durumlarını tek seferde önbellekleyerek sorgular."""

    def __init__(self, apt_kullan: bool | None = None) -> None:
        self._onbellek: dict[str, PaketBilgisi] = {}
        self._apt_onbellek = None
        if apt_kullan is None:
            apt_kullan = _APT_VAR
        if apt_kullan and _APT_VAR:
            try:
                self._apt_onbellek = apt.Cache()
            except Exception:
                self._apt_onbellek = None

    @property
    def gercek_veri(self) -> bool:
        """Sistemden gerçek veri okunabiliyor mu?"""
        return self._apt_onbellek is not None or bool(shutil.which("dpkg-query"))

    def sorgula(self, ad: str) -> PaketBilgisi:
        if ad not in self._onbellek:
            self._onbellek[ad] = self._sorgula(ad)
        return self._onbellek[ad]

    def _sorgula(self, ad: str) -> PaketBilgisi:
        if self._apt_onbellek is not None:
            try:
                paket = self._apt_onbellek[ad]
            except KeyError:
                return PaketBilgisi(kurulu=False, bulundu=False)
            surum = paket.installed.version if paket.installed else (
                paket.candidate.version if paket.candidate else None
            )
            return PaketBilgisi(kurulu=paket.is_installed, bulundu=True, surum=surum)

        if not shutil.which("dpkg-query"):
            return PaketBilgisi(kurulu=False, bulundu=True)

        kurulu = False
        surum = None
        try:
            sonuc = subprocess.run(
                ["dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", ad],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if sonuc.returncode == 0 and sonuc.stdout.strip():
                parcalar = sonuc.stdout.split()
                kurulu = parcalar[0] == "installed"
                surum = parcalar[1] if len(parcalar) > 1 else None
        except (OSError, subprocess.SubprocessError):
            pass

        bulundu = True
        if not kurulu and shutil.which("apt-cache"):
            try:
                sonuc = subprocess.run(
                    ["apt-cache", "policy", ad],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                bulundu = bool(sonuc.stdout.strip()) and sonuc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                bulundu = True
        return PaketBilgisi(kurulu=kurulu, bulundu=bulundu, surum=surum)
