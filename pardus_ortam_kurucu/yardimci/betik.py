"""Kurulum öncesi ve sonrası betiklerin güvenli çalıştırılması.

Betikler kabuk dizesi birleştirilerek (``shell=True``) değil, doğrudan
``exec`` (``subprocess.Popen`` argüman listesi) ile ayrı süreç olarak
çalıştırılır; böylece komut enjeksiyonu önlenir. Standart çıktı ve hata
akışları ``selectors`` ile eşzamanlı okunarak kilitlenme olmadan günlüğe
ve arayüze akıtılır.
"""

from __future__ import annotations

import os
import selectors
import subprocess
from collections.abc import Callable
from pathlib import Path

#: Alt süreçlere aktarılan temiz çevre değişkenleri.
GUVENLI_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class BetikHatasi(Exception):
    """Betik çalıştırılamadı veya sıfırdan farklı çıkış koduyla sonlandı."""


def _temiz_cevre(profil_kimlik: str, deneme: bool) -> dict[str, str]:
    return {
        "PATH": GUVENLI_PATH,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
        "HOME": "/root",
        "POK_PROFIL": profil_kimlik,
        "POK_DENEME": "1" if deneme else "0",
    }


def _komut_hazirla(betik_yolu: Path) -> list[str]:
    """Çalıştırılabilir betiği doğrudan, değilse /bin/sh ile başlatır."""
    if os.access(betik_yolu, os.X_OK):
        return [str(betik_yolu)]
    return ["/bin/sh", str(betik_yolu)]


def betik_calistir(
    betik_yolu: Path,
    profil_kimlik: str,
    deneme: bool = False,
    satir_geri_cagrisi: Callable[[str, str], None] | None = None,
    zaman_asimi: float = 600.0,
) -> tuple[str, str]:
    """Tek bir betiği çalıştırır ve ``(durum, ileti)`` döndürür."""
    if not betik_yolu.is_file():
        raise BetikHatasi(f"Betik bulunamadı: {betik_yolu}")

    if deneme:
        if satir_geri_cagrisi:
            satir_geri_cagrisi("yardimci", f"[deneme] Betik çalıştırılmadı: {betik_yolu.name}")
        return "atlandi", "deneme kipi"

    komut = _komut_hazirla(betik_yolu)
    try:
        surec = subprocess.Popen(
            komut,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=_temiz_cevre(profil_kimlik, deneme=False),
            cwd=str(betik_yolu.parent),
        )
    except OSError as hata:
        raise BetikHatasi(f"Betik başlatılamadı ({betik_yolu.name}): {hata}") from hata

    assert surec.stdout is not None and surec.stderr is not None

    secici = selectors.DefaultSelector()
    secici.register(surec.stdout, selectors.EVENT_READ, data="stdout")
    secici.register(surec.stderr, selectors.EVENT_READ, data="stderr")

    son_hata_satiri = ""
    try:
        while secici.get_map():
            olaylar = secici.select(timeout=1.0)
            if not olaylar and surec.poll() is not None:
                break
            for anahtar, _maske in olaylar:
                akis = anahtar.data
                dosya = anahtar.fileobj
                satir = dosya.readline()
                if not satir:
                    secici.unregister(dosya)
                    continue
                temiz = satir.rstrip("\r\n")
                if akis == "stderr" and temiz:
                    son_hata_satiri = temiz
                if satir_geri_cagrisi and temiz:
                    satir_geri_cagrisi(akis, temiz)
        kod = surec.wait(timeout=zaman_asimi)
    except subprocess.TimeoutExpired as hata:
        surec.kill()
        surec.wait()
        raise BetikHatasi(
            f"Betik zaman aşımına uğradı ({betik_yolu.name}, {int(zaman_asimi)} sn)"
        ) from hata
    finally:
        secici.close()
        surec.stdout.close()
        surec.stderr.close()

    if kod != 0:
        ayrinti = f" ({son_hata_satiri})" if son_hata_satiri else ""
        raise BetikHatasi(
            f"Betik hata koduyla çıktı ({betik_yolu.name}, kod={kod}){ayrinti}"
        )

    return "basarili", ""
