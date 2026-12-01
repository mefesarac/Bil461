"""Profil dosyalarını komut satırından denetleme.

Kullanım (proje klasöründen)::

    python3 -m pardus_ortam_kurucu.dogrula profiller/*/profil.yaml

Asıl kod ``cekirdek/dogrulayici.py`` içinde; bu dosya yalnızca komut
satırı giriş noktası. Ayrı bir dosya olmasının sebebi şu: ``cekirdek``
paketi yüklenirken doğrulayıcı zaten içe aktarılıyor, onu bir de
``python3 -m`` ile doğrudan çalıştırmak Python'un "modül iki kez
yüklendi" uyarısı vermesine yol açıyordu.
"""

import sys

from .cekirdek.dogrulayici import main

if __name__ == "__main__":
    sys.exit(main())
