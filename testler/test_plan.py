"""Kurulum planı ve ön koşullar."""

from __future__ import annotations

from pardus_ortam_kurucu.cekirdek.modeller import AdimTuru
from pardus_ortam_kurucu.cekirdek.plan import plan_olustur
from pardus_ortam_kurucu.cekirdek.profil import profil_oku


def _profil(profil_dizini):
    return profil_oku(profil_dizini / "deneme" / "profil.yaml")


def test_kurulu_paketler_ayrilir(profil_dizini, sahte_sorgulayici):
    plan = plan_olustur(
        _profil(profil_dizini),
        secili_gruplar=[],
        sorgulayici=sahte_sorgulayici(kurulu=["paket-a"]),
        onkosul_kontrol=False,
    )
    assert [p.ad for p in plan.kurulu_paketler] == ["paket-a"]
    assert [p.ad for p in plan.kurulacak_paketler] == ["paket-b"]


def test_varsayilan_grup_secili_gelir(profil_dizini, sahte_sorgulayici):
    plan = plan_olustur(
        _profil(profil_dizini),
        sorgulayici=sahte_sorgulayici(),
        onkosul_kontrol=False,
    )
    assert "varsayilan_grup" in plan.secili_gruplar
    assert "paket-d" in [p.ad for p in plan.paketler]
    assert "paket-c" not in [p.ad for p in plan.paketler]


def test_grup_secimi_plani_degistirir(profil_dizini, sahte_sorgulayici):
    plan = plan_olustur(
        _profil(profil_dizini),
        secili_gruplar=["ek"],
        sorgulayici=sahte_sorgulayici(),
        onkosul_kontrol=False,
    )
    assert "paket-c" in [p.ad for p in plan.paketler]


def test_bulunamayan_paket_isaretlenir(profil_dizini, sahte_sorgulayici):
    plan = plan_olustur(
        _profil(profil_dizini),
        secili_gruplar=[],
        sorgulayici=sahte_sorgulayici(bulunmayan=["paket-b"]),
        onkosul_kontrol=False,
    )
    assert [p.ad for p in plan.bulunamayan_paketler] == ["paket-b"]
    assert "paket-b" not in [p.ad for p in plan.kurulacak_paketler]


def test_ayni_dosya_atlanir(profil_dizini, sahte_sorgulayici, tmp_path, monkeypatch):
    """G-12: içeriği aynı olan yapılandırma dosyası tekrar yazılmaz."""
    hedef = tmp_path / "ayar.conf"
    hedef.write_text("anahtar=deger\n", encoding="utf-8")
    profil = _profil(profil_dizini)
    profil = profil.__class__(
        **{**profil.__dict__, "dosyalar": (("dosyalar/ayar.conf", str(hedef)),)}
    )
    plan = plan_olustur(
        profil, secili_gruplar=[], sorgulayici=sahte_sorgulayici(), onkosul_kontrol=False
    )
    assert plan.dosyalar[0].ayni is True
    assert plan.degisecek_dosyalar == ()


def test_adim_listesi_dogru_sirada(profil_dizini, sahte_sorgulayici):
    plan = plan_olustur(
        _profil(profil_dizini),
        secili_gruplar=[],
        sorgulayici=sahte_sorgulayici(),
        onkosul_kontrol=False,
    )
    turler = [a.tur for a in plan.adimlar()]
    assert turler.index(AdimTuru.BETIK_ONCE) < turler.index(AdimTuru.PAKET)
    assert turler.index(AdimTuru.PAKET) < turler.index(AdimTuru.BETIK_SONRA)


def test_her_sey_kuruluysa_plan_bos(profil_dizini, sahte_sorgulayici, tmp_path):
    profil = _profil(profil_dizini)
    profil = profil.__class__(
        **{
            **profil.__dict__,
            "dosyalar": (),
            "betikler_once": (),
            "betikler_sonra": (),
            "depo_bilesenleri": (),
        }
    )
    plan = plan_olustur(
        profil,
        secili_gruplar=[],
        sorgulayici=sahte_sorgulayici(kurulu=["paket-a", "paket-b"]),
        onkosul_kontrol=False,
    )
    assert plan.bos is True


def test_eksik_betik_uyari_uretir(profil_dizini, sahte_sorgulayici):
    (profil_dizini / "deneme" / "betikler" / "00-once.sh").unlink()
    plan = plan_olustur(
        _profil(profil_dizini),
        secili_gruplar=[],
        sorgulayici=sahte_sorgulayici(),
        onkosul_kontrol=False,
    )
    assert any("00-once.sh" in u for u in plan.uyarilar)
