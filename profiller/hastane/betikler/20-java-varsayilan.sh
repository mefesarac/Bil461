#!/bin/sh
# Kurulum sonrası: sistemin varsayılan Java'sını OpenJDK 21 yap (G-19).
#
# Yetkili yardımcı tarafından root olarak, paket kurulumundan SONRA çalışır.
# "Eski Java" grubu (Java 8 / 11) seçildiğinde bu paketler "java" komutunu
# kendilerine yönlendirebilir. Güvenlik güncellemesi alan Java 21 varsayılan
# kalmalı; eski HBYS istemcileri kendi Java yollarıyla
# (/usr/lib/jvm/<sürüm>/bin/java) başlatılmalı.
#
# Bilgi işlem varsayılanı elle (update-alternatives --config java) başka bir
# sürüme ayarladıysa o seçime dokunulmaz. Tekrar çalıştırılmaya uygundur.
set -eu

if ! command -v update-alternatives >/dev/null 2>&1; then
    echo "update-alternatives yok, atlanıyor"
    exit 0
fi

java21=""
for aday in /usr/lib/jvm/java-21-openjdk-*/bin/java; do
    if [ -x "$aday" ]; then
        java21="$aday"
        break
    fi
done
if [ -z "$java21" ]; then
    echo "OpenJDK 21 bulunamadı, atlanıyor"
    exit 0
fi

bilgi=$(update-alternatives --query java 2>/dev/null || true)
kip=$(printf '%s\n' "$bilgi" | sed -n 's/^Status: //p')
simdiki=$(printf '%s\n' "$bilgi" | sed -n 's/^Value: //p')

if [ "$simdiki" = "$java21" ]; then
    echo "varsayılan Java zaten OpenJDK 21"
    exit 0
fi
if [ "$kip" = "manual" ]; then
    echo "varsayılan Java elle seçilmiş ($simdiki); dokunulmuyor"
    exit 0
fi

update-alternatives --set java "$java21"
echo "varsayılan Java: $java21"
