"""Yetkili yardımcı süreç, APT entegrasyonu, kilit, günlük, yedekleme ve paketleme testleri."""

from __future__ import annotations

import fcntl
import io
import json
import os
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pardus_ortam_kurucu.cekirdek.modeller import AdimDurumu
from pardus_ortam_kurucu.cekirdek.olaylar import satir_coz
from pardus_ortam_kurucu.cekirdek.plan import plan_olustur
from pardus_ortam_kurucu.cekirdek.profil import profil_oku
from pardus_ortam_kurucu.cekirdek.takipci import KurulumTakipcisi
from pardus_ortam_kurucu.cekirdek.yardimci_istemci import plani_serilestir, yardimci_kurulu_mu
from pardus_ortam_kurucu.yardimci.apt_yonetici import (
    AptHatasi,
    depo_bileseni_ac,
    dpkg_kurtarma_gerekli_mi,
    degismeyen_paket_iletisini_duzelt,
    paketleri_kur,
    status_fd_satir_coz,
)
from pardus_ortam_kurucu.yardimci.betik import BetikHatasi, betik_calistir
from pardus_ortam_kurucu.yardimci.gunluk import KurulumGunlugu
from pardus_ortam_kurucu.yardimci.guvenlik import (
    GuvenlikHatasi,
    dizin_guvenli_mi,
    dosya_guvenli_mi,
    guvenilir_profil_yukle,
    hedef_yol_guvenli_mi,
)
from pardus_ortam_kurucu.yardimci.kilit import (
    KilitHatasi,
    UygulamaKilidi,
    apt_kilidi_durumu,
    apt_kilidini_bekle,
)
from pardus_ortam_kurucu.yardimci.yedekleme import YedekYoneticisi
from pardus_ortam_kurucu.yardimci.yurutucu import KurulumYurutucu, YardimciIstegi, main

KOK = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 1. Güvenlik kontrolleri
# ---------------------------------------------------------------------------


def test_kok_zorunlu_root_olmayan_dizini_reddeder(tmp_path: Path):
    if os.geteuid() == 0:
        pytest.skip("root kullanıcı ile çalışıyor")
    with pytest.raises(GuvenlikHatasi, match="root kullanıcısına ait değil"):
        dizin_guvenli_mi(tmp_path, kok_zorunlu=True)


def test_profil_disina_tasan_sembolik_bag_reddedilir(tmp_path: Path):
    profil_dizini = tmp_path / "profil"
    profil_dizini.mkdir()
    dis_dosya = tmp_path / "gizli.txt"
    dis_dosya.write_text("gizli", encoding="utf-8")
    bag = profil_dizini / "kacis.txt"
    bag.symlink_to(dis_dosya)

    with pytest.raises(GuvenlikHatasi, match="dışına taşıyor"):
        dosya_guvenli_mi(bag, profil_dizini, kok_zorunlu=False)


@pytest.mark.parametrize(
    "hedef",
    [
        Path("goreli/yol.conf"),
        Path("/etc/../etc/passwd"),
        Path("/"),
        Path("/proc/sys/kernel"),
        Path("/sys/class/net"),
        Path("/dev/sda"),
    ],
)
def test_guvensiz_hedef_yollar_reddedilir(hedef: Path):
    with pytest.raises(GuvenlikHatasi):
        hedef_yol_guvenli_mi(hedef)


def test_gecersiz_profil_kimligi_reddedilir(tmp_path: Path):
    for kotu in ("../etc", "a/b", "", ".."):
        with pytest.raises(GuvenlikHatasi):
            guvenilir_profil_yukle(kotu, dizinler=[tmp_path], kok_zorunlu=False)


def test_guvenilir_profil_yukleme(profil_dizini: Path):
    profil = guvenilir_profil_yukle("deneme", dizinler=[profil_dizini], kok_zorunlu=False)
    assert profil.kimlik == "deneme"
    assert profil.ad == "Deneme Profili"


# ---------------------------------------------------------------------------
# 2. Eşzamanlılık ve kilit mekanizması
# ---------------------------------------------------------------------------


def test_uygulama_kilidi_cift_calismayi_engeller(tmp_path: Path):
    kilit_yolu = tmp_path / "pok.lock"
    with UygulamaKilidi(kilit_yolu):
        assert kilit_yolu.exists()
        ikinci = UygulamaKilidi(kilit_yolu)
        with pytest.raises(KilitHatasi, match="zaten çalışıyor"):
            ikinci.al()
    # İlk kilit bırakıldıktan sonra tekrar alınabilmeli
    with UygulamaKilidi(kilit_yolu):
        pass


def test_apt_kilidi_algilama_ve_bekleme(tmp_path: Path):
    sahte_kilit = tmp_path / "dpkg-lock"
    sahte_kilit.write_text("", encoding="utf-8")

    # Kilit yokken serbest görünmeli
    mesgul, _ = apt_kilidi_durumu((sahte_kilit,))
    assert mesgul is False

    # Alt süreç POSIX F_SETLK yazma kilidi tutarken algılanmalı
    kod = (
        "import fcntl, sys, time\n"
        "f = open(sys.argv[1], 'r+b')\n"
        "fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "print('KILITLI', flush=True)\n"
        "time.sleep(10)\n"
    )
    tutucu = subprocess.Popen(
        [sys.executable, "-c", kod, str(sahte_kilit)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert tutucu.stdout is not None
        assert tutucu.stdout.readline().strip() == "KILITLI"
        mesgul, ileti = apt_kilidi_durumu((sahte_kilit,))
        assert mesgul is True
        assert "meşgul" in ileti

        with pytest.raises(KilitHatasi):
            apt_kilidini_bekle(zaman_asimi=0.1, aralik=0.05, kilit_dosyalari=(sahte_kilit,))
    finally:
        tutucu.kill()
        tutucu.wait()


# ---------------------------------------------------------------------------
# 3. Günlük mekanizması
# ---------------------------------------------------------------------------


def test_kurulum_gunlugu_yazar_ve_okunabilir_izin_verir(tmp_path: Path):
    with KurulumGunlugu("hastane", kok_dizin=tmp_path) as gunluk:
        gunluk.baslik_yaz("hastane", ("eski_java",), deneme=False)
        gunluk.satir_ekle("paketler", "stdout", "Setting up cups ...")
        gunluk.ozet_yaz(3, 1, 0, durum="basarili")
        yol = gunluk.yol

    assert yol.is_file()
    izin = stat.S_IMODE(os.stat(yol).st_mode)
    assert izin == 0o644
    icerik = yol.read_text(encoding="utf-8")
    assert "Profil: hastane" in icerik
    assert "Setting up cups ..." in icerik
    assert "Başarılı: 3, Atlanan: 1, Başarısız: 0" in icerik


# ---------------------------------------------------------------------------
# 4. Yedekleme ve idempotent dosya kopyalama
# ---------------------------------------------------------------------------


def test_yedekleme_yeni_degisen_ve_ayni_dosya(tmp_path: Path):
    kaynak = tmp_path / "kaynak.conf"
    kaynak.write_text("yeni=1\n", encoding="utf-8")
    hedef = tmp_path / "hedef_kok" / "ayar.conf"
    yedek_koku = tmp_path / "yedekler"

    yonetici = YedekYoneticisi("hastane", kok_dizin=yedek_koku)

    # 1) Yeni dosya oluşturma (yedek gerekmez)
    sonuc1 = yonetici.dosya_kopyala(kaynak, hedef, deneme=False)
    assert sonuc1.durum == "basarili"
    assert sonuc1.yedek_yolu is None
    assert hedef.read_text(encoding="utf-8") == "yeni=1\n"

    # 2) İkinci çalıştırma: içerik aynı -> atlanır, yedek alınmaz (G-12)
    sonuc2 = yonetici.dosya_kopyala(kaynak, hedef, deneme=False)
    assert sonuc2.durum == "atlandi"
    assert sonuc2.yedek_yolu is None
    assert not yonetici.oturum_dizini.exists()

    # 3) Kaynak değişti -> eski dosya yedeklenir ve hedef güncellenir (G-07)
    kaynak.write_text("yeni=2\n", encoding="utf-8")
    sonuc3 = yonetici.dosya_kopyala(kaynak, hedef, deneme=False)
    assert sonuc3.durum == "basarili"
    assert sonuc3.yedek_yolu is not None
    assert sonuc3.yedek_yolu.read_text(encoding="utf-8") == "yeni=1\n"
    assert hedef.read_text(encoding="utf-8") == "yeni=2\n"
    ozet = json.loads((yonetici.oturum_dizini / "yedek-ozeti.json").read_text(encoding="utf-8"))
    assert len(ozet["yedekler"]) == 1


def test_yedekleme_deneme_kipi_dosya_degistirmez(tmp_path: Path):
    kaynak = tmp_path / "kaynak.conf"
    kaynak.write_text("yeni\n", encoding="utf-8")
    hedef = tmp_path / "hedef.conf"
    hedef.write_text("eski\n", encoding="utf-8")
    yedek_koku = tmp_path / "yedekler"

    yonetici = YedekYoneticisi("ofis", kok_dizin=yedek_koku)
    sonuc = yonetici.dosya_kopyala(kaynak, hedef, deneme=True)
    assert sonuc.durum == "atlandi"
    assert "deneme" in sonuc.ileti
    assert hedef.read_text(encoding="utf-8") == "eski\n"
    assert not yedek_koku.exists()


# ---------------------------------------------------------------------------
# 5. Betik çalıştırma
# ---------------------------------------------------------------------------


def test_betik_calistirma_basarili_ve_cikti_akisi(tmp_path: Path):
    betik = tmp_path / "test.sh"
    betik.write_text(
        "#!/bin/sh\necho 'merhaba stdout'\necho 'uyari stderr' >&2\nexit 0\n",
        encoding="utf-8",
    )
    satirlar: list[tuple[str, str]] = []
    durum, _ = betik_calistir(
        betik,
        profil_kimlik="hastane",
        deneme=False,
        satir_geri_cagrisi=lambda akis, s: satirlar.append((akis, s)),
    )
    assert durum == "basarili"
    assert ("stdout", "merhaba stdout") in satirlar
    assert ("stderr", "uyari stderr") in satirlar


def test_betik_hata_kodunda_istisna_firlatir(tmp_path: Path):
    betik = tmp_path / "hata.sh"
    betik.write_text("#!/bin/sh\necho 'kritik hata' >&2\nexit 7\n", encoding="utf-8")
    with pytest.raises(BetikHatasi, match="kod=7"):
        betik_calistir(betik, profil_kimlik="hastane", deneme=False)


def test_betik_deneme_kipinde_calismaz(tmp_path: Path):
    isaret = tmp_path / "calisti.txt"
    betik = tmp_path / "yaz.sh"
    betik.write_text(f"#!/bin/sh\ntouch '{isaret}'\n", encoding="utf-8")
    durum, ileti = betik_calistir(betik, profil_kimlik="hastane", deneme=True)
    assert durum == "atlandi"
    assert "deneme" in ileti
    assert not isaret.exists()


# ---------------------------------------------------------------------------
# 6. APT entegrasyonu (Status-Fd, depo bileşeni, dpkg kurtarma)
# ---------------------------------------------------------------------------


def test_status_fd_satir_coz():
    sonuc = status_fd_satir_coz("pmstatus:openjdk-21-jre:42.5000:Unpacking openjdk-21-jre")
    assert sonuc == (42.5, "Unpacking openjdk-21-jre")
    assert status_fd_satir_coz("dlstatus:AlStates:100.0:Retrieved 10 MB") == (
        100.0,
        "Retrieved 10 MB",
    )
    assert status_fd_satir_coz("gecersiz satir") is None
    assert status_fd_satir_coz("bilinmeyen:pkg:10:msg") is None


def test_degismeyen_paket_iletisi_duzeltilir():
    """Yalnızca tetikleyicisi çalışan kurulu paket "Installed" diye gösterilmez."""
    degismeyenler = {"libglib2.0-0t64"}
    assert (
        degismeyen_paket_iletisini_duzelt("Installed libglib2.0-0t64 (amd64)", degismeyenler)
        == "Yapılandırıldı: libglib2.0-0t64"
    )
    # Gerçekten kurulan paket ve başka iletiler olduğu gibi kalır
    assert (
        degismeyen_paket_iletisini_duzelt("Installed pcscd (amd64)", degismeyenler)
        == "Installed pcscd (amd64)"
    )
    assert (
        degismeyen_paket_iletisini_duzelt("Unpacking libglib2.0-0t64", degismeyenler)
        == "Unpacking libglib2.0-0t64"
    )


def test_depo_bileseni_ac_klasik_ve_idempotent(tmp_path: Path):
    sources = tmp_path / "sources.list"
    sources.write_text(
        "# Pardus 25\ndeb http://depo.pardus.org.tr/pardus yirmibes main\n",
        encoding="utf-8",
    )
    sources_d = tmp_path / "sources.list.d"
    sources_d.mkdir()
    yedekleyici = YedekYoneticisi("hastane", kok_dizin=tmp_path / "yedek")

    # İlk çağrı contrib ekler ve yedek alır
    durum1, _ = depo_bileseni_ac(
        "contrib", yedekleyici, sources_list=sources, sources_dir=sources_d, deneme=False
    )
    assert durum1 == "basarili"
    assert "main contrib" in sources.read_text(encoding="utf-8")
    assert len(yedekleyici.kayitlar) == 1

    # İkinci çağrı idempotent: zaten açık -> atlanır
    durum2, ileti2 = depo_bileseni_ac(
        "contrib", yedekleyici, sources_list=sources, sources_dir=sources_d, deneme=False
    )
    assert durum2 == "atlandi"
    assert "zaten açık" in ileti2
    assert len(yedekleyici.kayitlar) == 1


def test_depo_bileseni_ac_deb822(tmp_path: Path):
    sources_d = tmp_path / "sources.list.d"
    sources_d.mkdir()
    dosya = sources_d / "pardus.sources"
    dosya.write_text(
        "Types: deb\nURIs: http://depo.pardus.org.tr/pardus\nSuites: yirmibes\nComponents: main\n",
        encoding="utf-8",
    )
    yedekleyici = YedekYoneticisi("hastane", kok_dizin=tmp_path / "yedek")
    durum, _ = depo_bileseni_ac(
        "non-free",
        yedekleyici,
        sources_list=tmp_path / "yok.list",
        sources_dir=sources_d,
        deneme=False,
    )
    assert durum == "basarili"
    assert "Components: main non-free" in dosya.read_text(encoding="utf-8")


def test_dpkg_kurtarma_gerekli_mi(tmp_path: Path):
    assert dpkg_kurtarma_gerekli_mi(tmp_path) is False
    (tmp_path / "0001").write_text("journal", encoding="utf-8")
    assert dpkg_kurtarma_gerekli_mi(tmp_path) is True


def test_paketleri_kur_bos_liste():
    durum, _ = paketleri_kur([])
    assert durum == "atlandi"


# ---------------------------------------------------------------------------
# 7. Uçtan uca yardımcı yürütücü + KurulumTakipcisi entegrasyonu
# ---------------------------------------------------------------------------


def test_yurutucu_deneme_kipi_ve_takipci_uyumu(tmp_path: Path, sahte_sorgulayici):
    profil_koku = tmp_path / "profiller"
    dizin = profil_koku / "ornek"
    (dizin / "dosyalar").mkdir(parents=True)
    (dizin / "betikler").mkdir()
    hedef_dosya = tmp_path / "hedef" / "ayar.conf"
    (dizin / "dosyalar" / "ayar.conf").write_text("a=1\n", encoding="utf-8")
    (dizin / "betikler" / "00-once.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (dizin / "betikler" / "10-sonra.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (dizin / "profil.yaml").write_text(
        f"""
kimlik: ornek
ad: Örnek Profil
paketler:
  zorunlu: [paket-a]
dosyalar:
  - kaynak: dosyalar/ayar.conf
    hedef: {hedef_dosya}
betikler:
  once: [betikler/00-once.sh]
  sonra: [betikler/10-sonra.sh]
""",
        encoding="utf-8",
    )

    sorgu = sahte_sorgulayici()
    cikis = io.StringIO()
    istek = YardimciIstegi(
        profil_kimlik="ornek",
        deneme=True,
        profil_dizinleri=[profil_koku],
        kok_zorunlu=False,
        gunluk_dizini=tmp_path / "gunluk",
        yedek_dizini=tmp_path / "yedek",
        kilit_dosyasi=tmp_path / "pok.lock",
        onkosul_kontrol=False,
        sorgulayici=sorgu,
    )
    kod = KurulumYurutucu(istek, cikis=cikis).calistir()
    assert kod == 0
    assert not hedef_dosya.exists()

    # Çıktıdaki JSON olayları KurulumTakipcisi ile eksiksiz işlenebilmeli
    profil = profil_oku(dizin / "profil.yaml")
    plan = plan_olustur(profil, deneme=True, sorgulayici=sorgu, onkosul_kontrol=False)
    takipci = KurulumTakipcisi(plan)
    for satir in cikis.getvalue().splitlines():
        olay = satir_coz(satir)
        assert olay is not None
        takipci.isle(olay)

    assert takipci.bitti is True
    assert takipci.ozet.tamam is True
    assert takipci.ozet.atlandi == len(plan.adimlar())
    assert takipci.ozet.gunluk is not None
    assert Path(takipci.ozet.gunluk).is_file()


def test_yurutucu_hatali_betikte_durur(tmp_path: Path, sahte_sorgulayici):
    profil_koku = tmp_path / "profiller"
    dizin = profil_koku / "hatali"
    (dizin / "betikler").mkdir(parents=True)
    isaret = tmp_path / "ikinci_calisti"
    (dizin / "betikler" / "00-bozuk.sh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (dizin / "betikler" / "10-sonra.sh").write_text(
        f"#!/bin/sh\ntouch '{isaret}'\n", encoding="utf-8"
    )
    (dizin / "profil.yaml").write_text(
        """
kimlik: hatali
ad: Hatalı Profil
betikler:
  once: [betikler/00-bozuk.sh]
  sonra: [betikler/10-sonra.sh]
""",
        encoding="utf-8",
    )

    cikis = io.StringIO()
    istek = YardimciIstegi(
        profil_kimlik="hatali",
        deneme=False,
        profil_dizinleri=[profil_koku],
        kok_zorunlu=False,
        gunluk_dizini=tmp_path / "gunluk",
        yedek_dizini=tmp_path / "yedek",
        kilit_dosyasi=tmp_path / "pok.lock",
        onkosul_kontrol=False,
        sorgulayici=sahte_sorgulayici(),
    )
    kod = KurulumYurutucu(istek, cikis=cikis).calistir()
    assert kod == 1
    # İlk betik hata verdiği için sonraki betik hiç çalışmamalı
    assert not isaret.exists()

    olaylar = [satir_coz(s) for s in cikis.getvalue().splitlines() if s.strip()]
    turler = [o.tur for o in olaylar if o is not None]
    assert "hata" in turler
    assert turler[-1] == "bitti"
    assert olaylar[-1].durum == "basarisiz"


def test_yardimci_betigi_plan_stdin_ile_calisir(profil_dizini: Path, tmp_path: Path, monkeypatch):
    assert yardimci_kurulu_mu() is True
    monkeypatch.setenv("POK_PROFIL_DIZINI", str(profil_dizini))
    monkeypatch.setenv("POK_GUNLUK_DIZINI", str(tmp_path / "gunluk"))
    monkeypatch.setenv("POK_KILIT_DOSYASI", str(tmp_path / "pok.lock"))

    profil = profil_oku(profil_dizini / "deneme" / "profil.yaml")
    plan = plan_olustur(profil, deneme=True, onkosul_kontrol=False)
    girdi = io.StringIO(plani_serilestir(plan) + "\n")
    cikis = io.StringIO()

    kod = main(["--plan-stdin", "--deneme"], girdi=girdi, cikis=cikis)
    assert kod == 0
    olaylar = [satir_coz(s) for s in cikis.getvalue().splitlines() if s.strip()]
    assert any(o and o.tur == "baslangic" for o in olaylar)
    assert olaylar[-1] is not None and olaylar[-1].tur == "bitti"
    assert olaylar[-1].durum == "basarili"


# ---------------------------------------------------------------------------
# 8. Polkit kuralı ve .deb paketleme dosyaları doğrulaması
# ---------------------------------------------------------------------------


def test_polkit_eylem_dosyasi_gecerli_xml():
    yol = KOK / "veri" / "polkit" / "tr.org.pardus.ortam-kurucu.policy"
    assert yol.is_file()
    kok = ET.fromstring(yol.read_text(encoding="utf-8"))
    assert kok.tag == "policyconfig"
    eylem = kok.find("action")
    assert eylem is not None
    assert eylem.attrib["id"] == "tr.org.pardus.OrtamKurucu.yardimci"
    anotasyonlar = {
        a.attrib["key"]: a.text for a in eylem.findall("annotate")
    }
    assert anotasyonlar["org.freedesktop.policykit.exec.path"] == (
        "/usr/libexec/pardus-ortam-kurucu-yardimci"
    )
    assert anotasyonlar["org.freedesktop.policykit.exec.allow_gui"] == "true"


def test_debian_paketleme_dosyalari_mevcut():
    gerekli = [
        KOK / "debian" / "control",
        KOK / "debian" / "rules",
        KOK / "debian" / "changelog",
        KOK / "debian" / "copyright",
        KOK / "debian" / "source" / "format",
        KOK / "debian" / "pardus-ortam-kurucu.dirs",
        KOK / "debian" / "pardus-ortam-kurucu.postinst",
    ]
    for dosya in gerekli:
        assert dosya.is_file(), f"Eksik Debian paketleme dosyası: {dosya}"
    assert os.access(KOK / "debian" / "rules", os.X_OK)
    assert os.access(KOK / "debian" / "pardus-ortam-kurucu.postinst", os.X_OK)
    assert os.access(KOK / "bin" / "pardus-ortam-kurucu-yardimci", os.X_OK)
