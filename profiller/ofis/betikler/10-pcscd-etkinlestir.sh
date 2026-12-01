#!/bin/sh
# Kurulum sonrası: akıllı kart okuyucu servisini (pcscd) etkinleştir.
#
# Yetkili yardımcı tarafından root olarak, paket kurulumundan SONRA çalışır.
# Tekrar çalıştırılmaya uygundur: zaten etkinse "enable --now" bir şey
# değiştirmez.
#
# Not: Debian/Pardus'ta pcscd "soket etkinleştirmeli" çalışır. pcscd.socket
# her zaman dinler, pcscd.service ise bir program kart okuyucuya ilk kez
# eriştiğinde systemd tarafından başlatılır. Bu yüzden servisi değil
# soketi etkinleştiriyoruz.
set -eu

if [ ! -d /run/systemd/system ]; then
    echo "systemd çalışmıyor, atlanıyor"
    exit 0
fi

if ! systemctl cat pcscd.socket >/dev/null 2>&1; then
    echo "pcscd kurulu değil, atlanıyor"
    exit 0
fi

systemctl enable --now pcscd.socket
echo "pcscd etkin"
