#!/bin/sh
# Kurulum sonrası: belge türleri için varsayılan uygulamayı ayarla.
# Zaten ayarlıysa hiçbir şey yapmaz (G-12).
set -eu

if ! command -v xdg-mime >/dev/null 2>&1; then
    echo "xdg-mime yok, atlanıyor"
    exit 0
fi

tur="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
istenen="libreoffice-writer.desktop"

if [ "$(xdg-mime query default "$tur" 2>/dev/null || true)" = "$istenen" ]; then
    echo "varsayılan uygulama zaten ayarlı"
else
    xdg-mime default "$istenen" "$tur"
    echo "varsayılan uygulama ayarlandı"
fi
