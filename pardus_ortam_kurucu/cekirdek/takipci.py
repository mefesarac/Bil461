"""Olay akışını adım durumlarına ve özete çeviren takipçi.

Hem GTK ilerleme ekranı hem de komut satırı aynı takipçiyi kullanır;
böylece "özet raporu" (G-09) iki arayüzde de aynı sayıları verir.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .modeller import Adim, AdimDurumu, Plan
from .olaylar import Olay

_DURUM_ESLEME = {
    "basarili": AdimDurumu.BASARILI,
    "atlandi": AdimDurumu.ATLANDI,
    "basarisiz": AdimDurumu.BASARISIZ,
    "calisiyor": AdimDurumu.CALISIYOR,
}


@dataclass
class Ozet:
    basarili: int = 0
    atlandi: int = 0
    basarisiz: int = 0
    toplam: int = 0
    gunluk: str | None = None
    deneme: bool = False
    sahte: bool = False
    iptal: bool = False
    hata_iletisi: str = ""
    oturum: str | None = None  # G-17: geri alma için oturum kimliği

    @property
    def tamam(self) -> bool:
        return self.basarisiz == 0 and not self.iptal and not self.hata_iletisi


@dataclass
class KurulumTakipcisi:
    """Olayları işleyip adım listesinin ve özetin güncel halini tutar."""

    plan: Plan
    adimlar: list[Adim] = field(default_factory=list)
    ozet: Ozet = field(default_factory=Ozet)
    gunluk_satirlari: list[str] = field(default_factory=list)
    toplam_yuzde: float = 0.0
    etkin_adim: Adim | None = None
    bitti: bool = False

    def __post_init__(self) -> None:
        if not self.adimlar:
            self.adimlar = self.plan.adimlar()
        self.ozet.toplam = len(self.adimlar)
        self.ozet.deneme = self.plan.deneme

    def _adim(self, kimlik: str) -> Adim | None:
        for adim in self.adimlar:
            if adim.kimlik == kimlik:
                return adim
        return None

    def _yuzde_guncelle(self, adim_ici: float = 0.0) -> None:
        toplam = max(len(self.adimlar), 1)
        bitmis = sum(
            1
            for a in self.adimlar
            if a.durum in (AdimDurumu.BASARILI, AdimDurumu.ATLANDI, AdimDurumu.BASARISIZ)
        )
        self.toplam_yuzde = min(100.0, 100.0 * (bitmis + adim_ici / 100.0) / toplam)

    def isle(self, olay: Olay) -> None:
        """Tek olayı işler; arayüz bundan sonra kendini yeniler."""
        if olay.tur == "baslangic":
            self.ozet.gunluk = olay.veri.get("gunluk")
            self.ozet.sahte = bool(olay.veri.get("sahte"))
            beklenen = olay.veri.get("adim_sayisi")
            if isinstance(beklenen, int) and beklenen and not self.adimlar:
                self.ozet.toplam = beklenen

        elif olay.tur == "adim_basladi":
            adim = self._adim(olay.kimlik)
            if adim is None:  # yardımcı bizim beklemediğimiz bir adım bildirdi
                adim = Adim(
                    kimlik=olay.kimlik,
                    tur=self.adimlar[0].tur if self.adimlar else None,  # type: ignore[arg-type]
                    baslik=str(olay.veri.get("baslik", olay.kimlik)),
                    ayrinti=str(olay.veri.get("ayrinti", "")),
                )
                self.adimlar.append(adim)
                self.ozet.toplam = len(self.adimlar)
            adim.durum = AdimDurumu.CALISIYOR
            self.etkin_adim = adim
            self._yuzde_guncelle()

        elif olay.tur == "ilerleme":
            adim = self._adim(olay.kimlik) or self.etkin_adim
            if adim is not None and olay.ileti:
                adim.ileti = olay.ileti
            self._yuzde_guncelle(olay.yuzde or 0.0)

        elif olay.tur == "gunluk":
            satir = str(olay.veri.get("satir", "")).rstrip()
            if satir:
                self.gunluk_satirlari.append(satir)

        elif olay.tur == "adim_bitti":
            adim = self._adim(olay.kimlik) or self.etkin_adim
            durum = _DURUM_ESLEME.get(olay.durum, AdimDurumu.BASARILI)
            if adim is not None:
                adim.durum = durum
                # Adım bitti: ilerleme sırasındaki "… kuruluyor" iletisi
                # kalmasın; yardımcı bir sonuç iletisi verdiyse o yazılır.
                adim.ileti = olay.ileti
            if durum is AdimDurumu.BASARILI:
                self.ozet.basarili += 1
            elif durum is AdimDurumu.ATLANDI:
                self.ozet.atlandi += 1
            elif durum is AdimDurumu.BASARISIZ:
                self.ozet.basarisiz += 1
            self.etkin_adim = None
            self._yuzde_guncelle()

        elif olay.tur == "hata":
            self.ozet.hata_iletisi = olay.ileti
            self.gunluk_satirlari.append(f"HATA: {olay.ileti}")

        elif olay.tur == "bitti":
            if olay.veri.get("gunluk"):
                self.ozet.gunluk = str(olay.veri["gunluk"])
            if olay.veri.get("oturum"):
                self.ozet.oturum = str(olay.veri["oturum"])
            if olay.durum == "iptal":
                self.ozet.iptal = True
            elif olay.durum == "basarisiz" and olay.ileti:
                self.ozet.hata_iletisi = olay.ileti
            # Yardımcı yarıda kesildiyse başlamış adım açıkta kalmasın
            for adim in self.adimlar:
                if adim.durum is AdimDurumu.CALISIYOR:
                    adim.durum = AdimDurumu.BASARISIZ
                    self.ozet.basarisiz += 1
            self.bitti = True
            self._yuzde_guncelle()
            if self.ozet.tamam:
                self.toplam_yuzde = 100.0
