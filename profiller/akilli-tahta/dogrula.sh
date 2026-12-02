#!/bin/sh
# Akıllı tahta profili uygulandıktan sonra her şeyin yerinde olduğunu denetler.
#
# Kurulumun parçası değildir; test ve demo için elle çalıştırılır.
# Root gerekmez ve sistemde hiçbir şeyi değiştirmez:
#
#     sh profiller/akilli-tahta/dogrula.sh
#
# Çıkış kodu: 0 = her şey tamam, 1 = en az bir eksik var.
#
# PAKETLER satırı profil.yaml içindeki zorunlu paketlerle aynı olmalı;
# testler/test_profiller.py bunu denetliyor.
set -u

PAKETLER="onboard xinput-calibrator xournalpp vlc"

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

# Ekran kararma ayarı
if grep -q '"BlankTime" *"0"' /etc/X11/xorg.conf.d/10-ekran-kararmasin.conf 2>/dev/null; then
    tamam "ekran kararma ayarı yerinde"
else
    yok "ekran kararma ayarı yok"
fi

# ETAP mı? (bilgi amaçlı)
if grep -qi '^ID=etap' /etc/os-release 2>/dev/null; then
    echo "BİLGİ  Pardus ETAP üzerinde çalışılıyor"
else
    echo "BİLGİ  ETAP dışı Pardus: ETA paketleri yerine onboard / xinput-calibrator kullanılıyor"
fi

if [ "$eksik" -eq 0 ]; then
    echo "Sonuç: akıllı tahta profili eksiksiz uygulanmış"
else
    echo "Sonuç: eksikler var"
fi
exit "$eksik"
