"""Profil doğrulayıcısının testleri.

Her test küçük bir profil yazıp doğrulayıcının beklenen hatayı ya da
uyarıyı bulduğunu, geçerli profilde ise hata bulmadığını kontrol eder.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pardus_ortam_kurucu.cekirdek.dogrulayici import (
    dogrula,
    dosyayi_dogrula,
    main,
    pardus_kosulu_saglaniyor_mu,
)
from pardus_ortam_kurucu.cekirdek.profil import ProfilHatasi, profil_oku

KOK = Path(__file__).resolve().parent.parent

GECERLI = """
kimlik: deneme
ad: Deneme
aciklama: Testler için
surum: 1
pardus: ">=23.0"
depo_bilesenleri: [main, contrib]
paketler:
  zorunlu: [cups, libreoffice-l10n-tr, g++]
  istege_bagli:
    ek:
      aciklama: Ek araçlar
      paketler: [gimp]
      varsayilan: true
    kisa: [vlc]
"""


def _veri(metin: str = GECERLI, **degisiklik):
    """Geçerli profili okuyup verilen alanları değiştirir."""
    veri = yaml.safe_load(metin)
    for anahtar, deger in degisiklik.items():
        if deger is None:
            veri.pop(anahtar, None)
        else:
            veri[anahtar] = deger
    return veri


def _hata_alanlari(sonuc):
    return [b.alan for b in sonuc.hatalar]


def _uyari_alanlari(sonuc):
    return [b.alan for b in sonuc.uyarilar]


# --- geçerli profiller ------------------------------------------------------


def test_gecerli_profil_hatasiz():
    sonuc = dogrula(_veri())
    assert sonuc.gecerli
    assert sonuc.hatalar == []


def test_depodaki_tum_profiller_gecerli():
    """Projeyle gelen her profil doğrulayıcıdan hatasız geçmeli."""
    yollar = sorted((KOK / "profiller").glob("*/profil.yaml"))
    assert yollar, "profiller/ altında hiç profil bulunamadı"
    for yol in yollar:
        _veri_, sonuc = dosyayi_dogrula(yol)
        assert sonuc.gecerli, f"{yol}: " + "; ".join(str(b) for b in sonuc.hatalar)


def test_depodaki_profillerin_betikleri_ve_dosyalari_var():
    """Profillerde adı geçen betik ve dosyalar gerçekten olmalı (uyarı da kalmamalı)."""
    for yol in sorted((KOK / "profiller").glob("*/profil.yaml")):
        _veri_, sonuc = dosyayi_dogrula(yol)
        eksik = [str(b) for b in sonuc.uyarilar if "bulunamadı" in b.ileti]
        assert not eksik, f"{yol}: {eksik}"


# --- tüm hatalar birden ----------------------------------------------------


def test_tum_hatalar_birden_listelenir():
    """İlk hatada durulmaz; kullanıcı her şeyi tek seferde görür."""
    veri = _veri(kimlik="Büyük Harf", surum="bir", depo_bilesenleri=["nonfree"])
    sonuc = dogrula(veri)
    assert {"kimlik", "surum", "depo_bilesenleri[0]"} <= set(_hata_alanlari(sonuc))


# --- üst düzey alanlar -----------------------------------------------------


@pytest.mark.parametrize("alan", ["kimlik", "ad"])
def test_zorunlu_alan_eksik(alan):
    sonuc = dogrula(_veri(**{alan: None}))
    assert alan in _hata_alanlari(sonuc)


def test_kok_eslesme_degilse_hata():
    sonuc = dogrula(["kimlik", "ad"])
    assert not sonuc.gecerli


def test_yazim_hatali_alan_oneriyle_yakalanir():
    veri = _veri()
    veri["paketlr"] = veri.pop("paketler")
    sonuc = dogrula(veri)
    hata = next(b for b in sonuc.hatalar if b.alan == "paketlr")
    assert "'paketler' mi demek istediniz" in hata.ileti


@pytest.mark.parametrize("kimlik", ["Hastane", "akıllı-tahta", "iki kelime", "-bas", ""])
def test_gecersiz_kimlik(kimlik):
    assert "kimlik" in _hata_alanlari(dogrula(_veri(kimlik=kimlik)))


@pytest.mark.parametrize("kimlik", ["hastane", "akilli-tahta", "okul_lab", "lab2"])
def test_gecerli_kimlik(kimlik):
    assert dogrula(_veri(kimlik=kimlik)).gecerli


@pytest.mark.parametrize("surum", [0, -1, "1", True, 1.5])
def test_gecersiz_surum(surum):
    assert "surum" in _hata_alanlari(dogrula(_veri(surum=surum)))


@pytest.mark.parametrize("pardus", ["25", ">=23.0", "==25.2", "<26", 25])
def test_gecerli_pardus_kosulu(pardus):
    assert dogrula(_veri(pardus=pardus)).gecerli


@pytest.mark.parametrize("pardus", ["yirmibes", ">=", "=>23", "23.x"])
def test_gecersiz_pardus_kosulu(pardus):
    assert "pardus" in _hata_alanlari(dogrula(_veri(pardus=pardus)))


def test_aciklama_yoksa_uyari():
    sonuc = dogrula(_veri(aciklama=None))
    assert sonuc.gecerli
    assert "aciklama" in _uyari_alanlari(sonuc)


# --- depo bileşenleri ------------------------------------------------------


def test_bilinmeyen_depo_bileseni_oneriyle():
    sonuc = dogrula(_veri(depo_bilesenleri=["main", "nonfree"]))
    hata = next(b for b in sonuc.hatalar if b.alan == "depo_bilesenleri[1]")
    assert "'non-free' mi demek istediniz" in hata.ileti


def test_depo_bileseni_liste_olmali():
    assert "depo_bilesenleri" in _hata_alanlari(dogrula(_veri(depo_bilesenleri="main")))


# --- paketler --------------------------------------------------------------


@pytest.mark.parametrize("ad", ["Cups", "libre office", "paket_adi", "a", "-paket", "ş"])
def test_gecersiz_paket_adi(ad):
    veri = _veri()
    veri["paketler"]["zorunlu"] = [ad]
    assert "paketler.zorunlu[0]" in _hata_alanlari(dogrula(veri))


def test_tekrarlanan_paket_uyari():
    veri = _veri()
    veri["paketler"]["zorunlu"] = ["cups", "cups"]
    sonuc = dogrula(veri)
    assert sonuc.gecerli
    assert "paketler.zorunlu[1]" in _uyari_alanlari(sonuc)


def test_zorunlu_liste_degilse_hata():
    veri = _veri()
    veri["paketler"]["zorunlu"] = "cups"
    assert "paketler.zorunlu" in _hata_alanlari(dogrula(veri))


def test_grubun_paket_listesi_eksik():
    veri = _veri()
    veri["paketler"]["istege_bagli"]["ek"].pop("paketler")
    assert "paketler.istege_bagli.ek.paketler" in _hata_alanlari(dogrula(veri))


def test_grup_varsayilan_true_false_olmali():
    veri = _veri()
    veri["paketler"]["istege_bagli"]["ek"]["varsayilan"] = "evet"
    assert "paketler.istege_bagli.ek.varsayilan" in _hata_alanlari(dogrula(veri))


def test_grupta_yazim_hatali_alan():
    veri = _veri()
    veri["paketler"]["istege_bagli"]["ek"]["paketlr"] = ["x"]
    assert "paketler.istege_bagli.ek.paketlr" in _hata_alanlari(dogrula(veri))


def test_zorunlu_paket_grupta_da_varsa_uyari():
    veri = _veri()
    veri["paketler"]["istege_bagli"]["ek"]["paketler"] = ["cups"]
    sonuc = dogrula(veri)
    assert sonuc.gecerli
    assert "paketler.istege_bagli.ek.paketler" in _uyari_alanlari(sonuc)


def test_paketsiz_profil_uyari():
    sonuc = dogrula(_veri(paketler=None))
    assert sonuc.gecerli
    assert "paketler" in _uyari_alanlari(sonuc)


# --- dosyalar ve betikler (güvenlik) ---------------------------------------


@pytest.mark.parametrize("kaynak", ["../disari.conf", "/etc/shadow", "a/../../b"])
def test_profil_disina_cikan_kaynak(kaynak):
    veri = _veri(dosyalar=[{"kaynak": kaynak, "hedef": "/etc/a.conf"}])
    assert "dosyalar[0].kaynak" in _hata_alanlari(dogrula(veri))


@pytest.mark.parametrize("hedef", ["etc/goreli", "/etc/../../kacis", ""])
def test_gecersiz_hedef(hedef):
    veri = _veri(dosyalar=[{"kaynak": "a.conf", "hedef": hedef}])
    assert "dosyalar[0].hedef" in _hata_alanlari(dogrula(veri))


def test_ayni_hedefe_iki_dosya():
    veri = _veri(
        dosyalar=[
            {"kaynak": "a.conf", "hedef": "/etc/a.conf"},
            {"kaynak": "b.conf", "hedef": "/etc/a.conf"},
        ]
    )
    assert "dosyalar[1].hedef" in _hata_alanlari(dogrula(veri))


@pytest.mark.parametrize("betik", ["../kotu.sh", "/bin/rm"])
def test_profil_disina_cikan_betik(betik):
    veri = _veri(betikler={"once": [betik]})
    assert "betikler.once[0]" in _hata_alanlari(dogrula(veri))


def test_bilinmeyen_betik_zamani():
    veri = _veri(betikler={"oncesi": ["a.sh"]})
    hata = next(b for b in dogrula(veri).hatalar if b.alan == "betikler.oncesi")
    assert "'once' mi demek istediniz" in hata.ileti


def test_eksik_betik_dosyasi_uyari(tmp_path):
    """Dosyanın olmaması hata değil uyarıdır; kurulum planı da ayrıca uyarır."""
    veri = _veri(betikler={"sonra": ["betikler/yok.sh"]})
    sonuc = dogrula(veri, profil_dizini=tmp_path)
    assert sonuc.gecerli
    assert "betikler.sonra[0]" in _uyari_alanlari(sonuc)


def test_var_olan_betik_uyari_vermez(tmp_path):
    (tmp_path / "betikler").mkdir()
    (tmp_path / "betikler" / "var.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    veri = _veri(betikler={"sonra": ["betikler/var.sh"]})
    assert "betikler.sonra[0]" not in _uyari_alanlari(dogrula(veri, profil_dizini=tmp_path))


# --- kapalı lisans ---------------------------------------------------------


def test_kapali_lisansli_paket_icin_bilesen_uyarisi():
    veri = _veri(depo_bilesenleri=["main"])
    veri["paketler"]["zorunlu"].append("akia")
    sonuc = dogrula(veri)
    assert sonuc.gecerli
    assert "depo_bilesenleri" in _uyari_alanlari(sonuc)


def test_non_free_yazilinca_uyari_yok():
    veri = _veri(depo_bilesenleri=["main", "non-free"])
    veri["paketler"]["zorunlu"].append("akia")
    assert "depo_bilesenleri" not in _uyari_alanlari(dogrula(veri))


def test_kullanilmayan_kapali_lisans_bildirimi():
    sonuc = dogrula(_veri(kapali_lisansli=["anydesk"]))
    assert "kapali_lisansli" in _uyari_alanlari(sonuc)


# --- dosyadan okuma ve profil.py ile bağlantı -----------------------------


def test_bozuk_yaml_satir_numarasiyla(tmp_path):
    yol = tmp_path / "profil.yaml"
    yol.write_text("kimlik: a\nad: [\n", encoding="utf-8")
    _veri_, sonuc = dosyayi_dogrula(yol)
    assert not sonuc.gecerli
    assert "satır" in sonuc.hatalar[0].ileti


def test_klasor_adi_kimlikten_farkliysa_uyari(tmp_path):
    dizin = tmp_path / "ofis"
    dizin.mkdir()
    (dizin / "profil.yaml").write_text(GECERLI, encoding="utf-8")  # kimlik: deneme
    _veri_, sonuc = dosyayi_dogrula(dizin / "profil.yaml")
    assert sonuc.gecerli
    assert "kimlik" in _uyari_alanlari(sonuc)


def test_profil_hatasi_tum_hatalari_icerir(tmp_path):
    yol = tmp_path / "profil.yaml"
    yol.write_text("kimlik: Kotu Kimlik\nad: A\nsurum: 0\n", encoding="utf-8")
    with pytest.raises(ProfilHatasi) as bilgi:
        profil_oku(yol)
    ileti = str(bilgi.value)
    assert "2 hata" in ileti
    assert "kimlik" in ileti and "surum" in ileti
    assert len(bilgi.value.bulgular) >= 2


def test_kisa_grup_bicimi_okunur(tmp_path):
    yol = tmp_path / "profil.yaml"
    yol.write_text(GECERLI, encoding="utf-8")
    profil = profil_oku(yol)
    assert profil.grup("kisa").paketler == ("vlc",)
    assert profil.grup("kisa").aciklama == "kisa"
    assert profil.grup("ek").varsayilan is True


# --- komut satırı ----------------------------------------------------------


def test_komut_satiri_cikis_kodlari(tmp_path, capsys):
    iyi = tmp_path / "iyi.yaml"
    iyi.write_text(GECERLI, encoding="utf-8")
    kotu = tmp_path / "kotu.yaml"
    kotu.write_text("ad: Kimliksiz\n", encoding="utf-8")

    assert main([str(iyi)]) == 0
    assert main([str(iyi), str(kotu)]) == 1
    assert "GEÇERSİZ" in capsys.readouterr().out
    assert main([]) == 2



# --- Pardus sürüm koşulu ---------------------------------------------------


@pytest.mark.parametrize(
    "kosul, surum, beklenen",
    [
        (">=23.0", "25.1", True),
        (">=23.0", "23.0", True),
        (">=23.0", "21", False),
        ("==25.2", "25.2", True),
        ("==25.2", "25.1", False),
        ("<25", "23.3", True),
        (">25", "25.0", False),
        ("25", "25.1", True),
        ("25", "23.3", False),
        (">=23.0", "testing", None),
        ("abc", "25.1", None),
    ],
)
def test_pardus_kosulu(kosul, surum, beklenen):
    assert pardus_kosulu_saglaniyor_mu(kosul, surum) is beklenen