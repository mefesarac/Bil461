"""Oturum kaydı ve geri alma (G-17).

Testler sistem paketlerine dokunmaz: dosyalar geçici dizine kopyalanır,
paket işlemleri sahte işlevlerle değiştirilir.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from pardus_ortam_kurucu import cli
from pardus_ortam_kurucu.cekirdek.olaylar import satir_coz
from pardus_ortam_kurucu.cekirdek.oturumlar import (
    DosyaKaydi,
    OturumKaydi,
    kayit_oku,
    kayit_yaz,
    oturumlari_listele,
)
from pardus_ortam_kurucu.yardimci import apt_yonetici, yurutucu
from pardus_ortam_kurucu.yardimci.yedekleme import dosya_geri_yukle
from pardus_ortam_kurucu.yardimci.yurutucu import KurulumYurutucu, YardimciIstegi


@pytest.fixture
def ortam(tmp_path: Path):
    """Bir dosyası yeni, bir dosyası var olan hedefe yazılan küçük profil."""
    kok = tmp_path / "profiller"
    dizin = kok / "geri"
    (dizin / "dosyalar").mkdir(parents=True)
    (dizin / "dosyalar" / "yeni.conf").write_text("yeni\n", encoding="utf-8")
    (dizin / "dosyalar" / "var.conf").write_text("profilin\n", encoding="utf-8")
    hedef = tmp_path / "etc"
    hedef.mkdir()
    (hedef / "var.conf").write_text("eski\n", encoding="utf-8")
    (dizin / "profil.yaml").write_text(
        f"""
kimlik: geri
ad: Geri Alma Profili
aciklama: test
paketler:
  zorunlu: [paket-a]
dosyalar:
  - kaynak: dosyalar/yeni.conf
    hedef: {hedef}/yeni.conf
  - kaynak: dosyalar/var.conf
    hedef: {hedef}/var.conf
""",
        encoding="utf-8",
    )
    return {"kok": kok, "hedef": hedef, "tmp": tmp_path}


def _istek(ortam, sorgulayici, **ek) -> YardimciIstegi:
    tmp = ortam["tmp"]
    return YardimciIstegi(
        profil_kimlik="geri",
        profil_dizinleri=[ortam["kok"]],
        kok_zorunlu=False,
        gunluk_dizini=tmp / "gunluk",
        yedek_dizini=tmp / "yedek",
        kilit_dosyasi=tmp / "pok.lock",
        oturum_dizini=tmp / "oturumlar",
        onkosul_kontrol=False,
        sorgulayici=sorgulayici,
        **ek,
    )


def _olaylar(cikis: io.StringIO):
    return [satir_coz(s) for s in cikis.getvalue().splitlines() if s.strip()]


@pytest.fixture
def sahte_apt(monkeypatch):
    """apt-get yerine kurulu paket kümesini değiştiren sahte işlevler."""
    kurulu = {"temel-sistem"}
    kaldirilan: list[list[str]] = []

    def kur(paketler, **_k):
        kurulu.update(paketler)
        kurulu.add("bagimlilik-1")
        return "basarili", ""

    def kaldir(paketler, deneme=False, **_k):
        if not deneme:
            kaldirilan.append(list(paketler))
            kurulu.difference_update(paketler)
        return ("atlandi", "deneme kipi") if deneme else ("basarili", "")

    monkeypatch.setattr(yurutucu, "kurulu_paket_kumesi", lambda: set(kurulu))
    monkeypatch.setattr(yurutucu, "paketleri_kur", kur)
    monkeypatch.setattr(yurutucu, "paketleri_kaldir", kaldir)
    monkeypatch.setattr(yurutucu, "apt_guncelle", lambda **_k: True)
    monkeypatch.setattr(yurutucu, "apt_kilidini_bekle", lambda **_k: None)
    monkeypatch.setattr(yurutucu, "dpkg_kurtarma_gerekli_mi", lambda: False)
    return {"kurulu": kurulu, "kaldirilan": kaldirilan}


def test_kurulum_kaydi_ve_geri_alma(ortam, sahte_sorgulayici, sahte_apt):
    hedef = ortam["hedef"]

    # 1) Kurulum: oturum kaydı oluşur
    cikis = io.StringIO()
    assert KurulumYurutucu(_istek(ortam, sahte_sorgulayici()), cikis=cikis).calistir() == 0
    son = _olaylar(cikis)[-1]
    assert son.tur == "bitti" and son.durum == "basarili"
    oturum = son.veri["oturum"]

    kayit = kayit_oku(oturum, ortam["tmp"] / "oturumlar")
    assert kayit.durum == "basarili"
    # Profilde yazan paket ve onunla gelen bağımlılık kayda geçti
    assert kayit.kurulan_paketler == ["bagimlilik-1", "paket-a"]
    hedefler = {d.hedef: d for d in kayit.dosyalar}
    assert hedefler[str(hedef / "yeni.conf")].yedek is None
    assert hedefler[str(hedef / "var.conf")].yedek is not None
    assert (hedef / "var.conf").read_text() == "profilin\n"
    assert kayit.geri_alinabilir

    # 2) Deneme kipinde geri alma: hiçbir şey değişmez
    cikis = io.StringIO()
    istek = _istek(ortam, sahte_sorgulayici(), geri_alinacak_oturum=oturum, deneme=True)
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 0
    assert (hedef / "yeni.conf").exists()
    assert sahte_apt["kaldirilan"] == []
    assert kayit_oku(oturum, ortam["tmp"] / "oturumlar").geri_alindi is None

    # 3) Gerçek geri alma
    cikis = io.StringIO()
    istek = _istek(ortam, sahte_sorgulayici(), geri_alinacak_oturum=oturum)
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 0
    assert not (hedef / "yeni.conf").exists()
    assert (hedef / "var.conf").read_text() == "eski\n"
    assert sahte_apt["kaldirilan"] == [["bagimlilik-1", "paket-a"]]
    assert kayit_oku(oturum, ortam["tmp"] / "oturumlar").geri_alindi

    # 4) İkinci kez geri alınamaz
    cikis = io.StringIO()
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 1
    assert "zaten geri alınmış" in _olaylar(cikis)[-1].ileti


def test_elle_degistirilen_dosyaya_dokunulmaz(ortam, sahte_sorgulayici, sahte_apt):
    cikis = io.StringIO()
    KurulumYurutucu(_istek(ortam, sahte_sorgulayici()), cikis=cikis).calistir()
    oturum = _olaylar(cikis)[-1].veri["oturum"]
    (ortam["hedef"] / "yeni.conf").write_text("kullanıcı düzenledi\n", encoding="utf-8")

    cikis = io.StringIO()
    istek = _istek(ortam, sahte_sorgulayici(), geri_alinacak_oturum=oturum)
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 0
    assert (ortam["hedef"] / "yeni.conf").read_text() == "kullanıcı düzenledi\n"
    bitenler = {o.kimlik: o for o in _olaylar(cikis) if o.tur == "adim_bitti"}
    adim = bitenler[f"geri:dosya:{ortam['hedef'] / 'yeni.conf'}"]
    assert adim.durum == "atlandi" and "değiştirilmiş" in adim.ileti


def test_deneme_kurulumu_kayit_birakmaz(ortam, sahte_sorgulayici, sahte_apt):
    cikis = io.StringIO()
    istek = _istek(ortam, sahte_sorgulayici(), deneme=True)
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 0
    assert oturumlari_listele(ortam["tmp"] / "oturumlar") == []


def test_gecersiz_oturum_kimligi(ortam, sahte_sorgulayici):
    cikis = io.StringIO()
    istek = _istek(ortam, sahte_sorgulayici(), geri_alinacak_oturum="../../etc/passwd")
    assert KurulumYurutucu(istek, cikis=cikis).calistir() == 1
    assert "Geçersiz oturum" in _olaylar(cikis)[-1].ileti


def test_yedek_disindaki_dosya_geri_yuklenmez(tmp_path: Path):
    from pardus_ortam_kurucu.cekirdek.dosya_araclari import sha256
    from pardus_ortam_kurucu.yardimci.yedekleme import YedeklemeHatasi

    hedef = tmp_path / "hedef.conf"
    hedef.write_text("x\n", encoding="utf-8")
    sahte_yedek = tmp_path / "baska" / "yedek.conf"
    sahte_yedek.parent.mkdir()
    sahte_yedek.write_text("y\n", encoding="utf-8")
    with pytest.raises(YedeklemeHatasi, match="dışında"):
        dosya_geri_yukle(hedef, sahte_yedek, sha256(hedef), yedek_koku=tmp_path / "yedek")


def test_kayit_listeleme_ve_adimlar(tmp_path: Path):
    for oturum in ("2026-12-01-100000-ofis", "2026-12-02-100000-hastane"):
        kayit_yaz(
            OturumKaydi(
                oturum=oturum, profil=oturum.split("-")[-1], profil_adi="P",
                zaman="2026-12-01T10:00:00", durum="basarili",
                kurulan_paketler=["a"],
                dosyalar=[DosyaKaydi("/etc/x", None, "0" * 64)],
            ),
            tmp_path,
        )
    (tmp_path / "bozuk.json").write_text("{", encoding="utf-8")
    kayitlar = oturumlari_listele(tmp_path)
    assert [k.oturum for k in kayitlar] == [
        "2026-12-02-100000-hastane", "2026-12-01-100000-ofis",
    ]
    adimlar = kayitlar[0].geri_alma_adimlari()
    assert [a.kimlik for a in adimlar] == ["geri:paketler", "geri:dosya:/etc/x"]


def test_paket_kaldirma_baska_paketi_goturmez(monkeypatch):
    """Benzetim fazladan paket kaldıracağını gösterirse hiçbir şey kaldırılmaz."""
    monkeypatch.setattr(apt_yonetici, "kurulu_paket_kumesi", lambda: {"a", "b", "sonradan"})
    monkeypatch.setattr(apt_yonetici, "kaldirma_benzetimi", lambda p: {"a", "b", "sonradan"})
    with pytest.raises(apt_yonetici.AptHatasi, match="sonradan"):
        apt_yonetici.paketleri_kaldir(["a", "b"])


def test_cli_gecmis_ve_benzetimli_geri_alma(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setenv("POK_OTURUM_DIZINI", str(tmp_path))
    monkeypatch.setenv("POK_SAHTE_GECIKME", "0")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("LANGUAGE", "tr")
    kayit_yaz(
        OturumKaydi(
            oturum="2026-12-02-100000-hastane", profil="hastane", profil_adi="Hastane",
            zaman="2026-12-02T10:00:00", durum="basarili", kurulan_paketler=["pcscd"],
            betikler=["10-pcscd-etkinlestir.sh"],
        ),
        tmp_path,
    )
    assert cli.main(["--gecmis"]) == 0
    assert "2026-12-02-100000-hastane" in capsys.readouterr().out

    kod = cli.main(["--geri-al", "2026-12-02-100000-hastane", "--evet", "--sahte-yardimci"])
    cikti = capsys.readouterr().out
    assert kod == 0
    assert "pcscd" in cikti
    assert "otomatik geri alınmaz" in cikti
    assert cli.main(["--geri-al", "olmayan"]) == 2


def test_eksik_hedef_dizini_0755_olusturulur(tmp_path: Path):
    import os
    import stat

    from pardus_ortam_kurucu.yardimci.yedekleme import YedekYoneticisi

    kaynak = tmp_path / "k.conf"
    kaynak.write_text("a\n", encoding="utf-8")
    hedef = tmp_path / "yeni" / "alt" / "a.conf"
    eski = os.umask(0o002)
    try:
        YedekYoneticisi("x", kok_dizin=tmp_path / "yedek").dosya_kopyala(kaynak, hedef)
    finally:
        os.umask(eski)
    for dizin in (tmp_path / "yeni", tmp_path / "yeni" / "alt"):
        assert stat.S_IMODE(dizin.stat().st_mode) == 0o755
