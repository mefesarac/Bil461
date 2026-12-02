# profiller/

Pardus Ortam Kurucu ile gelen kullanım alanı profilleri: `hastane`, `ofis`,
`akilli-tahta`, `okul-laboratuvari`, `yazilim-gelistirme`. Her klasörde
profilin tarifi (`profil.yaml`), kurulum betikleri (`betikler/`), sisteme kopyalanacak dosyalar (`dosyalar/`) ve
kurulumdan sonra çalıştırılan doğrulama betiği (`dogrula.sh`) var.

Profil biçimi, betik yazma kuralları ve yeni profil ekleme:
[`belgeler/profil-bicimi.md`](../belgeler/profil-bicimi.md).

Profil dosyalarını denetlemek için:

```sh
python3 -m pardus_ortam_kurucu.dogrula profiller/*/profil.yaml
```

Paket listeleri Pardus 25 depolarında kontrol edildi; kurumlardan geri
bildirim geldikçe güncellenecek.
