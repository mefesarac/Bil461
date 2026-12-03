"""APT ve dpkg entegrasyonu.

Sorumluluklar:
* Eksik depo bileşenlerini (``contrib``, ``non-free`` vb.) yedek alarak ve
  idempotent biçimde açma (hem klasik ``.list`` hem deb822 ``.sources``).
* Yarıda kalmış dpkg işlemlerini algılayıp ``dpkg --configure -a`` ile
  kurtarma (kalıcılık ve tutarlılık).
* ``apt-get update`` ve ``apt-get install`` alt süreçlerini
  ``APT::Status-Fd`` dosya tanımlayıcısıyla çalıştırıp gerçek zamanlı
  ilerleme yüzdesi ve paket iletisi üretme.
"""

from __future__ import annotations

import os
import selectors
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from .yedekleme import YedekYoneticisi

GUVENLI_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class AptHatasi(Exception):
    """APT veya dpkg işlemi başarısız oldu."""


def _apt_cevre() -> dict[str, str]:
    return {
        "PATH": GUVENLI_PATH,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
        "APT_LISTCHANGES_FRONTEND": "none",
        "NEEDRESTART_MODE": "a",
    }


def status_fd_satir_coz(satir: str) -> tuple[float, str] | None:
    """``APT::Status-Fd`` çıktısındaki tek satırı ``(yuzde, aciklama)``ya çevirir.

    APT biçimi: ``<durum>:<paket>:<yuzde>:<aciklama>``
    Örnek: ``pmstatus:openjdk-21-jre:42.5000:Unpacking openjdk-21-jre``
    """
    parcalar = satir.strip().split(":", 3)
    if len(parcalar) < 4:
        return None
    tur, paket, yuzde_metin, aciklama = parcalar
    if tur not in ("pmstatus", "dlstatus", "pmerror", "pmconffile"):
        return None
    try:
        yuzde = max(0.0, min(100.0, float(yuzde_metin)))
    except ValueError:
        return None
    ileti = aciklama.strip() or paket.strip()
    return yuzde, ileti


def degismeyen_paket_iletisini_duzelt(ileti: str, degismeyenler: set[str]) -> str:
    """Değişmeyen bir paket için APT'nin yazdığı ``Installed X`` iletisini düzeltir.

    APT, yalnızca dpkg tetikleyicisi çalıştırılan (zaten kurulu, bu işlemde
    kurulmayan ya da kaldırılmayan) paketler için de ``Installed X (mimari)``
    yazar. Bu, kullanıcıya paket yeniden kuruluyormuş gibi görünür; bu tür
    satırlar ``Yapılandırıldı: X`` olarak gösterilir.
    """
    if not ileti.startswith("Installed "):
        return ileti
    parcalar = ileti.split()
    if len(parcalar) < 2:
        return ileti
    ad = _yalin_ad(parcalar[1])
    if ad in degismeyenler:
        return f"Yapılandırıldı: {ad}"
    return ileti


def _dosya_atomik_yaz(yol: Path, icerik: str) -> None:
    fd, gecici_ad = tempfile.mkstemp(
        prefix=f".{yol.name}.", suffix=".pok-tmp", dir=str(yol.parent)
    )
    gecici = Path(gecici_ad)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as dosya:
            dosya.write(icerik)
            dosya.flush()
            os.fsync(dosya.fileno())
        os.chmod(gecici, 0o644)
        os.replace(gecici, yol)
    except Exception:
        gecici.unlink(missing_ok=True)
        raise


def _depo_dosyalarini_bul(
    sources_list: Path, sources_dir: Path
) -> list[Path]:
    dosyalar: list[Path] = []
    if sources_list.is_file():
        dosyalar.append(sources_list)
    if sources_dir.is_dir():
        dosyalar.extend(sorted(sources_dir.glob("*.list")))
        dosyalar.extend(sorted(sources_dir.glob("*.sources")))
    return dosyalar


def _bilesen_zaten_acik_mi(bilesen: str, dosyalar: list[Path]) -> bool:
    for yol in dosyalar:
        try:
            metin = yol.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for satir in metin.splitlines():
            temiz = satir.strip()
            if not temiz or temiz.startswith("#"):
                continue
            if temiz.startswith(("deb ", "deb-src ")):
                parcalar = temiz.split()
                if bilesen in parcalar[3:]:
                    return True
            elif temiz.lower().startswith("components:"):
                bilesenler = temiz.split(":", 1)[1].split()
                if bilesen in bilesenler:
                    return True
    return False


def depo_bileseni_ac(
    bilesen: str,
    yedekleyici: YedekYoneticisi,
    sources_list: Path = Path("/etc/apt/sources.list"),
    sources_dir: Path = Path("/etc/apt/sources.list.d"),
    deneme: bool = False,
) -> tuple[str, str]:
    """Eksik APT depo bileşenini (örn. ``contrib``, ``non-free``) açar."""
    if not bilesen or any(c.isspace() for c in bilesen):
        raise AptHatasi(f"Geçersiz depo bileşeni adı: '{bilesen}'")

    dosyalar = _depo_dosyalarini_bul(sources_list, sources_dir)
    if not dosyalar:
        raise AptHatasi("APT depo yapılandırma dosyası bulunamadı")

    if _bilesen_zaten_acik_mi(bilesen, dosyalar):
        return "atlandi", "bileşen zaten açık"

    if deneme:
        return "atlandi", "deneme kipi"

    degisen_dosya: Path | None = None
    for yol in dosyalar:
        try:
            eski_metin = yol.read_text(encoding="utf-8")
        except OSError:
            continue

        yeni_satirlar: list[str] = []
        degisti = False
        for satir in eski_metin.splitlines():
            temiz = satir.strip()
            if temiz.startswith("deb ") and not temiz.startswith("#"):
                parcalar = temiz.split()
                if len(parcalar) >= 4 and bilesen not in parcalar[3:]:
                    satir = satir.rstrip() + f" {bilesen}"
                    degisti = True
            elif temiz.lower().startswith("components:"):
                anahtar, deger = satir.split(":", 1)
                mevcut = deger.split()
                if mevcut and bilesen not in mevcut:
                    satir = f"{anahtar}: {' '.join([*mevcut, bilesen])}"
                    degisti = True
            yeni_satirlar.append(satir)

        if degisti:
            yedekleyici.dosya_yedekle(yol)
            son_satir_sonu = "\n" if eski_metin.endswith("\n") else ""
            _dosya_atomik_yaz(yol, "\n".join(yeni_satirlar) + son_satir_sonu)
            degisen_dosya = yol
            break

    if degisen_dosya is None:
        raise AptHatasi(f"'{bilesen}' bileşeni eklenecek uygun depo satırı bulunamadı")

    return "basarili", f"{degisen_dosya} güncellendi"


def dpkg_kurtarma_gerekli_mi(
    updates_dizini: Path = Path("/var/lib/dpkg/updates"),
) -> bool:
    """``/var/lib/dpkg/updates`` içinde yarım kalmış günlük dosyası var mı?"""
    if not updates_dizini.is_dir():
        return False
    try:
        return any(p.name.isdigit() for p in updates_dizini.iterdir())
    except OSError:
        return False


def _basit_komut_calistir(
    komut: list[str],
    satir_cb: Callable[[str, str], None] | None = None,
    zaman_asimi: float = 600.0,
) -> int:
    try:
        surec = subprocess.Popen(
            komut,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=_apt_cevre(),
        )
    except OSError as hata:
        raise AptHatasi(f"Komut başlatılamadı ({komut[0]}): {hata}") from hata

    assert surec.stdout is not None and surec.stderr is not None
    secici = selectors.DefaultSelector()
    secici.register(surec.stdout, selectors.EVENT_READ, data="stdout")
    secici.register(surec.stderr, selectors.EVENT_READ, data="stderr")
    try:
        while secici.get_map():
            olaylar = secici.select(timeout=1.0)
            if not olaylar and surec.poll() is not None:
                break
            for anahtar, _maske in olaylar:
                dosya = anahtar.fileobj
                satir = dosya.readline()
                if not satir:
                    secici.unregister(dosya)
                    continue
                temiz = satir.rstrip("\r\n")
                if satir_cb and temiz:
                    satir_cb(anahtar.data, temiz)
        return surec.wait(timeout=zaman_asimi)
    except subprocess.TimeoutExpired as hata:
        surec.kill()
        surec.wait()
        raise AptHatasi(f"Komut zaman aşımına uğradı: {' '.join(komut)}") from hata
    finally:
        secici.close()
        surec.stdout.close()
        surec.stderr.close()


def dpkg_kurtar(
    satir_cb: Callable[[str, str], None] | None = None,
    deneme: bool = False,
) -> bool:
    """Yarım kalmış dpkg kurulumlarını ``dpkg --configure -a`` ile onarır."""
    if deneme:
        if satir_cb:
            satir_cb("yardimci", "[deneme] dpkg --configure -a çalıştırılmadı")
        return True
    kod = _basit_komut_calistir(["dpkg", "--configure", "-a"], satir_cb=satir_cb)
    if kod != 0:
        raise AptHatasi(f"dpkg kurtarma başarısız oldu (çıkış kodu: {kod})")
    return True


def apt_guncelle(
    satir_cb: Callable[[str, str], None] | None = None,
    deneme: bool = False,
) -> bool:
    """Paket listelerini ``apt-get update`` ile tazeler."""
    if deneme:
        if satir_cb:
            satir_cb("yardimci", "[deneme] apt-get update çalıştırılmadı")
        return True
    kod = _basit_komut_calistir(
        ["apt-get", "update", "-o", "Acquire::Retries=2"],
        satir_cb=satir_cb,
    )
    if kod != 0:
        raise AptHatasi(f"Paket listesi güncellenemedi (apt-get update, kod={kod})")
    return True


def kurulu_paket_kumesi() -> set[str]:
    """Şu anda kurulu paketlerin adları (``dpkg-query``).

    Kurulumdan önce ve sonra alınan iki küme arasındaki fark, o oturumda
    bağımlılıklarla birlikte sisteme gelen paketleri verir (G-17).
    Adlar dpkg'nin kullandığı biçimdedir (gerekirse ``ad:mimari``).
    """
    try:
        sonuc = subprocess.run(
            ["dpkg-query", "-W", "-f", "${binary:Package}\t${db:Status-Status}\n"],
            capture_output=True,
            text=True,
            env=_apt_cevre(),
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as hata:
        raise AptHatasi(f"Kurulu paketler okunamadı: {hata}") from hata
    if sonuc.returncode != 0:
        raise AptHatasi(f"Kurulu paketler okunamadı (dpkg-query, kod={sonuc.returncode})")
    kume = set()
    for satir in sonuc.stdout.splitlines():
        ad, _sekme, durum = satir.partition("\t")
        if durum.strip() == "installed" and ad:
            kume.add(ad.strip())
    return kume


def _yalin_ad(ad: str) -> str:
    return ad.split(":", 1)[0]


def _apt_status_ile_calistir(
    komut: list[str],
    yaz_fd: int,
    oku_fd: int,
    ilerleme_cb: Callable[[float, str], None] | None,
    satir_cb: Callable[[str, str], None] | None,
    zaman_asimi: float,
    islem_adi: str,
    degismeyenler: set[str] | None = None,
) -> None:
    """``APT::Status-Fd`` ile çalışan bir apt-get sürecini yürütür.

    ``degismeyenler``: bu işlemde kurulmayacak/kaldırılmayacak paketlerin
    yalın adları; bunlar için gelen ``Installed X`` iletileri düzeltilir.
    """
    try:
        surec = subprocess.Popen(
            komut,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            pass_fds=(yaz_fd,),
            env=_apt_cevre(),
        )
    except OSError as hata:
        os.close(oku_fd)
        os.close(yaz_fd)
        raise AptHatasi(f"apt-get başlatılamadı: {hata}") from hata

    # Yazma ucu artık sadece alt süreçte açık kalmalı
    os.close(yaz_fd)
    durum_dosyasi = os.fdopen(oku_fd, "r", encoding="utf-8", errors="replace", buffering=1)

    assert surec.stdout is not None and surec.stderr is not None
    secici = selectors.DefaultSelector()
    secici.register(durum_dosyasi, selectors.EVENT_READ, data="status")
    secici.register(surec.stdout, selectors.EVENT_READ, data="stdout")
    secici.register(surec.stderr, selectors.EVENT_READ, data="stderr")

    son_hata = ""
    try:
        while secici.get_map():
            olaylar = secici.select(timeout=1.0)
            if not olaylar and surec.poll() is not None:
                break
            for anahtar, _maske in olaylar:
                akis = anahtar.data
                dosya = anahtar.fileobj
                satir = dosya.readline()
                if not satir:
                    secici.unregister(dosya)
                    continue
                temiz = satir.rstrip("\r\n")
                if akis == "status":
                    cozulen = status_fd_satir_coz(temiz)
                    if cozulen and ilerleme_cb:
                        ileti = cozulen[1]
                        if degismeyenler:
                            ileti = degismeyen_paket_iletisini_duzelt(ileti, degismeyenler)
                        ilerleme_cb(cozulen[0], ileti)
                else:
                    if akis == "stderr" and temiz:
                        son_hata = temiz
                    if satir_cb and temiz:
                        satir_cb(akis, temiz)

        kod = surec.wait(timeout=zaman_asimi)
    except subprocess.TimeoutExpired as hata:
        surec.kill()
        surec.wait()
        raise AptHatasi(f"{islem_adi} zaman aşımına uğradı") from hata
    finally:
        secici.close()
        durum_dosyasi.close()
        surec.stdout.close()
        surec.stderr.close()

    if kod != 0:
        ayrinti = f" ({son_hata})" if son_hata else ""
        raise AptHatasi(f"{islem_adi} başarısız oldu (apt-get, kod={kod}){ayrinti}")


def paketleri_kur(
    paketler: list[str],
    ilerleme_cb: Callable[[float, str], None] | None = None,
    satir_cb: Callable[[str, str], None] | None = None,
    deneme: bool = False,
    zaman_asimi: float = 3600.0,
) -> tuple[str, str]:
    """Verilen paketleri ``apt-get install`` + ``Status-Fd`` ile kurar."""
    if not paketler:
        return "atlandi", "kurulacak paket yok"

    if deneme:
        if satir_cb:
            satir_cb(
                "yardimci",
                f"[deneme] Kurulacak paketler: {', '.join(paketler)}",
            )
        # apt-get --simulate sistemi değiştirmez ve root gerektirmez
        try:
            _basit_komut_calistir(
                ["apt-get", "install", "--simulate", "--", *paketler],
                satir_cb=satir_cb,
                zaman_asimi=60.0,
            )
        except AptHatasi:
            pass
        return "atlandi", "deneme kipi"

    # Zaten kurulu paketler bu işlemde kurulmaz; yalnızca tetikleyicileri
    # çalışabilir. Liste okunamazsa ileti düzeltmesi yapılmaz, kurulum sürer.
    try:
        degismeyenler: set[str] | None = {
            _yalin_ad(a) for a in kurulu_paket_kumesi()
        } - {_yalin_ad(p) for p in paketler}
    except AptHatasi:
        degismeyenler = None

    oku_fd, yaz_fd = os.pipe()
    komut = [
        "apt-get",
        "install",
        "-y",
        "-o",
        "Dpkg::Options::=--force-confdef",
        "-o",
        "Dpkg::Options::=--force-confold",
        "-o",
        f"APT::Status-Fd={yaz_fd}",
        "--",
        *paketler,
    ]
    _apt_status_ile_calistir(
        komut, yaz_fd, oku_fd, ilerleme_cb, satir_cb, zaman_asimi, "Paket kurulumu",
        degismeyenler=degismeyenler,
    )
    return "basarili", ""


def kaldirma_benzetimi(paketler: list[str]) -> set[str]:
    """``apt-get remove --simulate`` ile gerçekte kaldırılacak paketleri bulur.

    Root gerektirmez ve sistemi değiştirmez.
    """
    satirlar: list[str] = []
    kod = _basit_komut_calistir(
        ["apt-get", "remove", "--simulate", "--", *paketler],
        satir_cb=lambda akis, s: satirlar.append(s) if akis == "stdout" else None,
        zaman_asimi=120.0,
    )
    if kod != 0:
        raise AptHatasi(f"Kaldırma benzetimi başarısız oldu (apt-get, kod={kod})")
    kaldirilacak = set()
    for satir in satirlar:
        if satir.startswith("Remv "):
            parcalar = satir.split()
            if len(parcalar) >= 2:
                kaldirilacak.add(_yalin_ad(parcalar[1]))
    return kaldirilacak


def paketleri_kaldir(
    paketler: list[str],
    ilerleme_cb: Callable[[float, str], None] | None = None,
    satir_cb: Callable[[str, str], None] | None = None,
    deneme: bool = False,
    zaman_asimi: float = 3600.0,
) -> tuple[str, str]:
    """Bir oturumun kurduğu paketleri kaldırır (G-17).

    Önce benzetim yapılır: kaldırma, listede olmayan bir paketi de
    götürecekse (ör. kurulumdan sonra bu paketlere bağımlı başka bir
    program kurulduysa) hiçbir şey kaldırılmaz ve hata verilir. Böylece
    geri alma, oturumun kurmadığı bir şeye dokunmaz.
    """
    if not paketler:
        return "atlandi", "kaldırılacak paket yok"

    hala_kurulu = kurulu_paket_kumesi()
    hala_kurulu_yalin = {_yalin_ad(a) for a in hala_kurulu}
    hedef = [p for p in paketler if p in hala_kurulu or _yalin_ad(p) in hala_kurulu_yalin]
    if not hedef:
        return "atlandi", "paketler zaten kaldırılmış"

    beklenen = {_yalin_ad(p) for p in hedef}
    fazladan = kaldirma_benzetimi(hedef) - beklenen
    if fazladan:
        raise AptHatasi(
            "Paketler kaldırılırsa bu oturumda kurulmamış paketler de kaldırılacak: "
            + ", ".join(sorted(fazladan))
            + ". Geri alma durduruldu; hiçbir paket kaldırılmadı."
        )

    if deneme:
        if satir_cb:
            satir_cb("yardimci", f"[deneme] Kaldırılacak paketler: {', '.join(hedef)}")
        return "atlandi", "deneme kipi"

    oku_fd, yaz_fd = os.pipe()
    komut = [
        "apt-get",
        "remove",
        "-y",
        "-o",
        f"APT::Status-Fd={yaz_fd}",
        "--",
        *hedef,
    ]
    _apt_status_ile_calistir(
        komut, yaz_fd, oku_fd, ilerleme_cb, satir_cb, zaman_asimi, "Paket kaldırma",
        degismeyenler=hala_kurulu_yalin - beklenen,
    )
    atlanan = len(paketler) - len(hedef)
    ileti = f"{len(hedef)} paket kaldırıldı"
    if atlanan:
        ileti += f" ({atlanan} paket zaten yoktu)"
    return "basarili", ileti
