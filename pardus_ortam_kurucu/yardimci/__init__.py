"""Yetkili yardımcı süreç (pkexec) ve sistem işlem modülleri.

Bu paket yalnızca yetkili yardımcı süreç tarafından kullanılır:
* ``guvenlik``     – root sahipliği, izin ve yol doğrulaması
* ``kilit``        – uygulama örneği kilidi ve APT/dpkg kilit algılama
* ``gunluk``       – kalıcı kurulum günlüğü (/var/log/pardus-ortam-kurucu)
* ``yedekleme``    – atomik ve yedekli yapılandırma dosyası kopyalama
* ``betik``        – kabuk enjeksiyonu olmadan alt süreç betik yürütme
* ``apt_yonetici`` – depo bileşeni açma, dpkg kurtarma, APT Status-Fd kurulumu
* ``yurutucu``     – olay protokolü ile adım adım kurulum orkestrasyonu
"""

from .apt_yonetici import AptHatasi
from .betik import BetikHatasi
from .gunluk import KurulumGunlugu
from .guvenlik import GuvenlikHatasi
from .kilit import KilitHatasi, UygulamaKilidi
from .yedekleme import YedeklemeHatasi, YedekYoneticisi
from .yurutucu import KurulumYurutucu, YardimciIstegi, main

__all__ = [
    "AptHatasi",
    "BetikHatasi",
    "GuvenlikHatasi",
    "KilitHatasi",
    "KurulumGunlugu",
    "KurulumYurutucu",
    "UygulamaKilidi",
    "YardimciIstegi",
    "YedekYoneticisi",
    "YedeklemeHatasi",
    "main",
]
