#!/bin/sh
# Ofis profili uygulandıktan sonra her şeyin yerinde olduğunu denetler.
#
# Kurulumun parçası değildir; test ve demo için elle çalıştırılır.
# Root gerekmez ve sistemde hiçbir şeyi değiştirmez:
#
#     sh profiller/ofis/dogrula.sh
#
# Çıkış kodu: 0 = her şey tamam, 1 = en az bir eksik var.
#
# PAKETLER satırı profil.yaml içindeki zorunlu paketlerle aynı olmalı;
# testler/test_profiller.py bunu denetliyor. İsteğe bağlı gruplar (e-imza
# gibi) kullanıcı seçtiyse kurulur, bu yüzden yalnızca bilgi olarak yazılır.
set -u

PAKETLER="libreoffice libreoffice-l10n-tr hunspell-tr fonts-crosextra-carlito fonts-crosextra-caladea thunderbird evince firefox-esr cups printer-driver-all sane-utils simple-scan remmina"

eksik=0

tamam() { echo "TAMAM  $1"; }
yok() { echo "EKSİK  $1"; eksik=1; }
kurulu_mu() { dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null | grep -qx installed; }

for paket in $PAKETLER; do
    if kurulu_mu "$paket"; then
        tamam "paket $paket"
    else
        yok "paket $paket"
    fi
done

# Varsayılan uygulama ayarları
for dosya in /etc/xdg/xfce-mimeapps.list /etc/xdg/gnome-mimeapps.list; do
    if grep -q "libreoffice-writer.desktop" "$dosya" 2>/dev/null; then
        tamam "varsayılan uygulamalar: $dosya"
    else
        yok "varsayılan uygulamalar ayarlanmamış: $dosya"
    fi
done

# İsteğe bağlı e-imza grubu seçildiyse kart okuyucu servisi çalışmalı
if kurulu_mu pcscd; then
    if systemctl is-active --quiet pcscd.socket 2>/dev/null ||
       systemctl is-active --quiet pcscd.service 2>/dev/null; then
        tamam "pcscd servisi çalışıyor (e-imza grubu)"
    else
        yok "pcscd kurulu ama servisi çalışmıyor"
    fi
else
    echo "BİLGİ  e-imza grubu seçilmemiş"
fi

if [ "$eksik" -eq 0 ]; then
    echo "Sonuç: ofis profili eksiksiz uygulanmış"
else
    echo "Sonuç: eksikler var"
fi
exit "$eksik"
