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
from datetime import datetime
from pathlib import Path
from typing import TextIO

from ..cekirdek.dosya_araclari import sha256
from ..cekirdek.modeller import AdimTuru, Plan
from ..cekirdek.olaylar import olay_yaz
from ..cekirdek.oturumlar import DosyaKaydi, OturumKaydi, kayit_oku, kayit_yaz
from ..cekirdek.paket_sorgu import PaketSorgulayici
from ..cekirdek.plan import plan_olustur
from .apt_yonetici import (
    AptHatasi,
    apt_guncelle,
    depo_bileseni_ac,
    dpkg_kurtar,
    dpkg_kurtarma_gerekli_mi,
    kurulu_paket_kumesi,
    paketleri_kaldir,
    paketleri_kur,
)
from .betik import BetikHatasi, betik_calistir
from .gunluk import KurulumGunlugu
from .guvenlik import GuvenlikHatasi, guvenilir_profil_yukle, kullanici_profili_yukle
from .kilit import KilitHatasi, UygulamaKilidi, apt_kilidini_bekle
from .yedekleme import YedeklemeHatasi, YedekYoneticisi, dosya_geri_yukle, yedek_kok_dizini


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
    #: Sistem dışı profilin içeriği (G-16); verilirse profil dizinden okunmaz.
    kullanici_profili: dict | None = None
    #: Oturum kayıtlarının dizini (G-17); testlerde geçici dizin verilir.
    oturum_dizini: Path | None = None
    #: Verilirse kurulum yerine bu oturumun değişiklikleri geri alınır (G-17).
    geri_alinacak_oturum: str | None = None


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
        self._kayit: OturumKaydi | None = None
        self._kayit_uyarisi_verildi = False

    def _yayinla(self, olay_turu: str, /, **veri) -> None:
        satir = json.dumps({"olay": olay_turu, **veri}, ensure_ascii=False)
        self.cikis.write(satir + "\n")
        self.cikis.flush()

    def _satir_bildir(self, kimlik: str, akis: str, satir: str) -> None:
        if self._gunluk is not None:
            self._gunluk.satir_ekle(kimlik, akis, satir)
        self._yayinla("gunluk", kimlik=kimlik, akis=akis, satir=satir)

    def _kaydet(self) -> None:
        """Oturum kaydını diske yazar; yazılamazsa kurulumu durdurmaz."""
        if self._kayit is None:
            return
        try:
            kayit_yaz(self._kayit, self.istek.oturum_dizini)
        except OSError as hata:
            if not self._kayit_uyarisi_verildi:
                self._kayit_uyarisi_verildi = True
                self._satir_bildir(
                    "oturum", "yardimci", f"UYARI: oturum kaydı yazılamadı ({hata}); "
                    "bu kurulum geri alınamayacak"
                )

    def _hata_bitir(self, ileti: str, gunluk_yolu: Path | None = None) -> int:
        if self._kayit is not None:
            self._kayit.durum = "basarisiz"
            self._kaydet()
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
        if self._kayit is not None:
            veri["oturum"] = self._kayit.oturum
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
            if self.istek.geri_alinacak_oturum:
                return self._geri_al()
            return self._kilit_altinda_calistir()
        finally:
            kilit.birak()

    def _kilit_altinda_calistir(self) -> int:
        # 1. Güvenilir dizinden profili yeniden oku ve doğrula
        try:
            if self.istek.kullanici_profili is not None:
                profil = kullanici_profili_yukle(
                    self.istek.kullanici_profili,
                    self.istek.profil_kimlik,
                    dizinler=self.istek.profil_dizinleri,
                    kok_zorunlu=self.istek.kok_zorunlu,
                )
            else:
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
            if not plan.deneme:
                # Oturum kaydı (G-17): yapılan her değişiklik anında yazılır,
                # kurulum yarıda kalsa bile o ana kadarkiler geri alınabilir.
                self._kayit = OturumKaydi(
                    oturum=yedekleyici.oturum_dizini.name,
                    profil=profil.kimlik,
                    profil_adi=profil.ad,
                    zaman=yedekleyici.zaman.isoformat(timespec="seconds"),
                    secili_gruplar=list(plan.secili_gruplar),
                )
                self._kaydet()
            hata_iletisi = self._adimlari_yurut(plan, yedekleyici)
            if hata_iletisi is not None:
                return self._hata_bitir(hata_iletisi, gunluk.yol)

            gunluk.ozet_yaz(
                self._sayac.basarili,
                self._sayac.atlandi,
                self._sayac.basarisiz,
                durum="basarili",
            )
            ek: dict[str, object] = {}
            if self._kayit is not None:
                self._kayit.durum = "basarili"
                self._kaydet()
                ek["oturum"] = self._kayit.oturum
            self._yayinla(
                "bitti",
                durum="basarili",
                gunluk=str(gunluk.yol),
                **ek,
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
                self._depo_dosyasini_kaydet(yedekleyici)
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
                self._betigi_kaydet(betik.yol, plan.deneme)
                return self._adim_hata(kimlik, str(hata))
            self._betigi_kaydet(betik.yol, plan.deneme)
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

                onceki = None if plan.deneme else self._kurulu_paketler()
                try:
                    durum, ileti = paketleri_kur(
                        kurulacak,
                        ilerleme_cb=lambda yuzde, ileti_m: self._yayinla(
                            "ilerleme", kimlik=kimlik, yuzde=yuzde, ileti=ileti_m
                        ),
                        satir_cb=lambda akis, s: self._satir_bildir(kimlik, akis, s),
                        deneme=plan.deneme,
                    )
                finally:
                    # apt yarıda kalsa da gelen paketler kayda geçsin
                    self._paket_farkini_kaydet(onceki)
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
            if sonuc.durum == "basarili" and self._kayit is not None:
                self._kayit.dosyalar.append(
                    DosyaKaydi(
                        hedef=str(dosya.hedef),
                        yedek=str(sonuc.yedek_yolu) if sonuc.yedek_yolu else None,
                        sha256=sha256(dosya.hedef),
                    )
                )
                self._kaydet()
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
                self._betigi_kaydet(betik.yol, plan.deneme)
                return self._adim_hata(kimlik, str(hata))
            self._betigi_kaydet(betik.yol, plan.deneme)
            self._adim_bitir(kimlik, durum, ileti)

        return None

    # -- oturum kaydı yardımcıları (G-17) ---------------------------------
    def _kurulu_paketler(self) -> set[str] | None:
        try:
            return kurulu_paket_kumesi()
        except AptHatasi as hata:
            self._satir_bildir("oturum", "yardimci", f"UYARI: {hata}")
            return None

    def _paket_farkini_kaydet(self, onceki: set[str] | None) -> None:
        if self._kayit is None or onceki is None:
            return
        sonraki = self._kurulu_paketler()
        if sonraki is None:
            return
        yeni = sorted(sonraki - onceki)
        if yeni:
            self._kayit.kurulan_paketler = sorted(set(self._kayit.kurulan_paketler) | set(yeni))
            self._kaydet()

    def _depo_dosyasini_kaydet(self, yedekleyici: YedekYoneticisi) -> None:
        if self._kayit is None or not yedekleyici.kayitlar:
            return
        son = yedekleyici.kayitlar[-1]
        hedef = Path(son["hedef"])
        try:
            ozet = sha256(hedef)
        except OSError:
            return
        self._kayit.depo_dosyalari.append(
            DosyaKaydi(hedef=str(hedef), yedek=son["yedek"], sha256=ozet)
        )
        self._kaydet()

    def _betigi_kaydet(self, yol: Path, deneme: bool) -> None:
        if self._kayit is not None and not deneme:
            self._kayit.betikler.append(yol.name)
            self._kaydet()

    # -- geri alma (G-17) -------------------------------------------------
    def _geri_al(self) -> int:
        oturum = self.istek.geri_alinacak_oturum or ""
        try:
            kayit = kayit_oku(oturum, self.istek.oturum_dizini)
        except ValueError as hata:
            return self._hata_bitir(str(hata))
        except FileNotFoundError:
            return self._hata_bitir(f"Oturum kaydı bulunamadı: {oturum}")
        except (OSError, KeyError, TypeError) as hata:
            return self._hata_bitir(f"Oturum kaydı okunamadı ({oturum}): {hata}")
        if kayit.geri_alindi:
            return self._hata_bitir(f"Bu oturum zaten geri alınmış ({kayit.geri_alindi})")

        deneme = self.istek.deneme
        gunluk = KurulumGunlugu(f"geri-al-{kayit.profil}", kok_dizin=self.istek.gunluk_dizini)
        with gunluk:
            self._gunluk = gunluk
            gunluk.yaz(f"Geri alma: oturum {kayit.oturum} (profil: {kayit.profil})")
            if deneme:
                gunluk.yaz("Deneme kipi: sistemde değişiklik yapılmayacak")
            adimlar = kayit.geri_alma_adimlari()
            self._yayinla(
                "baslangic", gunluk=str(gunluk.yol), adim_sayisi=len(adimlar), deneme=deneme
            )
            if kayit.betikler:
                self._satir_bildir(
                    "geri",
                    "yardimci",
                    "Not: betiklerin yaptığı değişiklikler otomatik geri alınmaz: "
                    + ", ".join(kayit.betikler),
                )

            if not deneme:
                try:
                    apt_kilidini_bekle(
                        zaman_asimi=self.istek.kilit_bekle,
                        bildir=lambda m: self._satir_bildir("onkosul", "yardimci", m),
                    )
                    if kayit.kurulan_paketler and dpkg_kurtarma_gerekli_mi():
                        dpkg_kurtar(
                            satir_cb=lambda akis, s: self._satir_bildir("kurtarma", akis, s)
                        )
                except (KilitHatasi, AptHatasi) as hata:
                    return self._hata_bitir(str(hata), gunluk.yol)

            # 1. Paketler
            if kayit.kurulan_paketler:
                kimlik = "geri:paketler"
                self._adim_baslat(
                    kimlik, AdimTuru.PAKET, "Paketler kaldırılıyor",
                    ", ".join(kayit.kurulan_paketler),
                )
                try:
                    durum, ileti = paketleri_kaldir(
                        kayit.kurulan_paketler,
                        ilerleme_cb=lambda yuzde, m: self._yayinla(
                            "ilerleme", kimlik=kimlik, yuzde=yuzde, ileti=m
                        ),
                        satir_cb=lambda akis, s: self._satir_bildir(kimlik, akis, s),
                        deneme=deneme,
                    )
                except AptHatasi as hata:
                    self._adim_hata(kimlik, str(hata))
                    return self._hata_bitir(str(hata), gunluk.yol)
                self._adim_bitir(kimlik, durum, ileti)

            # 2. Dosyalar ve 3. depo kaynakları (kurulumun tersi sırayla)
            depo_geri_geldi = False
            gruplar = (
                ("dosya", AdimTuru.DOSYA, kayit.dosyalar),
                ("depo", AdimTuru.DEPO, kayit.depo_dosyalari),
            )
            for onek, tur, liste in gruplar:
                for dosya in reversed(liste):
                    kimlik = f"geri:{onek}:{dosya.hedef}"
                    baslik = "Dosya geri yükleniyor" if dosya.yedek else "Dosya siliniyor"
                    self._adim_baslat(kimlik, tur, baslik, dosya.hedef)
                    try:
                        sonuc = dosya_geri_yukle(
                            Path(dosya.hedef),
                            Path(dosya.yedek) if dosya.yedek else None,
                            dosya.sha256,
                            yedek_koku=self.istek.yedek_dizini or yedek_kok_dizini(),
                            deneme=deneme,
                        )
                    except (YedeklemeHatasi, GuvenlikHatasi) as hata:
                        self._adim_hata(kimlik, str(hata))
                        return self._hata_bitir(str(hata), gunluk.yol)
                    if onek == "depo" and sonuc.durum == "basarili":
                        depo_geri_geldi = True
                    self._adim_bitir(kimlik, sonuc.durum, sonuc.ileti)

            if depo_geri_geldi:
                try:
                    apt_guncelle(
                        satir_cb=lambda akis, s: self._satir_bildir("geri", akis, s)
                    )
                except AptHatasi as hata:
                    self._satir_bildir("geri", "yardimci", f"UYARI: {hata}")

            if not deneme:
                kayit.geri_alindi = datetime.now().isoformat(timespec="seconds")
                try:
                    kayit_yaz(kayit, self.istek.oturum_dizini)
                except OSError as hata:
                    self._satir_bildir("geri", "yardimci", f"UYARI: kayıt güncellenemedi: {hata}")

            gunluk.ozet_yaz(
                self._sayac.basarili, self._sayac.atlandi, self._sayac.basarisiz,
                durum="basarili",
            )
            self._yayinla(
                "bitti",
                durum="basarili",
                gunluk=str(gunluk.yol),
                oturum=kayit.oturum,
                ozet={
                    "toplam": len(adimlar),
                    "basarili": self._sayac.basarili,
                    "atlandi": self._sayac.atlandi,
                    "basarisiz": self._sayac.basarisiz,
                    "deneme": deneme,
                },
            )
            self._gunluk = None
            return 0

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
        "--geri-al",
        metavar="OTURUM",
        help="Verilen kurulum oturumunun değişikliklerini geri alır",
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

        deneme = bool(veri.get("deneme", False)) or secenekler.deneme
        if veri.get("islem") == "geri_al":
            istek = YardimciIstegi(
                profil_kimlik="",
                deneme=deneme,
                kilit_bekle=max(0.0, secenekler.kilit_bekle),
                geri_alinacak_oturum=str(veri.get("oturum", "")),
            )
            return KurulumYurutucu(istek, cikis=cikis).calistir()
        profil_kimlik = str(veri.get("profil", "")).strip()
        ham_gruplar = veri.get("secili_gruplar") or []
        secili_gruplar = tuple(str(g) for g in ham_gruplar) if isinstance(ham_gruplar, list) else ()
        kullanici_profili = veri.get("kullanici_profili")
        if kullanici_profili is not None and not isinstance(kullanici_profili, dict):
            kullanici_profili = {}
    elif secenekler.geri_al:
        istek = YardimciIstegi(
            profil_kimlik="",
            deneme=secenekler.deneme,
            kilit_bekle=max(0.0, secenekler.kilit_bekle),
            geri_alinacak_oturum=secenekler.geri_al,
        )
        return KurulumYurutucu(istek, cikis=cikis).calistir()
    elif secenekler.profil:
        profil_kimlik = secenekler.profil.strip()
        secili_gruplar = tuple(secenekler.grup)
        deneme = secenekler.deneme
        kullanici_profili = None
    else:
        ayristirici.print_help(file=sys.stderr)
        return 2

    istek = YardimciIstegi(
        profil_kimlik=profil_kimlik,
        secili_gruplar=secili_gruplar,
        deneme=deneme,
        kilit_bekle=max(0.0, secenekler.kilit_bekle),
        kullanici_profili=kullanici_profili,
    )
    return KurulumYurutucu(istek, cikis=cikis).calistir()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
