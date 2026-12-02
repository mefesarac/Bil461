#!/bin/sh
# Yazılım geliştirme profili uygulandıktan sonra her şeyin yerinde olduğunu denetler.
#
# Kurulumun parçası değildir; test ve demo için elle çalıştırılır.
# Root gerekmez ve sistemde hiçbir şeyi değiştirmez:
#
#     sh profiller/yazilim-gelistirme/dogrula.sh
#
# Çıkış kodu: 0 = her şey tamam, 1 = en az bir eksik var.
#
# PAKETLER satırı profil.yaml içindeki zorunlu paketlerle aynı olmalı;
# testler/test_profiller.py bunu denetliyor.
set -u

PAKETLER="build-essential gdb cmake git curl python3-dev python3-venv python3-pip default-jdk maven nodejs npm meld shellcheck"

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

# Araçlar gerçekten çalışıyor mu?
for komut in gcc make git java javac mvn node npm; do
    if command -v "$komut" >/dev/null 2>&1; then
        tamam "$komut komutu var"
    else
        yok "$komut komutu bulunamadı"
    fi
done

# Python sanal ortamı oluşturulabiliyor mu? (python3-venv)
gecici=$(mktemp -d)
if python3 -m venv "$gecici/venv" >/dev/null 2>&1; then
    tamam "python3 -m venv çalışıyor"
else
    yok "python3 -m venv çalışmıyor"
fi
rm -rf "$gecici"

# Docker seçildiyse soketi etkin mi?
if command -v docker >/dev/null 2>&1; then
    if systemctl is-active --quiet docker.socket 2>/dev/null ||
       systemctl is-active --quiet docker.service 2>/dev/null; then
        tamam "docker soketi etkin"
    else
        yok "docker kurulu ama soketi etkin değil"
    fi
fi

if [ "$eksik" -eq 0 ]; then
    echo "Sonuç: yazılım geliştirme profili eksiksiz uygulanmış"
else
    echo "Sonuç: eksikler var"
fi
exit "$eksik"
