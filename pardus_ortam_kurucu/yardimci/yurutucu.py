"""Yetkili yardımcı sürecin ana yürütücüsü.

Arayüzden veya komut satırından ``pkexec`` ile başlatılır:
1. Standart girdiden yalnızca kullanıcının onayladığı seçimleri (profil
   kimliği, seçili isteğe bağlı gruplar, deneme kipi) okur.
2. Uygulama kilidini (``UygulamaKilidi``) alır.
3. Profili yalnızca root'a ait güvenilir dizinden yeniden okur ve doğrular.
4. Ön koşul kontrollerini (ağ, disk, APT kilidi) yapar.
5. Adımları sırayla yürütür (depo → önce betikleri → paketler → dosyalar →
   sonra betikleri), her olayı hem JSON olarak stdout'a hem de kalıcı
   günlük dosyasına yazar.
6. Herhangi bir adımda hata olursa kurulumu durdurur ve özeti yazar.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from ..cekirdek.modeller import AdimTuru, Plan
from ..cekirdek.olaylar import olay_yaz
from ..cekirdek.paket_sorgu import PaketSorgulayici
from ..cekirdek.plan import plan_olustur
from .apt_yonetici import (
    AptHatasi,
    apt_guncelle,
    depo_bileseni_ac,
    dpkg_kurtar,
    dpkg_kurtarma_gerekli_mi,
    paketleri_kur,
)
from .betik import BetikHatasi, betik_calistir
from .gunluk import KurulumGunlugu
from .guvenlik import GuvenlikHatasi, guvenilir_profil_yukle
from .kilit import KilitHatasi, UygulamaKilidi, apt_kilidini_bekle
from .yedekleme import YedeklemeHatasi, YedekYoneticisi


@dataclass(frozen=True)
class YardimciIstegi:
    """Yetkili yardımcıya iletilen kullanıcı seçimleri."""

    profil_kimlik: str
    secili_gruplar: tuple[str, ...] = ()
    deneme: bool = False
    kilit_bekle: float = 0.0
    profil_dizinleri: list[Path] | None = None
    kok_zorunlu: bool | None = None
    gunluk_dizini: Path | None = None
    yedek_dizini: Path | None = None
    kilit_dosyasi: Path | None = None
    onkosul_kontrol: bool = True
    sorgulayici: PaketSorgulayici | None = None


@dataclass
class _OturumSayaci:
    basarili: int = 0
    atlandi: int = 0
    basarisiz: int = 0
    yedekler: list[str] = field(default_factory=list)

    def ekle(self, durum: str) -> None:
        if durum == "basarili":
            self.basarili += 1
        elif durum == "atlandi":
            self.atlandi += 1
        elif durum == "basarisiz":
            self.basarisiz += 1


class KurulumYurutucu:
    """Profil kurulumunu adım adım yürüten ve olay akışı üreten sınıf."""

    def __init__(
        self,
        istek: YardimciIstegi,
        cikis: TextIO | None = None,
    ) -> None:
        self.istek = istek
        self.cikis = cikis or sys.stdout
        self._gunluk: KurulumGunlugu | None = None
        self._sayac = _OturumSayaci()

    def _yayinla(self, olay_turu: str, /, **veri) -> None:
        satir = json.dumps({"olay": olay_turu, **veri}, ensure_ascii=False)
        self.cikis.write(satir + "\n")
        self.cikis.flush()

    def _satir_bildir(self, kimlik: str, akis: str, satir: str) -> None:
        if self._gunluk is not None:
            self._gunluk.satir_ekle(kimlik, akis, satir)
        self._yayinla("gunluk", kimlik=kimlik, akis=akis, satir=satir)

    def _hata_bitir(self, ileti: str, gunluk_yolu: Path | None = None) -> int:
        if self._gunluk is not None:
            self._gunluk.ozet_yaz(
                self._sayac.basarili,
                self._sayac.atlandi,
                self._sayac.basarisiz,
                durum="basarisiz",
                hata_iletisi=ileti,
            )
        self._yayinla("hata", ileti=ileti)
        veri: dict[str, object] = {
            "durum": "basarisiz",
            "ileti": ileti,
            "ozet": {
                "basarili": self._sayac.basarili,
                "atlandi": self._sayac.atlandi,
                "basarisiz": self._sayac.basarisiz,
                "deneme": self.istek.deneme,
            },
        }
        if gunluk_yolu is not None:
            veri["gunluk"] = str(gunluk_yolu)
        self._yayinla("bitti", **veri)
        return 1

    def calistir(self) -> int:
        """Kurulumu baştan sona yürütür; başarıda 0, hatada 1 döndürür."""
        kilit = UygulamaKilidi(self.istek.kilit_dosyasi)
        try:
            kilit.al()
        except KilitHatasi as hata:
            return self._hata_bitir(str(hata))

        try:
            return self._kilit_altinda_calistir()
        finally:
            kilit.birak()

    def _kilit_altinda_calistir(self) -> int:
        # 1. Güvenilir dizinden profili yeniden oku ve doğrula
        try:
            profil = guvenilir_profil_yukle(
                self.istek.profil_kimlik,
                dizinler=self.istek.profil_dizinleri,
                kok_zorunlu=self.istek.kok_zorunlu,
            )
        except GuvenlikHatasi as hata:
            return self._hata_bitir(str(hata))

        # İsteğe bağlı grup kimliklerini doğrula
        bilinmeyen = [g for g in self.istek.secili_gruplar if profil.grup(g) is None]
        if bilinmeyen:
            return self._hata_bitir(
                f"Profilde tanımlı olmayan grup seçimi: {', '.join(bilinmeyen)}"
            )

        # 2. Planı ve ön koşulları hesapla
        plan = plan_olustur(
            profil,
            secili_gruplar=list(self.istek.secili_gruplar),
            deneme=self.istek.deneme,
            sorgulayici=self.istek.sorgulayici,
            onkosul_kontrol=self.istek.onkosul_kontrol,
        )

        # 3. Günlüğü aç
        gunluk = KurulumGunlugu(profil.kimlik, kok_dizin=self.istek.gunluk_dizini)
        with gunluk:
            self._gunluk = gunluk
            gunluk.baslik_yaz(
                profil.kimlik,
                plan.secili_gruplar,
                plan.deneme,
            )

            adimlar = plan.adimlar()
            self._yayinla(
                "baslangic",
                gunluk=str(gunluk.yol),
                adim_sayisi=len(adimlar),
                deneme=plan.deneme,
            )

            # 4. Engelleyici ön koşulları ve APT kilidini denetle
            if not plan.deneme:
                try:
                    apt_kilidini_bekle(
                        zaman_asimi=self.istek.kilit_bekle,
                        bildir=lambda m: self._satir_bildir("onkosul", "yardimci", m),
                    )
                except KilitHatasi as hata:
                    return self._hata_bitir(str(hata), gunluk.yol)

                engelleyiciler = [
                    o for o in plan.engelleyici_onkosullar if o.kimlik != "apt_kilidi"
                ]
                if engelleyiciler:
                    metin = "; ".join(f"{o.baslik}: {o.ileti}" for o in engelleyiciler)
                    return self._hata_bitir(
                        f"Ön koşullar sağlanamadı: {metin}", gunluk.yol
                    )

            # 5. Yarıda kalmış dpkg işlemi varsa kurtar
            if not plan.deneme and dpkg_kurtarma_gerekli_mi():
                self._satir_bildir(
                    "kurtarma",
                    "yardimci",
                    "Yarım kalmış dpkg işlemi algılandı; dpkg --configure -a çalıştırılıyor…",
                )
                try:
                    dpkg_kurtar(
                        satir_cb=lambda akis, s: self._satir_bildir("kurtarma", akis, s),
                        deneme=False,
                    )
                except AptHatasi as hata:
                    return self._hata_bitir(str(hata), gunluk.yol)

            # 6. Adımları sırayla yürüt
            yedekleyici = YedekYoneticisi(
                profil.kimlik, kok_dizin=self.istek.yedek_dizini
            )
            hata_iletisi = self._adimlari_yurut(plan, yedekleyici)
            if hata_iletisi is not None:
                return self._hata_bitir(hata_iletisi, gunluk.yol)

            gunluk.ozet_yaz(
                self._sayac.basarili,
                self._sayac.atlandi,
                self._sayac.basarisiz,
                durum="basarili",
            )
            self._yayinla(
                "bitti",
                durum="basarili",
                gunluk=str(gunluk.yol),
                ozet={
                    "toplam": len(adimlar),
                    "basarili": self._sayac.basarili,
                    "atlandi": self._sayac.atlandi,
                    "basarisiz": self._sayac.basarisiz,
                    "deneme": plan.deneme,
                    "yedek_sayisi": len(yedekleyici.kayitlar),
                },
            )
            self._gunluk = None
            return 0

    def _adimlari_yurut(self, plan: Plan, yedekleyici: YedekYoneticisi) -> str | None:
        """Tüm adımları yürütür; hata olursa hata iletisini döndürür."""
        apt_guncellendi = False

        # --- 1. Depo bileşenleri ---
        depo_degisti = False
        for bilesen in plan.acilacak_bilesenler:
            kimlik = f"depo:{bilesen}"
            self._adim_baslat(kimlik, AdimTuru.DEPO, "Depo bileşeni açılıyor", bilesen)
            try:
                durum, ileti = depo_bileseni_ac(
                    bilesen, yedekleyici=yedekleyici, deneme=plan.deneme
                )
            except (AptHatasi, YedeklemeHatasi) as hata:
                return self._adim_hata(kimlik, str(hata))
            if durum == "basarili":
                depo_degisti = True
            self._adim_bitir(kimlik, durum, ileti)

        if depo_degisti and not plan.deneme:
            try:
                apt_guncelle(
                    satir_cb=lambda akis, s: self._satir_bildir("depo", akis, s),
                    deneme=False,
                )
                apt_guncellendi = True
            except AptHatasi as hata:
                return str(hata)

        # --- 2. Kurulum öncesi betikler ---
        for betik in plan.betikler:
            if betik.tur is not AdimTuru.BETIK_ONCE:
                continue
            kimlik = f"betik:{betik.yol}"
            self._adim_baslat(kimlik, AdimTuru.BETIK_ONCE, "Betik", betik.yol.name)
            try:
                durum, ileti = betik_calistir(
                    betik.yol,
                    profil_kimlik=plan.profil.kimlik,
                    deneme=plan.deneme,
                    satir_geri_cagrisi=lambda akis, s, k=kimlik: self._satir_bildir(k, akis, s),
                )
            except BetikHatasi as hata:
                return self._adim_hata(kimlik, str(hata))
            self._adim_bitir(kimlik, durum, ileti)

        # --- 3. Paket kurulumu ---
        kurulacak = [p.ad for p in plan.kurulacak_paketler]
        if kurulacak:
            kimlik = "paketler"
            self._adim_baslat(
                kimlik, AdimTuru.PAKET, "Paketler kuruluyor", ", ".join(kurulacak)
            )
            try:
                if not apt_guncellendi and not plan.deneme:
                    self._yayinla(
                        "ilerleme",
                        kimlik=kimlik,
                        yuzde=5.0,
                        ileti="Paket listeleri güncelleniyor…",
                    )
                    apt_guncelle(
                        satir_cb=lambda akis, s: self._satir_bildir(kimlik, akis, s),
                        deneme=False,
                    )
                    apt_guncellendi = True

                durum, ileti = paketleri_kur(
                    kurulacak,
                    ilerleme_cb=lambda yuzde, ileti_m: self._yayinla(
                        "ilerleme", kimlik=kimlik, yuzde=yuzde, ileti=ileti_m
                    ),
                    satir_cb=lambda akis, s: self._satir_bildir(kimlik, akis, s),
                    deneme=plan.deneme,
                )
            except AptHatasi as hata:
                return self._adim_hata(kimlik, str(hata))
            self._adim_bitir(kimlik, durum, ileti)

        # --- 4. Yapılandırma dosyaları (yedekli ve idempotent) ---
        for dosya in plan.degisecek_dosyalar:
            kimlik = f"dosya:{dosya.hedef}"
            self._adim_baslat(kimlik, AdimTuru.DOSYA, "Dosya", str(dosya.hedef))
            try:
                sonuc = yedekleyici.dosya_kopyala(
                    dosya.kaynak, dosya.hedef, deneme=plan.deneme
                )
            except (YedeklemeHatasi, GuvenlikHatasi) as hata:
                return self._adim_hata(kimlik, str(hata))
            if sonuc.yedek_yolu:
                self._satir_bildir(
                    kimlik, "yardimci", f"Yedek alındı: {sonuc.yedek_yolu}"
                )
            self._adim_bitir(kimlik, sonuc.durum, sonuc.ileti)

        # --- 5. Kurulum sonrası betikler ---
        for betik in plan.betikler:
            if betik.tur is not AdimTuru.BETIK_SONRA:
                continue
            kimlik = f"betik:{betik.yol}"
            self._adim_baslat(kimlik, AdimTuru.BETIK_SONRA, "Betik", betik.yol.name)
            try:
                durum, ileti = betik_calistir(
                    betik.yol,
                    profil_kimlik=plan.profil.kimlik,
                    deneme=plan.deneme,
                    satir_geri_cagrisi=lambda akis, s, k=kimlik: self._satir_bildir(k, akis, s),
                )
            except BetikHatasi as hata:
                return self._adim_hata(kimlik, str(hata))
            self._adim_bitir(kimlik, durum, ileti)

        return None

    def _adim_baslat(self, kimlik: str, tur: AdimTuru, baslik: str, ayrinti: str) -> None:
        if self._gunluk is not None:
            self._gunluk.yaz(f"Adım başladı: {kimlik} ({baslik}: {ayrinti})")
        self._yayinla(
            "adim_basladi",
            kimlik=kimlik,
            tur=tur.value,
            baslik=baslik,
            ayrinti=ayrinti,
        )

    def _adim_bitir(self, kimlik: str, durum: str, ileti: str = "") -> None:
        self._sayac.ekle(durum)
        if self._gunluk is not None:
            ek = f" — {ileti}" if ileti else ""
            self._gunluk.yaz(f"Adım bitti: {kimlik} [{durum}]{ek}")
        self._yayinla("adim_bitti", kimlik=kimlik, durum=durum, ileti=ileti)

    def _adim_hata(self, kimlik: str, ileti: str) -> str:
        self._sayac.ekle("basarisiz")
        if self._gunluk is not None:
            self._gunluk.yaz(f"Adım başarısız: {kimlik} — {ileti}", seviye="HATA")
        self._yayinla("adim_bitti", kimlik=kimlik, durum="basarisiz", ileti=ileti)
        return ileti


def _stdin_istegi_oku(girdi: TextIO) -> dict:
    ham = girdi.read().strip()
    if not ham:
        raise ValueError("Standart girdiden plan JSON verisi alınamadı")
    veri = json.loads(ham)
    if not isinstance(veri, dict):
        raise ValueError("Plan JSON verisi bir nesne (dict) olmalı")
    return veri


def ayristirici_olustur() -> argparse.ArgumentParser:
    ayristirici = argparse.ArgumentParser(
        prog="pardus-ortam-kurucu-yardimci",
        description="Pardus Ortam Kurucu yetkili yardımcı süreci (pkexec).",
    )
    ayristirici.add_argument(
        "--plan-stdin",
        action="store_true",
        help="Kullanıcı seçimlerini standart girdiden JSON olarak okur",
    )
    ayristirici.add_argument(
        "--profil",
        "-p",
        help="Doğrudan kurulacak profil kimliği (komut satırı testi için)",
    )
    ayristirici.add_argument(
        "--grup",
        "-g",
        action="append",
        default=[],
        help="Seçili isteğe bağlı grup kimliği",
    )
    ayristirici.add_argument(
        "--deneme",
        "-n",
        action="store_true",
        help="Deneme kipi; sistemde değişiklik yapılmaz",
    )
    ayristirici.add_argument(
        "--kilit-bekle",
        type=float,
        default=0.0,
        help="APT kilidi meşgulse beklenecek en fazla süre (saniye)",
    )
    return ayristirici


def main(
    argumanlar: list[str] | None = None,
    girdi: TextIO | None = None,
    cikis: TextIO | None = None,
) -> int:
    cikis = cikis or sys.stdout
    girdi = girdi or sys.stdin
    ayristirici = ayristirici_olustur()
    secenekler = ayristirici.parse_args(argumanlar)

    if secenekler.plan_stdin:
        try:
            veri = _stdin_istegi_oku(girdi)
        except (ValueError, json.JSONDecodeError) as hata:
            cikis.write(olay_yaz("hata", ileti=str(hata)) + "\n")
            cikis.write(olay_yaz("bitti", durum="basarisiz", ileti=str(hata)) + "\n")
            cikis.flush()
            return 2

        profil_kimlik = str(veri.get("profil", "")).strip()
        ham_gruplar = veri.get("secili_gruplar") or []
        secili_gruplar = tuple(str(g) for g in ham_gruplar) if isinstance(ham_gruplar, list) else ()
        deneme = bool(veri.get("deneme", False)) or secenekler.deneme
    elif secenekler.profil:
        profil_kimlik = secenekler.profil.strip()
        secili_gruplar = tuple(secenekler.grup)
        deneme = secenekler.deneme
    else:
        ayristirici.print_help(file=sys.stderr)
        return 2

    istek = YardimciIstegi(
        profil_kimlik=profil_kimlik,
        secili_gruplar=secili_gruplar,
        deneme=deneme,
        kilit_bekle=max(0.0, secenekler.kilit_bekle),
    )
    return KurulumYurutucu(istek, cikis=cikis).calistir()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
