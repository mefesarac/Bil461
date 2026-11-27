#!/bin/sh
# Hastane profili uygulandıktan sonra her şeyin yerinde olduğunu denetler.
#
# Kurulumun parçası değildir; test ve demo için elle çalıştırılır.
# Root gerekmez ve sistemde hiçbir şeyi değiştirmez:
#
#     sh profiller/hastane/dogrula.sh
#
# Çıkış kodu: 0 = her şey tamam, 1 = en az bir eksik var.
#
# PAKETLER satırı profil.yaml içindeki zorunlu paketlerle aynı olmalı;
# testler/test_profiller.py bunu denetliyor.
set -u

PAKETLER="openjdk-21-jre icedtea-netx pcscd pcsc-tools libccid opensc opensc-pkcs11 firefox-esr cups printer-driver-all system-config-printer"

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

# Kart okuyucu servisi
if systemctl is-active --quiet pcscd.socket 2>/dev/null ||
   systemctl is-active --quiet pcscd.service 2>/dev/null; then
    tamam "pcscd servisi çalışıyor"
else
    yok "pcscd servisi çalışmıyor"
fi

# Java
if command -v java >/dev/null 2>&1; then
    tamam "java: $(java -version 2>&1 | head -n 1)"
else
    yok "java komutu bulunamadı"
fi

# Tarayıcı politikası
if [ -f /usr/lib/firefox-esr/distribution/policies.json ]; then
    tamam "Firefox kurum politikası yerinde"
else
    yok "Firefox kurum politikası yok"
fi

if [ "$eksik" -eq 0 ]; then
    echo "Sonuç: hastane profili eksiksiz uygulanmış"
else
    echo "Sonuç: eksikler var"
fi
exit "$eksik"
