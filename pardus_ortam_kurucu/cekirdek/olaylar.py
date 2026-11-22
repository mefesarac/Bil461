"""Yetkili yardımcı ile arayüz arasındaki olay protokolü.

Yardımcı süreç (``pkexec`` ile başlatılır) standart çıktısına **satır
başına bir JSON nesnesi** yazar; arayüz ve komut satırı bu satırları
okuyarak ilerlemeyi gösterir. Protokolün satır tabanlı olması, arayüzün
yardımcıyı beklerken donmamasını (ayrı süreç + satır satır okuma) ve aynı
akışın günlüğe de yazılabilmesini sağlıyor.

Olay türleri::

    {"olay": "baslangic", "gunluk": "/var/log/.../2026-11-22-1530.log", "adim_sayisi": 7}
    {"olay": "adim_basladi", "kimlik": "paketler", "tur": "paket", "baslik": "..."}
    {"olay": "ilerleme", "kimlik": "paketler", "yuzde": 42.0, "ileti": "openjdk-21-jre kuruluyor"}
    {"olay": "gunluk", "kimlik": "paketler", "akis": "stdout", "satir": "..."}
    {"olay": "adim_bitti", "kimlik": "paketler", "durum": "basarili", "ileti": ""}
    {"olay": "bitti", "durum": "basarili", "gunluk": "...", "ozet": {...}}
    {"olay": "hata", "ileti": "..."}

``durum`` değerleri ``AdimDurumu`` ile aynıdır.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Olay:
    tur: str
    veri: dict[str, Any] = field(default_factory=dict)

    # Sık kullanılan alanlar için kısayollar
    @property
    def kimlik(self) -> str:
        return str(self.veri.get("kimlik", ""))

    @property
    def ileti(self) -> str:
        return str(self.veri.get("ileti", ""))

    @property
    def durum(self) -> str:
        return str(self.veri.get("durum", ""))

    @property
    def yuzde(self) -> float | None:
        deger = self.veri.get("yuzde")
        return float(deger) if isinstance(deger, (int, float)) else None


def olay_yaz(tur: str, **veri: Any) -> str:
    """Yardımcı tarafında kullanılacak biçimlendirici."""
    return json.dumps({"olay": tur, **veri}, ensure_ascii=False)


def satir_coz(satir: str) -> Olay | None:
    """Yardımcıdan gelen tek satırı ``Olay``a çevirir.

    Protokole uymayan satırlar (ör. alt süreçlerin kaçan çıktısı) atılmaz,
    ``gunluk`` olayı olarak sarılır; böylece hata ayıklarken kaybolmaz.
    """
    satir = satir.strip()
    if not satir:
        return None
    try:
        veri = json.loads(satir)
    except json.JSONDecodeError:
        return Olay("gunluk", {"satir": satir, "akis": "ham"})
    if not isinstance(veri, dict) or "olay" not in veri:
        return Olay("gunluk", {"satir": satir, "akis": "ham"})
    tur = str(veri.pop("olay"))
    return Olay(tur, veri)
