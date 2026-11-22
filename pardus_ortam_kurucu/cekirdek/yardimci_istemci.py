"""Yetkili yardımcıyı başlatan istemci.

Yardımcının kendisi Mahmut'un bileşeni (``pkexec`` ile çalışan, paket
kuran / betik çalıştıran süreç). Burada arayüz tarafı var: süreci başlat,
planı standart girdisinden ver, çıktısındaki olayları satır satır oku.

Yardımcı henüz kurulu değilse ``sahte=True`` ile aynı protokolü üreten
bir benzetim kullanılır; arayüz ve komut satırı böylece yardımcıdan
bağımsız geliştirilip gösterilebiliyor.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

from ..yollar import yardimci_yolu
from .modeller import AdimTuru, Plan
from .olaylar import Olay, satir_coz


class YardimciHatasi(Exception):
    """Yardımcı süreç başlatılamadı."""


def plani_serilestir(plan: Plan) -> str:
    """Planı yardımcıya verilecek JSON'a çevirir.

    Yardımcı, güvenlik gereği profilin kendisini kendi dizininden yeniden
    okuyacak; buraya yalnızca *kullanıcının onayladığı seçimler* yazılır.
    """
    return json.dumps(
        {
            "profil": plan.profil.kimlik,
            "profil_dizini": str(plan.profil.kaynak_dizin),
            "secili_gruplar": list(plan.secili_gruplar),
            "deneme": plan.deneme,
            "acilacak_bilesenler": list(plan.acilacak_bilesenler),
            "beklenen_adimlar": [a.kimlik for a in plan.adimlar()],
        },
        ensure_ascii=False,
    )


def yardimci_kurulu_mu() -> bool:
    yol = yardimci_yolu()
    return yol.is_file() and os.access(yol, os.X_OK)


def _komut(plan: Plan, pkexec_kullan: bool) -> list[str]:
    yol = str(yardimci_yolu())
    komut = [yol, "--plan-stdin"]
    if plan.deneme:
        komut.append("--deneme")
    if pkexec_kullan and os.geteuid() != 0:
        if not shutil.which("pkexec"):
            raise YardimciHatasi("pkexec bulunamadı; polkit kurulu değil")
        return ["pkexec", *komut]
    return komut


def olaylari_akit(
    plan: Plan, sahte: bool | None = None, pkexec_kullan: bool = True
) -> Iterator[Olay]:
    """Kurulumu başlatır ve olayları üretildikçe döndürür.

    Üreteç olduğu için çağıran taraf (GTK'da ayrı iş parçacığı, komut
    satırında doğrudan döngü) arayüzü dondurmadan ilerleme gösterebilir.
    """
    if sahte is None:
        sahte = not yardimci_kurulu_mu()
    if sahte:
        from .sahte_yardimci import sahte_olaylar

        yield from sahte_olaylar(plan)
        return

    komut = _komut(plan, pkexec_kullan)
    try:
        surec = subprocess.Popen(
            komut,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )
    except OSError as hata:
        raise YardimciHatasi(f"Yardımcı süreç başlatılamadı: {hata}") from hata

    assert surec.stdin and surec.stdout
    try:
        surec.stdin.write(plani_serilestir(plan) + "\n")
        surec.stdin.close()
    except OSError:
        pass

    for satir in surec.stdout:
        olay = satir_coz(satir)
        if olay is not None:
            yield olay

    kod = surec.wait()
    if kod == 126:  # pkexec: kullanıcı yetkilendirmeyi reddetti
        yield Olay("bitti", {"durum": "iptal", "ileti": "Yetkilendirme reddedildi"})
    elif kod != 0:
        yield Olay(
            "bitti",
            {"durum": "basarisiz", "ileti": f"Yardımcı süreç {kod} koduyla çıktı"},
        )


def gunluk_yolu_tahmin(olaylar: list[Olay]) -> Path | None:
    for olay in olaylar:
        yol = olay.veri.get("gunluk")
        if yol:
            return Path(str(yol))
    return None


__all__ = [
    "AdimTuru",
    "YardimciHatasi",
    "gunluk_yolu_tahmin",
    "olaylari_akit",
    "plani_serilestir",
    "yardimci_kurulu_mu",
]
