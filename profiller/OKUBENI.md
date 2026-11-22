# profiller/ — arayüz denemesi için taslak profiller

Profillerin **gerçek içeriği, betikleri ve doğrulama betikleri Merve'nin
görevi** (takvimde "Hastane ve ofis profillerinin içeriği, betikleri ve
doğrulama betikleri" kalemi). Buradaki dosyalar yalnızca arayüzün ve
komut satırının çalıştırılıp denenebilmesi için konmuş taslaklardır:
paket adları `alan-yazilimlari.md` listesinden alındı, betikler ise
`set -eu` ile yazılmış, tekrar çalıştırılmaya uygun (idempotent) birer
iskelet.

Profil dosyası biçimi `gereksinimler.md` bölüm 6'daki taslağı izler.
Biçim kesinleştiğinde bu dosyalar Merve'nin yazdıklarıyla değiştirilecek;
arayüz tarafında bir değişiklik gerekmeyecek çünkü arayüz profil
dosyasını değil `cekirdek.Profil` nesnesini görüyor.
