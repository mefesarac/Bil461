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
                        ilerleme_cb(cozulen[0], cozulen[1])
                else:
                    if akis == "stderr" and temiz:
                        son_hata = temiz
                    if satir_cb and temiz:
                        satir_cb(akis, temiz)

        kod = surec.wait(timeout=zaman_asimi)
    except subprocess.TimeoutExpired as hata:
        surec.kill()
        surec.wait()
        raise AptHatasi("Paket kurulumu zaman aşımına uğradı") from hata
    finally:
        secici.close()
        durum_dosyasi.close()
        surec.stdout.close()
        surec.stderr.close()

    if kod != 0:
        ayrinti = f" ({son_hata})" if son_hata else ""
        raise AptHatasi(f"Paket kurulumu başarısız oldu (apt-get, kod={kod}){ayrinti}")

    return "basarili", ""
