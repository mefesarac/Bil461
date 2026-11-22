#!/bin/sh
# Kurulum öncesi: depo erişimi var mı? (taslak - Merve'nin kalemi)
set -eu

if ! apt-get --simulate update >/dev/null 2>&1; then
    echo "Paket deposuna erişilemiyor" >&2
    exit 1
fi
echo "depo erişimi tamam"
