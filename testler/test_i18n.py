"""Çeviri altyapısı (G-18)."""

from __future__ import annotations

from pardus_ortam_kurucu import i18n


def test_turkce_kaynak_dizeleri_degismez():
    i18n.cevirileri_baslat("tr")
    assert i18n._("Onayla ve kur") == "Onayla ve kur"


def test_ingilizce_ceviri_bulunur():
    i18n.cevirileri_baslat("en")
    assert i18n._("Onayla ve kur") == "Confirm and install"
    assert i18n._("Özet") == "Summary"


def test_cevirisi_olmayan_dize_turkce_kalir():
    i18n.cevirileri_baslat("en")
    assert i18n._("Çevirisi olmayan dize") == "Çevirisi olmayan dize"


def test_cogul_bicim():
    i18n.cevirileri_baslat("en")
    assert "package will" in i18n.ngettext(
        "{0} paket kurulacak", "{0} paket kurulacak", 1
    )
    assert "packages will" in i18n.ngettext(
        "{0} paket kurulacak", "{0} paket kurulacak", 3
    )


def test_bilinmeyen_dil_turkceye_duser():
    i18n.cevirileri_baslat("de")
    assert i18n._("Onayla ve kur") == "Onayla ve kur"


def test_derlenmis_diller_listelenir():
    diller = i18n.kullanilabilir_diller()
    assert {"tr", "en"} <= set(diller)


def test_N_isaretlemesi_dizeyi_degistirmez():
    assert i18n.N_("Kurulum sürüyor") == "Kurulum sürüyor"
