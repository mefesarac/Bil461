"""Eşzamanlılık denetimi: uygulama kilidi ve APT/dpkg kilit algılama.

İki paket işleminin aynı anda çalışması dpkg veritabanını bozabilir.
Bu modül iki koruma sağlar:
1. ``UygulamaKilidi``: Aynı anda iki Pardus Ortam Kurucu yardımcısının
   çalışmasını ``fcntl.flock`` ile engeller.
2. ``apt_kilidi_durumu`` / ``apt_kilidini_bekle``: ``/var/lib/dpkg/lock*``
   ve APT kilit dosyalarının başka bir süreç tarafından tutulup tutulmadığını
   çekirdek düzeyinde (``F_GETLK`` / ``flock``) denetler.
"""

from __future__ import annotations

import errno
import fcntl
import os
import shutil
import struct
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

VARSAYILAN_KILIT_DOSYASI = Path("/run/lock/pardus-ortam-kurucu.lock")

APT_KILIT_DOSYALARI: tuple[Path, ...] = (
    Path("/var/lib/dpkg/lock-frontend"),
    Path("/var/lib/dpkg/lock"),
    Path("/var/cache/apt/archives/lock"),
    Path("/var/lib/apt/lists/lock"),
)


class KilitHatasi(Exception):
    """Kilit alınamadı veya başka bir işlem sürüyor."""


def varsayilan_kilit_yolu() -> Path:
    cevre = os.environ.get("POK_KILIT_DOSYASI")
    if cevre:
        return Path(cevre)
    if os.geteuid() == 0:
        return VARSAYILAN_KILIT_DOSYASI
    return Path("/tmp/pardus-ortam-kurucu.lock")


class UygulamaKilidi:
    """Aynı anda yalnızca tek bir yardımcı örneğinin çalışmasını sağlar."""

    def __init__(self, kilit_yolu: Path | None = None) -> None:
        self.kilit_yolu = kilit_yolu or varsayilan_kilit_yolu()
        self._fd: int | None = None

    def al(self) -> None:
        self.kilit_yolu.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(self.kilit_yolu), os.O_CREAT | os.O_RDWR, 0o644)
        except OSError as hata:
            raise KilitHatasi(f"Kilit dosyası açılamadı ({self.kilit_yolu}): {hata}") from hata

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as hata:
            os.close(fd)
            if hata.errno in (errno.EACCES, errno.EAGAIN):
                raise KilitHatasi(
                    "Başka bir Pardus Ortam Kurucu işlemi zaten çalışıyor; "
                    "bitmesini bekleyin."
                ) from hata
            raise KilitHatasi(f"Kilit alınamadı: {hata}") from hata

        self._fd = fd
        try:
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        except OSError:
            pass

    def birak(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self) -> UygulamaKilidi:
        self.al()
        return self

    def __exit__(self, *_hata) -> None:
        self.birak()


def _dosya_fcntl_kilitli_mi(yol: Path) -> bool:
    """POSIX fcntl F_GETLK ile kilit tutan başka bir süreç var mı kontrol eder."""
    if not yol.exists():
        return False
    try:
        fd = os.open(str(yol), os.O_RDONLY)
    except OSError:
        return False
    try:
        # struct flock (Linux x86_64/arm64): l_type(h), l_whence(h), l_start(q), l_len(q), l_pid(i)
        fl = struct.pack("hhqqi", fcntl.F_WRLCK, os.SEEK_SET, 0, 0, 0)
        sonuc = fcntl.fcntl(fd, fcntl.F_GETLK, fl)
        l_type, _whence, _start, _len, _pid = struct.unpack("hhqqi", sonuc)
        return l_type != fcntl.F_UNLCK
    except OSError:
        return False
    finally:
        os.close(fd)


def _dosya_fuser_kilitli_mi(yol: Path) -> bool:
    """``fuser`` varsa kilit dosyasını açık tutan süreç olup olmadığına bakar."""
    if not yol.exists() or not shutil.which("fuser"):
        return False
    try:
        sonuc = subprocess.run(
            ["fuser", str(yol)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return bool(sonuc.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def apt_kilidi_durumu(
    kilit_dosyalari: tuple[Path, ...] = APT_KILIT_DOSYALARI,
) -> tuple[bool, str]:
    """APT veya dpkg kilidi başka bir süreçteyse ``(True, aciklama)`` döndürür."""
    for yol in kilit_dosyalari:
        if not yol.exists():
            continue
        if _dosya_fcntl_kilitli_mi(yol) or _dosya_fuser_kilitli_mi(yol):
            return (
                True,
                f"Paket yöneticisi meşgul ({yol} kilitli); başka bir APT/dpkg "
                "işleminin bitmesini bekleyin.",
            )
    return False, ""


def apt_kilidini_bekle(
    zaman_asimi: float = 0.0,
    aralik: float = 1.0,
    bildir: Callable[[str], None] | None = None,
    kilit_dosyalari: tuple[Path, ...] = APT_KILIT_DOSYALARI,
) -> None:
    """APT kilidi serbest kalana kadar bekler; süre aşımında ``KilitHatasi`` fırlatır."""
    baslangic = time.monotonic()
    bildirildi = False
    while True:
        mesgul, ileti = apt_kilidi_durumu(kilit_dosyalari)
        if not mesgul:
            return
        gecen = time.monotonic() - baslangic
        if zaman_asimi <= 0 or gecen >= zaman_asimi:
            raise KilitHatasi(ileti)
        if bildir and not bildirildi:
            bildir(ileti)
            bildirildi = True
        time.sleep(min(aralik, max(0.05, zaman_asimi - gecen)))
