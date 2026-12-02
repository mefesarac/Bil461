# Profil biçimi

Bir **profil**, bir bilgisayarın belirli bir iş için (hastane, ofis, akıllı
tahta…) hazır hale gelmesi için gereken her şeyi tarif eden bir klasördür.
Pardus Ortam Kurucu bu klasörü okuyup kullanıcıya önizleme gösterir, onay
gelince paketleri kurar, dosyaları kopyalar ve betikleri çalıştırır.

Yeni bir profil eklemek için kod değiştirmek gerekmez; bu belgedeki kurallara
uyan bir klasör eklemek yeterlidir.

## Klasör düzeni

```
profiller/
  hastane/                  ← klasör adı = profilin kimliği
    profil.yaml             ← profilin tarifi (zorunlu)
    betikler/               ← kurulum öncesi / sonrası betikler
      00-depo-kontrol.sh
      10-pcscd-etkinlestir.sh
    dosyalar/               ← sisteme kopyalanacak yapılandırma dosyaları
      firefox-kurum.json
    dogrula.sh              ← kurulumdan sonra her şeyin yerinde olduğunu denetler
```

Uygulama profilleri şu dizinlerde, bu sırayla arar (aynı kimlikte iki profil
varsa önce bulunan kullanılır):

| Dizin | Kim yazar | Not |
|---|---|---|
| kaynak ağacındaki `profiller/` | geliştirici | yalnızca kaynak ağacından çalışırken |
| `/etc/pardus-ortam-kurucu/profiller/` | root (kurumun bilgi işlemi) | paket yapmadan kuruma özel profil eklemek için |
| `/usr/share/pardus-ortam-kurucu/profiller/` | `.deb` paketi | hazır profiller |
| `~/.local/share/pardus-ortam-kurucu/profiller/` | kullanıcı | **sistem dışı profil** (aşağıya bakın) |

Profil klasör yerine tek bir dosya olarak da durabilir
(`profiller/<kimlik>.yaml`). Bu biçim yalnızca paket içeren küçük profiller
için uygundur; betik ve dosya içeren profiller kendi klasöründe durmalı.

## `profil.yaml` alanları

| Alan | Zorunlu | Tür | Açıklama |
|---|---|---|---|
| `kimlik` | evet | metin | Profilin kısa adı. Küçük harf, rakam, `-` ve `_`. Türkçe karakter ve boşluk olmaz. Klasör adıyla aynı olmalı. Komut satırında `--profil hastane` diye kullanılır. |
| `ad` | evet | metin | Ekrandaki düğmede görünen ad. Türkçe karakter serbest. |
| `aciklama` | hayır | metin | Düğmenin altındaki kısa açıklama. Yazılmazsa uyarı verilir. |
| `simge` | hayır | metin | Simge adı ya da profil klasörüne göre bir resim yolu. |
| `surum` | hayır | tam sayı | Profilin sürümü, 1'den başlar. Varsayılan 1. |
| `pardus` | hayır | metin | Desteklenen Pardus sürümü: `"25"`, `">=23.0"`, `"==25.2"` gibi. |
| `depo_bilesenleri` | hayır | liste | Gereken depo bileşenleri: `main`, `contrib`, `non-free`, `non-free-firmware`. Kapalıysa kullanıcının onayıyla açılır. |
| `paketler` | hayır | eşleme | Kurulacak paketler. Aşağıya bakın. |
| `dosyalar` | hayır | liste | Sisteme kopyalanacak dosyalar. Aşağıya bakın. |
| `betikler` | hayır | eşleme | Çalıştırılacak betikler. Aşağıya bakın. |
| `temel` | hayır | metin | Temel alınan profilin kimliği (ör. `ofis`). Aşağıya bakın. |
| `kapali_lisansli` | hayır | liste | Kapalı lisanslı olduğu bilinen paketler. Bilinen kapalı lisanslı paketler (akia, oracle-java8-jre…) zaten otomatik işaretlenir; bu alan listede olmayanlar için. |

Bunların dışında bir alan yazılırsa (ör. `paketlr`) profil **reddedilir**,
çünkü yazım hatası yüzünden bir paket listesinin sessizce yok sayılması
fark edilmesi zor bir hatadır. Doğrulayıcı en yakın doğru adı önerir.

### `paketler`

```yaml
paketler:
  zorunlu:                       # her zaman kurulur
    - openjdk-21-jre
    - pcscd
  istege_bagli:                  # önizlemede onay kutusuyla seçilir
    e_imza:                      # grup kimliği (kimlik kuralları geçerli)
      aciklama: AKİS kart yöneticisi ve e-imza istemcisi
      paketler: [akia, arksigner-pub]
      varsayilan: true           # kutu baştan işaretli gelsin mi? (true/false)
    uzaktan_destek: [x2goclient, remmina]   # kısa biçim: yalnızca paket listesi
```

* Paket adları Debian kuralına uymalı: küçük harf, rakam, `+`, `-`, `.`.
* Zaten kurulu paketler kurulumda atlanır.
* Depoda bulunamayan paketler önizlemede ayrıca gösterilir ve atlanır.
  Örneğin akıllı tahta profilindeki ETA paketleri yalnızca Pardus ETAP'ta
  vardır.

### `dosyalar`

```yaml
dosyalar:
  - kaynak: dosyalar/firefox-kurum.json                     # profil klasörüne göre
    hedef: /usr/lib/firefox-esr/distribution/policies.json  # mutlak yol
```

* `kaynak` profil klasörünün **içinde** olmalı: mutlak yol ve `..` yasak.
* `hedef` mutlak bir yol olmalı ve `..` içermemeli.
* Aynı hedefe iki dosya yazılamaz.
* Hedefte dosya varsa üzerine yazılmadan önce
  `/var/backups/pardus-ortam-kurucu/<oturum>/` altına yedeklenir.
* Kurulum geri alınırsa (`--geri-al`) dosya yedekten geri yüklenir; önceden
  yoksa silinir. Kurulumdan sonra elle değiştirilmişse dokunulmaz.
* İçeriği aynı olan dosya tekrar yazılmaz.

### `betikler`

```yaml
betikler:
  once:                          # paket kurulumundan ÖNCE
    - betikler/00-depo-kontrol.sh
  sonra:                         # paket kurulumundan SONRA
    - betikler/10-pcscd-etkinlestir.sh
```

Kurulum sırası: depo bileşenleri → `once` betikleri → paketler → dosyalar →
`sonra` betikleri.

Betiklerin etkisi geri almada otomatik geri alınamaz. Bu yüzden betikler
mümkün olduğunca küçük tutulmalı; bir yapılandırma dosyası kopyalanarak
yapılabilecek bir iş (geri alınabildiği için) `dosyalar` ile yapılmalı.

Betik yazarken uyulması gereken kurallar:

1. `#!/bin/sh` ile başlamalı ve `set -eu` içermeli. Böylece bir komut hata
   verirse betik durur, tanımsız değişken kullanılırsa hata verir.
2. **Root olarak** çalışır. Kullanıcıya özel ayar (`~/.config` gibi)
   yapmak için kullanılamaz; tüm kullanıcılar için geçerli sistem dosyaları
   (`/etc/...`) kullanılmalı.
3. **Tekrar çalıştırılmaya uygun** (idempotent) olmalı: aynı profil ikinci
   kez uygulandığında hiçbir şeyi bozmamalı. Örnek: "zaten etkinse bir şey
   yapma", "satır zaten varsa ekleme".
4. Başarılıysa 0 ile çıkmalı. 0 dışında bir kodla çıkarsa kurulum durur ve
   hata özet ekranında gösterilir.
5. Gereken araç yoksa (ör. systemd çalışmıyorsa) hata vermek yerine
   açıklama yazıp 0 ile çıkmalı.

### `temel`: başka bir profili temel alma

Bir profil, başka bir profilin üzerine kurulabilir. Örneğin adliyedeki ofis
bilgisayarları için:

```yaml
kimlik: adliye
ad: Adliye Ofisi
aciklama: Ofis profili + UYAP Doküman Editörü
temel: ofis
paketler:
  zorunlu: [uyapeditor]
```

Birleştirme kuralları:

* Zorunlu paketler, depo bileşenleri ve kapalı lisans işaretleri birleşir
  (önce temelinkiler).
* İsteğe bağlı gruplar birleşir; aynı kimlikli grup varsa yeni profilinki
  geçerlidir (ör. temelde varsayılan gelen bir grubu kapatmak için).
* Dosyalar birleşir; aynı hedefe iki dosya varsa yeni profilinki geçerlidir.
* Betikler: önce temelin betikleri, sonra yeni profilinkiler.
* Kimlik, ad ve açıklama yeni profilden; `simge` ve `pardus` yazılmamışsa
  temelden gelir.

Temel profil, profilin kendi dizininde ve sistem profil dizinlerinde aranır.
Temel profil de başka bir profili temel alabilir (en fazla 5 düzey); döngü
(`a → b → a`) hata verir.

### Sistem dışı profiller

Kullanıcının kendi dizinine koyduğu ya da arayüzde "Profil dosyası aç…" /
komut satırında `--profil-dosyasi` ile seçtiği profiller **sistem dışı**
sayılır:

* Önizlemede ayrıca uyarı gösterilir, profil düğmesinde "sistem dışı profil"
  yazar.
* Yalnızca **paket** ve **depo bileşeni** içerebilir. Betik ya da dosya
  içeriyorsa kurulum başlatılamaz. Bunun nedeni, betiklerin ve dosyaların
  root olarak çalışıp sisteme yazılmasıdır: herhangi bir kullanıcının
  yazabildiği bir dosya bu yetkiyi alamaz. Betik içeren bir profili kullanmak
  için onu `/etc/pardus-ortam-kurucu/profiller/` altına (root'a ait olarak)
  kopyalayın.
* Yetkili yardımcı kullanıcının dosyasını kendisi açmaz: önizlemede onaylanan
  içerik ona gönderilir ve orada baştan doğrulanır.
* `temel:` ile sistem profillerinden birini temel alabilir; temelin
  betikleri ve dosyaları (güvenilir dizinden geldikleri için) kullanılır.

### `dogrula.sh`

Kurulumun parçası değildir; profil uygulandıktan sonra test ve demo için
elle çalıştırılır. Root gerekmez, sistemde bir şey değiştirmez:

```sh
sh profiller/hastane/dogrula.sh
```

Her denetim için `TAMAM` ya da `EKSİK` yazar, eksik varsa 1 ile çıkar.
İçindeki `PAKETLER="..."` satırı `profil.yaml`'deki zorunlu paketlerle
**aynı sırada ve aynı** olmalı; `testler/test_profiller.py` bunu denetler.

## Doğrulama

Profil yazarken dosyayı doğrulayıcıyla denetleyin:

```sh
python3 -m pardus_ortam_kurucu.dogrula profiller/*/profil.yaml
```

Doğrulayıcı bulduğu sorunların **hepsini birden** iki grupta listeler:

* **HATA**: Profil kullanılamaz, uygulama onu listede göstermez. Örnekler:
  zorunlu alan eksik, geçersiz kimlik ya da paket adı, profil klasörünün
  dışına çıkan yol, bilinmeyen alan.
* **UYARI**: Profil kullanılabilir ama bir şey şüpheli. Örnekler: betik
  dosyası bulunamadı, aynı paket iki kez yazılmış, kapalı lisanslı paket var
  ama `contrib` / `non-free` bileşeni yazılmamış.

Örnek çıktı:

```
profil.yaml: GEÇERSİZ (2 hata, 1 uyarı)
  HATA  paketlr: bilinmeyen alan. 'paketler' mi demek istediniz?
  HATA  depo_bilesenleri[1]: 'nonfree' bilinen bir depo bileşeni değil. 'non-free' mi demek istediniz?
  UYARI  aciklama: açıklama yok; profil düğmesinin altında boş görünecek
```

Projeyle gelen profillerin hatasız **ve uyarısız** olması testlerle
denetlenir (`testler/test_profiller.py`).

## Mevcut profiller

| Kimlik | Kimin için | Notlar |
|---|---|---|
| `hastane` | Poliklinik, kayıt, laboratuvar | Java 21, Java Web Start, kart okuyucu (`pcscd`), e-imza grubu (kapalı lisanslı), isteğe bağlı Java 8 / Java 11, etiket/barkod, uzaktan destek |
| `ofis` | Belediye ve bakanlık ofisleri | LibreOffice + Türkçe, MS Office uyumlu yazı tipleri, yazıcı/tarayıcı, varsayılan uygulamalar, e-imza / VPN / etki alanı / UYAP / e-Beyanname grupları |
| `akilli-tahta` | Okullardaki etkileşimli tahtalar | Ekran klavyesi, dokunmatik kalibrasyon, çizim, ekranın kararmaması; ETAP'ta ETA bileşenleri |
| `okul-laboratuvari` | Okullardaki BT sınıfları | Thonny, Geany, LibreOffice, GIMP, Inkscape; Ebeveyn Denetimi (varsayılan), Epoptes öğrenci/öğretmen, Arduino, PictoBlox (kapalı lisanslı), eğitim yazılımları |
| `yazilim-gelistirme` | Yazılım birimleri, üniversite laboratuvarları | Derleyiciler, Git, Python, Java (JDK + Maven), Node.js; VSCodium (varsayılan), NetBeans, Docker (soket etkinleştirilir) / Podman, DBeaver, Valgrind |

## Bilinen sınırlar

* Ekran kararma ayarı (`akilli-tahta`) X11 oturumları içindir. Pardus XFCE
  X11 kullanır; GNOME Wayland oturumunda bu dosya etkisizdir. Ayrıca
  kullanıcının kendi güç yönetimi ayarları bu dosyadan önce gelebilir.
* Varsayılan uygulama dosyaları (`ofis`) kullanıcının kendi seçimini
  ezmez; kullanıcının `~/.config/mimeapps.list` dosyası önceliklidir.
