"""Profil dosyası doğrulayıcısı.

Bir ``profil.yaml`` dosyasının içeriğini kurallara göre denetler ve
bulduğu sorunların **hepsini birden** listeler. İlk hatada durmaz; böylece
profil yazan kişi tek seferde neyi düzeltmesi gerektiğini görür.

İki tür bulgu var:

* **hata**: Profil kullanılamaz. Biçim yanlış, zorunlu alan eksik ya da
  güvenlik kuralı çiğnenmiş. ``profil.py`` bu durumda profili reddeder.
* **uyarı**: Profil kullanılabilir ama bir şey şüpheli. Örneğin betik
  dosyası bulunamadı ya da kapalı lisanslı paket var ama gerekli depo
  bileşeni yazılmamış. Kurulum planı bunları ayrıca gösterir.

Bu modül sistemde hiçbir şeyi değiştirmez ve dışarıya bağımlı değildir
(yalnızca standart kitaplık). Komut satırından da çalıştırılabilir::

    python3 -m pardus_ortam_kurucu.dogrula profiller/*/profil.yaml

Profil biçiminin tamamı ``belgeler/profil-bicimi.md`` dosyasında anlatılıyor.
"""

from __future__ import annotations

import difflib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

# ---------------------------------------------------------------------------
# Kurallar
# ---------------------------------------------------------------------------

#: Profil dosyasının en üst düzeyinde bulunabilecek alanlar.
UST_ALANLAR = (
    "kimlik",
    "ad",
    "aciklama",
    "simge",
    "surum",
    "pardus",
    "depo_bilesenleri",
    "paketler",
    "dosyalar",
    "betikler",
    "kapali_lisansli",
    "temel",
)
ZORUNLU_ALANLAR = ("kimlik", "ad")

PAKETLER_ALANLARI = ("zorunlu", "istege_bagli")
GRUP_ALANLARI = ("aciklama", "paketler", "varsayilan")
DOSYA_ALANLARI = ("kaynak", "hedef")
BETIK_ALANLARI = ("once", "sonra")

#: Debian/Pardus depolarındaki geçerli bileşen adları.
GECERLI_BILESENLER = ("main", "contrib", "non-free", "non-free-firmware")

#: Profil ve grup kimlikleri: küçük harf, rakam, "-" ve "_".
#: (Kimlik komut satırında yazıldığı ve dosya adında kullanıldığı için
#: boşluk, büyük harf ve Türkçe karakter kabul edilmez.)
KIMLIK_DESENI = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

#: Debian paket adı kuralı (Debian Policy 5.6.1): en az iki karakter,
#: küçük harf / rakam ile başlar, sonra küçük harf, rakam, "+", "-", ".".
PAKET_DESENI = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")

#: "pardus" alanı: isteğe bağlı karşılaştırma işareti + sürüm numarası.
#: Örnekler: "25", ">=23.0", "==25.2"
PARDUS_DESENI = re.compile(r"^(>=|<=|==|>|<)?\s*\d+(\.\d+)*$")


def pardus_kosulu_saglaniyor_mu(kosul: str, surum: str) -> bool | None:
    """Profildeki ``pardus`` koşulunun bu bilgisayarın sürümüne uyup uymadığı.

    ``kosul`` profildeki yazı (ör. ``">=23.0"``), ``surum`` bilgisayarın
    sürümü (ör. ``"25.1"``). Operatör yazılmazsa (ör. ``"25"``) yalnızca
    yazılan kısım karşılaştırılır: ``"25"`` koşuluna 25.0 da 25.2 de uyar.
    İkisinden biri okunamazsa ``None`` döner (karar verilemedi).
    """
    eslesme = re.match(r"^(>=|<=|==|>|<)?\s*(\d+(?:\.\d+)*)$", kosul.strip())
    if not eslesme or not re.match(r"^\d+(\.\d+)*$", surum.strip()):
        return None
    isaret, istenen = eslesme.group(1), [int(x) for x in eslesme.group(2).split(".")]
    mevcut = [int(x) for x in surum.strip().split(".")]
    if isaret is None:
        return mevcut[: len(istenen)] + [0] * (len(istenen) - len(mevcut)) == istenen
    uzunluk = max(len(istenen), len(mevcut))
    istenen += [0] * (uzunluk - len(istenen))
    mevcut += [0] * (uzunluk - len(mevcut))
    return {
        ">=": mevcut >= istenen,
        "<=": mevcut <= istenen,
        "==": mevcut == istenen,
        ">": mevcut > istenen,
        "<": mevcut < istenen,
    }[isaret]

#: Pardus 25 depolarında kapalı lisanslı olduğu bilinen paketler (G-21).
#: Profil kendi listesini ``kapali_lisansli:`` alanıyla da verebilir.
KAPALI_LISANSLI_PAKETLER = frozenset(
    {
        "akia",
        "arksigner-pub",
        "oracle-java8-jre",
        "jdk-11",
        "uyapeditor",
        "ebyn",
        "anydesk",
        "pictoblox",
        "eba-certs",
    }
)


# ---------------------------------------------------------------------------
# Sonuç tipleri
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Bulgu:
    """Doğrulayıcının bulduğu tek bir sorun."""

    seviye: str  # "hata" ya da "uyari"
    alan: str  # sorunun yeri, ör. "paketler.zorunlu[2]"
    ileti: str

    def __str__(self) -> str:
        etiket = "HATA" if self.seviye == "hata" else "UYARI"
        yer = f"{self.alan}: " if self.alan else ""
        return f"{etiket}  {yer}{self.ileti}"


@dataclass
class DogrulamaSonucu:
    """Bir profil dosyası için bulunan tüm sorunlar."""

    bulgular: list[Bulgu] = field(default_factory=list)

    @property
    def hatalar(self) -> list[Bulgu]:
        return [b for b in self.bulgular if b.seviye == "hata"]

    @property
    def uyarilar(self) -> list[Bulgu]:
        return [b for b in self.bulgular if b.seviye == "uyari"]

    @property
    def gecerli(self) -> bool:
        """Hata yoksa profil kullanılabilir (uyarılar engel değil)."""
        return not self.hatalar


# ---------------------------------------------------------------------------
# Doğrulayıcı
# ---------------------------------------------------------------------------


class _Denetci:
    """Tek bir profil için bulguları biriktirir.

    Her ``_...`` yöntemi bir bölümü denetler; hata bulsa bile durmaz,
    bulguyu listeye ekleyip devam eder.
    """

    def __init__(self, profil_dizini: Path | None, klasor_adi: str | None = None) -> None:
        self.profil_dizini = profil_dizini
        self.klasor_adi = klasor_adi
        self.sonuc = DogrulamaSonucu()

    # -- bulgu ekleme ------------------------------------------------------
    def hata(self, alan: str, ileti: str) -> None:
        self.sonuc.bulgular.append(Bulgu("hata", alan, ileti))

    def uyari(self, alan: str, ileti: str) -> None:
        self.sonuc.bulgular.append(Bulgu("uyari", alan, ileti))

    # -- ortak yardımcılar -------------------------------------------------
    def _bilinmeyen_alanlar(self, sozluk: dict, izinli: tuple[str, ...], yer: str) -> None:
        """Yazım hatasıyla yazılmış alanları yakalar (ör. 'paketlr').

        Bilinmeyen bir alan sessizce yok sayılsaydı, içindeki paketler hiç
        kurulmazdı ve kimse fark etmezdi; bu yüzden hata sayılıyor.
        """
        for anahtar in sozluk:
            if anahtar in izinli:
                continue
            oneri = difflib.get_close_matches(str(anahtar), izinli, n=1)
            ek = f" '{oneri[0]}' mi demek istediniz?" if oneri else ""
            izinliler = ", ".join(izinli)
            self.hata(
                _yer(yer, str(anahtar)),
                f"bilinmeyen alan.{ek} (İzin verilenler: {izinliler})",
            )

    def _dize_listesi(self, deger: Any, yer: str) -> list[str]:
        """Değer bir dize listesi mi? Değilse hata ekler, geçerli öğeleri döndürür."""
        if deger is None:
            return []
        if not isinstance(deger, list):
            self.hata(yer, f"liste bekleniyordu, {_tur_adi(deger)} bulundu")
            return []
        sonuc = []
        for sira, oge in enumerate(deger):
            if isinstance(oge, str) and oge.strip():
                sonuc.append(oge)
            else:
                self.hata(f"{yer}[{sira}]", f"boş olmayan bir dize bekleniyordu, {_tur_adi(oge)} bulundu")
        return sonuc

    def _paket_adlari(self, deger: Any, yer: str) -> list[str]:
        """Paket listesini denetler: liste mi, adlar geçerli mi, tekrar var mı?"""
        adlar = self._dize_listesi(deger, yer)
        gorulen: set[str] = set()
        gecerli = []
        for sira, ad in enumerate(adlar):
            if not PAKET_DESENI.match(ad):
                self.hata(
                    f"{yer}[{sira}]",
                    f"'{ad}' geçerli bir paket adı değil "
                    "(küçük harf, rakam, '+', '-' ve '.' kullanılabilir)",
                )
                continue
            if ad in gorulen:
                self.uyari(f"{yer}[{sira}]", f"'{ad}' listede birden fazla kez geçiyor")
            gorulen.add(ad)
            gecerli.append(ad)
        return gecerli

    def _profil_ici_yol(self, deger: str, yer: str) -> None:
        """Profil dizinine göre göreli, dışarı çıkmayan yol (betikler, kaynak dosyalar).

        Güvenlik kuralı: yetkili yardımcı bu dosyaları root olarak
        çalıştırıp kopyalayacağı için profil dizininin dışını
        gösteremezler.
        """
        yol = PurePosixPath(deger)
        if yol.is_absolute():
            self.hata(yer, f"'{deger}' mutlak yol olamaz; profil dizinine göre göreli yazın")
            return
        if ".." in yol.parts:
            self.hata(yer, f"'{deger}' profil dizininin dışına çıkıyor ('..' kullanılamaz)")
            return
        if self.profil_dizini is not None and not (self.profil_dizini / deger).is_file():
            self.uyari(yer, f"'{deger}' dosyası profil dizininde bulunamadı")

    # -- bölümler ----------------------------------------------------------
    def kok(self, veri: Any) -> dict | None:
        if not isinstance(veri, dict):
            self.hata("", f"dosyanın kökü alan: değer çiftlerinden oluşmalı, {_tur_adi(veri)} bulundu")
            return None
        self._bilinmeyen_alanlar(veri, UST_ALANLAR, "")
        for alan in ZORUNLU_ALANLAR:
            if alan not in veri:
                self.hata(alan, "zorunlu alan eksik")
        return veri

    def kimlik(self, veri: dict) -> None:
        if "kimlik" not in veri:
            return
        kimlik = veri["kimlik"]
        if not isinstance(kimlik, str) or not kimlik:
            self.hata("kimlik", f"boş olmayan bir dize bekleniyordu, {_tur_adi(kimlik)} bulundu")
            return
        if not KIMLIK_DESENI.match(kimlik):
            self.hata(
                "kimlik",
                f"'{kimlik}' geçersiz; yalnızca küçük harf, rakam, '-' ve '_' kullanılabilir "
                "(Türkçe karakter ve boşluk olmaz)",
            )
            return
        # Profil kendi klasöründeyse (profiller/<kimlik>/profil.yaml) klasör
        # adıyla kimlik aynı olmalı; karışıklığı önler.
        if self.klasor_adi and self.klasor_adi != kimlik:
            self.uyari("kimlik", f"'{kimlik}' bulunduğu klasörün adıyla ('{self.klasor_adi}') aynı değil")

    def temel(self, veri: dict) -> None:
        """``temel``: başka bir profili temel alma (G-14)."""
        if "temel" not in veri or veri["temel"] is None:
            return
        temel = veri["temel"]
        if not isinstance(temel, str) or not KIMLIK_DESENI.match(temel):
            self.hata(
                "temel",
                f"'{temel}' geçerli bir profil kimliği değil "
                "(küçük harf, rakam, '-' ve '_' kullanılabilir)",
            )
            return
        if temel == veri.get("kimlik"):
            self.hata("temel", "profil kendisini temel alamaz")

    def metin_alanlari(self, veri: dict) -> None:
        if "ad" in veri and (not isinstance(veri["ad"], str) or not veri["ad"].strip()):
            self.hata("ad", f"boş olmayan bir dize bekleniyordu, {_tur_adi(veri['ad'])} bulundu")
        for alan in ("aciklama", "simge"):
            if alan in veri and veri[alan] is not None and not isinstance(veri[alan], str):
                self.hata(alan, f"dize bekleniyordu, {_tur_adi(veri[alan])} bulundu")
        if "aciklama" not in veri:
            self.uyari("aciklama", "açıklama yok; profil düğmesinin altında boş görünecek")

    def surumler(self, veri: dict) -> None:
        if "surum" in veri:
            surum = veri["surum"]
            # bool da Python'da int sayıldığı için ayrıca dışlanıyor
            if isinstance(surum, bool) or not isinstance(surum, int) or surum < 1:
                self.hata("surum", f"1 ya da daha büyük bir tam sayı olmalı, '{surum}' bulundu")
        if "pardus" in veri and veri["pardus"] is not None:
            pardus = veri["pardus"]
            if isinstance(pardus, (int, float)) and not isinstance(pardus, bool):
                pardus = str(pardus)
            if not isinstance(pardus, str) or not PARDUS_DESENI.match(pardus.strip()):
                self.hata(
                    "pardus",
                    f"'{veri['pardus']}' geçerli bir sürüm koşulu değil (örnekler: \"25\", \">=23.0\")",
                )

    def depo_bilesenleri(self, veri: dict) -> list[str]:
        bilesenler = self._dize_listesi(veri.get("depo_bilesenleri"), "depo_bilesenleri")
        gecerli = []
        for sira, bilesen in enumerate(bilesenler):
            if bilesen not in GECERLI_BILESENLER:
                oneri = difflib.get_close_matches(bilesen, GECERLI_BILESENLER, n=1)
                ek = f" '{oneri[0]}' mi demek istediniz?" if oneri else ""
                self.hata(
                    f"depo_bilesenleri[{sira}]",
                    f"'{bilesen}' bilinen bir depo bileşeni değil.{ek} "
                    f"(Geçerli olanlar: {', '.join(GECERLI_BILESENLER)})",
                )
            elif bilesen in gecerli:
                self.uyari(f"depo_bilesenleri[{sira}]", f"'{bilesen}' birden fazla kez yazılmış")
            else:
                gecerli.append(bilesen)
        return gecerli

    def paketler(self, veri: dict) -> set[str]:
        """Zorunlu paketleri ve isteğe bağlı grupları denetler; tüm paket adlarını döndürür."""
        paketler = veri.get("paketler")
        if paketler is None:
            self.uyari("paketler", "profilde hiç paket yok")
            return set()
        if not isinstance(paketler, dict):
            self.hata("paketler", f"'zorunlu' ve 'istege_bagli' alanlarını içermeli, {_tur_adi(paketler)} bulundu")
            return set()
        self._bilinmeyen_alanlar(paketler, PAKETLER_ALANLARI, "paketler")

        zorunlu = self._paket_adlari(paketler.get("zorunlu"), "paketler.zorunlu")
        tum = set(zorunlu)

        gruplar = paketler.get("istege_bagli")
        if gruplar is None:
            return tum
        if not isinstance(gruplar, dict):
            self.hata(
                "paketler.istege_bagli",
                f"grup adı: içerik çiftlerinden oluşmalı, {_tur_adi(gruplar)} bulundu",
            )
            return tum

        for grup_kimlik, govde in gruplar.items():
            yer = f"paketler.istege_bagli.{grup_kimlik}"
            if not isinstance(grup_kimlik, str) or not KIMLIK_DESENI.match(grup_kimlik):
                self.hata(
                    yer,
                    f"grup adı '{grup_kimlik}' geçersiz; küçük harf, rakam, '-' ve '_' kullanılabilir",
                )
            # Kısa biçim de kabul: grup_adi: [paket1, paket2]
            if isinstance(govde, list):
                govde = {"paketler": govde}
            if not isinstance(govde, dict):
                self.hata(yer, "grup bir paket listesi ya da 'paketler' alanı içeren bir eşleme olmalı")
                continue
            self._bilinmeyen_alanlar(govde, GRUP_ALANLARI, yer)
            if "paketler" not in govde:
                self.hata(f"{yer}.paketler", "grubun paket listesi eksik")
                continue
            grup_paketleri = self._paket_adlari(govde["paketler"], f"{yer}.paketler")
            if not grup_paketleri and isinstance(govde["paketler"], list):
                self.uyari(f"{yer}.paketler", "grupta hiç paket yok")
            if "aciklama" in govde and not isinstance(govde["aciklama"], str):
                self.hata(f"{yer}.aciklama", f"dize bekleniyordu, {_tur_adi(govde['aciklama'])} bulundu")
            if "aciklama" not in govde:
                self.uyari(f"{yer}.aciklama", "açıklama yok; onay kutusunda grup adı görünecek")
            if "varsayilan" in govde and not isinstance(govde["varsayilan"], bool):
                self.hata(f"{yer}.varsayilan", f"true ya da false olmalı, '{govde['varsayilan']}' bulundu")
            for ad in grup_paketleri:
                if ad in zorunlu:
                    self.uyari(
                        f"{yer}.paketler",
                        f"'{ad}' zaten zorunlu paketlerde var; gruptan çıkarılabilir",
                    )
            tum.update(grup_paketleri)
        return tum

    def dosyalar(self, veri: dict) -> None:
        dosyalar = veri.get("dosyalar")
        if dosyalar is None:
            return
        if not isinstance(dosyalar, list):
            self.hata("dosyalar", f"liste bekleniyordu, {_tur_adi(dosyalar)} bulundu")
            return
        hedefler: set[str] = set()
        for sira, girdi in enumerate(dosyalar):
            yer = f"dosyalar[{sira}]"
            if not isinstance(girdi, dict):
                self.hata(yer, "'kaynak' ve 'hedef' alanlarını içermeli")
                continue
            self._bilinmeyen_alanlar(girdi, DOSYA_ALANLARI, yer)
            kaynak, hedef = girdi.get("kaynak"), girdi.get("hedef")
            for ad, deger in (("kaynak", kaynak), ("hedef", hedef)):
                if not isinstance(deger, str) or not deger:
                    self.hata(f"{yer}.{ad}", "zorunlu; boş olmayan bir yol yazın")
            if isinstance(kaynak, str) and kaynak:
                self._profil_ici_yol(kaynak, f"{yer}.kaynak")
            if isinstance(hedef, str) and hedef:
                yol = PurePosixPath(hedef)
                if not yol.is_absolute():
                    self.hata(f"{yer}.hedef", f"'{hedef}' mutlak bir yol olmalı ('/' ile başlamalı)")
                elif ".." in yol.parts:
                    self.hata(f"{yer}.hedef", f"'{hedef}' içinde '..' kullanılamaz")
                elif hedef in hedefler:
                    self.hata(f"{yer}.hedef", f"'{hedef}' hedefine birden fazla dosya kopyalanıyor")
                hedefler.add(hedef)

    def betikler(self, veri: dict) -> None:
        betikler = veri.get("betikler")
        if betikler is None:
            return
        if not isinstance(betikler, dict):
            self.hata("betikler", f"'once' ve 'sonra' alanlarını içermeli, {_tur_adi(betikler)} bulundu")
            return
        self._bilinmeyen_alanlar(betikler, BETIK_ALANLARI, "betikler")
        for zaman in BETIK_ALANLARI:
            for sira, yol in enumerate(self._dize_listesi(betikler.get(zaman), f"betikler.{zaman}")):
                self._profil_ici_yol(yol, f"betikler.{zaman}[{sira}]")
                if not yol.endswith(".sh"):
                    self.uyari(f"betikler.{zaman}[{sira}]", f"'{yol}' bir kabuk betiği (.sh) gibi görünmüyor")

    def lisanslar(self, veri: dict, tum_paketler: set[str], bilesenler: list[str]) -> None:
        bildirilen = set(self._paket_adlari(veri.get("kapali_lisansli"), "kapali_lisansli"))
        for ad in sorted(bildirilen - tum_paketler):
            self.uyari("kapali_lisansli", f"'{ad}' kapalı lisanslı olarak işaretlenmiş ama profilde kullanılmıyor")
        kapali = (bildirilen | KAPALI_LISANSLI_PAKETLER) & tum_paketler
        # Kapalı lisanslı paketler Pardus deposunun contrib / non-free
        # bileşenlerinde durur; ikisi de yazılmadıysa paketler depoda
        # bulunamayabilir (G-20).
        # Temel profil varsa bileşenler oradan da gelebilir; burada bilinemez.
        if kapali and not {"contrib", "non-free"} & set(bilesenler) and not veri.get("temel"):
            self.uyari(
                "depo_bilesenleri",
                f"kapalı lisanslı paketler var ({', '.join(sorted(kapali))}) ama "
                "'contrib' ya da 'non-free' bileşeni yazılmamış; paketler depoda bulunamayabilir",
            )


def dogrula(
    veri: Any, profil_dizini: Path | None = None, klasor_adi: str | None = None
) -> DogrulamaSonucu:
    """YAML'dan okunmuş profil verisini denetler.

    ``profil_dizini`` verilirse betik ve kaynak dosyaların gerçekten var
    olup olmadığına da bakılır (yoksa uyarı). ``klasor_adi`` verilirse
    kimliğin klasör adıyla aynı olup olmadığına bakılır.
    """
    denetci = _Denetci(profil_dizini, klasor_adi)
    kok = denetci.kok(veri)
    if kok is None:
        return denetci.sonuc
    denetci.kimlik(kok)
    denetci.temel(kok)
    denetci.metin_alanlari(kok)
    denetci.surumler(kok)
    bilesenler = denetci.depo_bilesenleri(kok)
    tum_paketler = denetci.paketler(kok)
    denetci.dosyalar(kok)
    denetci.betikler(kok)
    denetci.lisanslar(kok, tum_paketler, bilesenler)
    return denetci.sonuc


def dosyayi_dogrula(yol: Path) -> tuple[Any, DogrulamaSonucu]:
    """Dosyayı okuyup doğrular; (okunan veri, sonuç) döndürür.

    YAML okunamazsa veri ``None`` olur ve sonuçta tek bir hata bulunur.
    """
    import yaml  # yalnızca dosya okurken gerekli

    try:
        with yol.open(encoding="utf-8") as dosya:
            veri = yaml.safe_load(dosya)
    except OSError as hata:
        sonuc = DogrulamaSonucu([Bulgu("hata", "", f"dosya okunamadı: {hata.strerror or hata}")])
        return None, sonuc
    except yaml.YAMLError as hata:
        konum = ""
        isaret = getattr(hata, "problem_mark", None)
        if isaret is not None:
            konum = f"{isaret.line + 1}. satır, {isaret.column + 1}. sütun: "
        sorun = getattr(hata, "problem", None) or str(hata)
        sonuc = DogrulamaSonucu([Bulgu("hata", "", f"YAML sözdizimi hatası ({konum}{sorun})")])
        return None, sonuc
    klasor_adi = yol.parent.name if yol.name == "profil.yaml" else None
    return veri, dogrula(veri, yol.parent, klasor_adi)


# ---------------------------------------------------------------------------
# yardımcı işlevler
# ---------------------------------------------------------------------------


def _yer(ust: str, alt: str) -> str:
    return f"{ust}.{alt}" if ust else alt


def _tur_adi(deger: Any) -> str:
    if deger is None:
        return "boş değer"
    if isinstance(deger, str) and not deger.strip():
        return "boş dize"
    if isinstance(deger, bool):
        return "true/false"
    if isinstance(deger, (int, float)):
        return "sayı"
    if isinstance(deger, str):
        return "dize"
    if isinstance(deger, list):
        return "liste"
    if isinstance(deger, dict):
        return "eşleme"
    return type(deger).__name__


# ---------------------------------------------------------------------------
# komut satırı
# ---------------------------------------------------------------------------


def main(argumanlar: list[str] | None = None) -> int:
    """Profil yazanlar için: dosyaları denetler, sorunları yazar.

    Çıkış kodu: 0 = hepsi geçerli, 1 = en az bir dosyada hata var, 2 = kullanım hatası.
    """
    argumanlar = sys.argv[1:] if argumanlar is None else argumanlar
    if not argumanlar or argumanlar[0] in ("-h", "--help", "--yardim"):
        print("Kullanım: python3 -m pardus_ortam_kurucu.dogrula PROFIL.yaml ...")
        return 2

    hatali = 0
    for arguman in argumanlar:
        yol = Path(arguman)
        _veri, sonuc = dosyayi_dogrula(yol)
        if sonuc.gecerli and not sonuc.uyarilar:
            print(f"{yol}: geçerli")
            continue
        durum = "geçerli" if sonuc.gecerli else "GEÇERSİZ"
        print(f"{yol}: {durum} ({len(sonuc.hatalar)} hata, {len(sonuc.uyarilar)} uyarı)")
        for bulgu in sonuc.hatalar + sonuc.uyarilar:
            print(f"  {bulgu}")
        if not sonuc.gecerli:
            hatali += 1
    return 1 if hatali else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
