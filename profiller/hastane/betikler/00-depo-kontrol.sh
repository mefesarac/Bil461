#!/bin/sh
# Kurulum öncesi: paket deposuna ulaşılıyor mu, paket veritabanı sağlam mı?
#
# Yetkili yardımcı tarafından root olarak, paket kurulumundan ÖNCE çalışır.
# Tekrar çalıştırılmaya uygundur: sorun yoksa hiçbir şeyi değiştirmez.
set -eu

# 1) Depo sunucusunun adı çözülebiliyor mu? (ağ yoksa erken ve anlaşılır dur)
if ! getent hosts depo.pardus.org.tr >/dev/null 2>&1 &&
   ! getent hosts deb.debian.org >/dev/null 2>&1; then
    echo "Paket deposuna ulaşılamıyor; ağ bağlantısını denetleyin" >&2
    exit 1
fi
echo "depo sunucusuna ulaşılıyor"

# 2) Daha önce yarıda kalmış bir kurulum var mı?
#    Elektrik ya da ağ kesilip dpkg yarıda kaldıysa "dpkg --audit" yarım
#    paketleri listeler. Bu durumda yeni paket kurmadan önce dpkg'nin
#    kendi kurtarma adımını çalıştırıyoruz (raporda "kalıcılık ve tutarlılık").
if [ -n "$(dpkg --audit 2>/dev/null || true)" ]; then
    echo "yarım kalmış paket kurulumu bulundu, tamamlanıyor (dpkg --configure -a)"
    dpkg --configure -a
fi
echo "paket veritabanı sağlam"
