#!/bin/sh
# Kurulum sonrası: kart okuyucu servisini etkinleştir.
# Tekrar çalıştırılmaya uygun: zaten etkinse hiçbir şey yapmaz (G-12).
set -eu

if ! command -v systemctl >/dev/null 2>&1; then
    echo "systemctl yok, atlanıyor"
    exit 0
fi

if systemctl is-enabled --quiet pcscd.service 2>/dev/null; then
    echo "pcscd zaten etkin"
else
    systemctl enable pcscd.service
fi

systemctl is-active --quiet pcscd.service || systemctl start pcscd.service
echo "pcscd etkin"
