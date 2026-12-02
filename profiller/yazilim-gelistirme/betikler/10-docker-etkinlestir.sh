#!/bin/sh
# Kurulum sonrası: Docker seçildiyse docker soketini etkinleştir.
#
# Yetkili yardımcı tarafından root olarak, paket kurulumundan SONRA çalışır.
# Docker grubu seçilmediyse (docker kurulu değilse) hiçbir şey yapmaz.
# Tekrar çalıştırılmaya uygundur: zaten etkinse "enable --now" bir şey
# değiştirmez.
#
# Not: Kullanıcılar "docker" grubuna eklenmiyor; o grup root'a eşdeğer
# yetki verdiği için bu karar bilgi işleme bırakıldı.
set -eu

if [ ! -d /run/systemd/system ]; then
    echo "systemd çalışmıyor, atlanıyor"
    exit 0
fi

if ! systemctl cat docker.socket >/dev/null 2>&1; then
    echo "docker kurulu değil, atlanıyor"
    exit 0
fi

systemctl enable --now docker.socket
echo "docker soketi etkin"
