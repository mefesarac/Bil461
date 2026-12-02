#!/bin/sh
# Okul laboratuvarı profili uygulandıktan sonra her şeyin yerinde olduğunu denetler.
#
# Kurulumun parçası değildir; test ve demo için elle çalıştırılır.
# Root gerekmez ve sistemde hiçbir şeyi değiştirmez:
#
#     sh profiller/okul-laboratuvari/dogrula.sh
#
# Çıkış kodu: 0 = her şey tamam, 1 = en az bir eksik var.
#
# PAKETLER satırı profil.yaml içindeki zorunlu paketlerle aynı olmalı;
# testler/test_profiller.py bunu denetliyor.
set -u

PAKETLER="thonny geany libreoffice libreoffice-l10n-tr hunspell-tr gimp inkscape firefox-esr"

eksik=0

tamam() { echo "TAMAM  $1"; }
yok() { echo "EKSİK  $1"; eksik=1; }

for paket in $PAKETLER; do
    if dpkg-query -W -f='${db:Status-Status}' "$paket" 2>/dev/null | grep -qx installed; then
        tamam "paket $paket"
    else
        yok "paket $paket"
    fi
done

# Programlama eğitimi: Python yorumlayıcısı ve Thonny
for komut in python3 thonny geany; do
    if command -v "$komut" >/dev/null 2>&1; then
        tamam "$komut komutu var"
    else
        yok "$komut komutu bulunamadı"
    fi
done

# Türkçe yazım denetimi sözlüğü
if [ -f /usr/share/hunspell/tr_TR.dic ]; then
    tamam "Türkçe yazım denetimi sözlüğü"
else
    yok "Türkçe yazım denetimi sözlüğü yok"
fi

if [ "$eksik" -eq 0 ]; then
    echo "Sonuç: okul laboratuvarı profili eksiksiz uygulanmış"
else
    echo "Sonuç: eksikler var"
fi
exit "$eksik"
