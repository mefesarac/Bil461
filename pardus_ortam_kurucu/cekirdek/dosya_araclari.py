"""Dosya içeriği karşılaştırma ve özet (sha256) yardımcıları.

Hem plan (önizleme) hem yetkili yardımcı (kopyalama, geri alma) aynı
karşılaştırmayı kullanır. ``filecmp.cmp`` bilerek kullanılmıyor: boyutu ve
değiştirilme zamanı aynı olan dosyalar için önbellekteki eski sonucu
döndürebiliyor; aynı saniye içinde değişen kısa bir yapılandırma dosyası
"aynı" sanılıp kopyalanmadan atlanıyordu.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_PARCA = 65536


def icerik_ayni(a: Path, b: Path) -> bool:
    """İki dosyanın içeriği bayt bayt aynı mı?"""
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as fa, b.open("rb") as fb:
        while True:
            pa = fa.read(_PARCA)
            pb = fb.read(_PARCA)
            if pa != pb:
                return False
            if not pa:
                return True


def sha256(yol: Path) -> str:
    ozet = hashlib.sha256()
    with yol.open("rb") as dosya:
        for parca in iter(lambda: dosya.read(_PARCA), b""):
            ozet.update(parca)
    return ozet.hexdigest()
