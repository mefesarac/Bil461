# Pardus Ortam Kurucu — arayüz, komut satırı ve çeviri katmanı

Bu dizin BİL 461 projesinin kod tarafını barındırıyor. Buradaki **arayüz
(GTK/Glade), profil önizleme ve ilerleme ekranları, komut satırı arayüzü
ve çeviri altyapısı** Mehmet Efe Saraç'ın sorumluluğundaki kalemlerdir
(Aşama 1 raporu, bölüm 1 ve 6).

Diğer iki kalem başka üyelerde: profil biçimi/doğrulayıcı ve profil
içerikleri **Merve**'de, `pkexec` ile çalışan yetkili yardımcı, günlük,
yedekleme ve `.deb` paketleme **Mahmut**'ta. Bu iki parça henüz yokken de
arayüz çalışsın diye aralarına net sözleşmeler konuldu (aşağıda).

## Çalıştırma

Kaynak ağacından, kurulum gerektirmeden:

```sh
# çevirileri derle (bir kez)
make -C po

# grafik arayüz
./bin/pardus-ortam-kurucu

# komut satırı (G-11)
./bin/pardus-ortam-kurucu --listele
./bin/pardus-ortam-kurucu --profil hastane --plan-goster
./bin/pardus-ortam-kurucu --profil hastane --deneme --evet
./bin/pardus-ortam-kurucu --profil hastane --grup eski_java
./bin/pardus-ortam-kurucu --dil en --profil ofis --plan-goster
```

Aynı komut, seçenek verilmezse grafik arayüzü açar; `--profil` gibi bir
seçenek verilirse komut satırı arayüzünü çalıştırır.

Gerekenler: Python 3, `python3-gi` (GTK 3), `python3-yaml`. `python3-apt`
varsa paket durumları ondan okunur, yoksa `dpkg-query` / `apt-cache`
kullanılır; ikisi de yoksa (Pardus dışı bir makinede arayüz
geliştirirken) her paket "kurulu değil" kabul edilir.

### Yetkili yardımcı yokken

Yardımcı süreç (`bin/pardus-ortam-kurucu-yardimci`) henüz yazılmadığı
için uygulama kendiliğinden **benzetim kipine** düşer: aynı olay
protokolünü üretir, ilerleme ve özet ekranları gerçekteki gibi dolar,
**sistemde hiçbir şey değişmez**. Ekranlarda ve özette bu durum açıkça
yazılır. Yardımcı kurulduğunda hiçbir değişiklik gerekmeden gerçek
kurulum yoluna geçilir (`--sahte-yardimci` ile benzetim zorlanabilir).

## Dizin düzeni

```
bin/pardus-ortam-kurucu        tek giriş noktası (GUI + CLI)
pardus_ortam_kurucu/
  yollar.py                    kaynak ağacı / kurulu sistem yol çözümü
  i18n.py                      çeviri altyapısı (gettext)
  cli.py                       komut satırı arayüzü (G-11)
  cekirdek/
    modeller.py                Profil, Plan, Adim … (ortak sözleşme)
    profil.py                  YAML okuma  [geçici — Merve'nin doğrulayıcısı gelecek]
    paket_sorgu.py             python3-apt / dpkg-query ile paket durumu
    plan.py                    kurulum planı (G-02) ve ön koşullar (G-15)
    olaylar.py                 yardımcı ↔ arayüz olay protokolü
    yardimci_istemci.py        pkexec ile yardımcıyı başlatma
    sahte_yardimci.py          yardımcının benzetimi (geliştirme/demo)
    takipci.py                 olay akışı → adım durumları + özet
  arayuz/
    uygulama.py                Gtk.Application
    pencere.py                 ana pencere, sayfa geçişleri
    profil_listesi.py          profil düğmeleri (G-01)
    onizleme.py                önizleme ekranı (G-02, G-13, G-20, G-21)
    ilerleme.py                ilerleme ekranı (G-05)
    ozet.py                    özet ekranı (G-09)
    ogeler.py                  ortak küçük parçalar
veri/arayuz/*.ui               Glade (GtkBuilder) dosyaları
veri/masaustu/*.desktop        masaüstü kısayolu
po/                            çeviri altyapısı (tr, en)
profiller/                     arayüz denemesi için taslak profiller
testler/                       pytest birim testleri
belgeler/ekran-goruntuleri/    dört ekranın görüntüsü
```

## Ekranlar

1. **Profiller** — her profil için simge, ad, kısa açıklama; kapalı
   lisanslı paket içeren profiller işaretli (G-01).
2. **Önizleme** — kurulacak paketler, zaten kurulu olanlar, depoda
   bulunamayanlar, isteğe bağlı gruplar (onay kutusu, seçim anında planı
   yeniliyor), açılacak depo bileşenleri, değişecek dosyalar, çalışacak
   betikler, sağlanmayan ön koşullar. Onay verilmeden hiçbir şey
   değişmez (G-02, G-03). Deneme kipi bu ekrandaki onay kutusu (G-10).
3. **İlerleme** — toplam yüzde, o anda yapılan iş, adım listesi ve
   açılır ayrıntılı günlük. Olaylar ayrı bir iş parçacığında okunup
   `GLib.idle_add` ile aktarıldığı için pencere donmuyor (G-05).
4. **Özet** — başarılı / atlanan / başarısız adımlar, günlük dosyasının
   yolu ve "günlüğü aç" düğmesi (G-09).

## Sınır sözleşmeleri

### Çekirdek ↔ arayüz (Merve ile)

Arayüz profil dosyasını değil `cekirdek.Profil` ve `cekirdek.Plan`
nesnelerini görüyor. Doğrulayıcı hazır olduğunda `cekirdek/profil.py`
gövdesi onunla değiştirilebilir; `profilleri_yukle()`,
`profil_bul()` ve `Profil` alanları aynı kaldığı sürece arayüzde ve
komut satırında değişiklik gerekmez. `profilleri_yukle()` okunamayan
dosyaları istisna fırlatmak yerine ikinci dönüş değerinde listeler;
arayüz bunları uyarı çubuğunda gösteriyor.

### Yetkili yardımcı ↔ arayüz (Mahmut ile)

Yardımcı `pkexec` ile başlatılır, planı **standart girdisinden** JSON
olarak alır ve standart çıktısına **satır başına bir JSON olayı** yazar:

```json
{"olay": "baslangic",   "gunluk": "/var/log/.../2026-11-22-1530.log", "adim_sayisi": 7}
{"olay": "adim_basladi","kimlik": "paketler", "tur": "paket", "baslik": "Paketler kuruluyor"}
{"olay": "ilerleme",    "kimlik": "paketler", "yuzde": 42.0, "ileti": "openjdk-21-jre kuruluyor"}
{"olay": "gunluk",      "kimlik": "paketler", "akis": "stdout", "satir": "Setting up ..."}
{"olay": "adim_bitti",  "kimlik": "paketler", "durum": "basarili"}
{"olay": "bitti",       "durum": "basarili", "gunluk": "/var/log/..."}
{"olay": "hata",        "ileti": "..."}
```

`durum`: `basarili` | `atlandi` | `basarisiz` | `iptal`. Protokole
uymayan satırlar atılmaz, ham günlük satırı sayılır. `pkexec` 126 ile
çıkarsa arayüz bunu "yetkilendirme reddedildi" olarak gösterir.
Güvenlik gereği plana paket listesi değil **kullanıcının onayladığı
seçimler** yazılır (profil kimliği, seçili gruplar, deneme kipi);
yardımcı profili kendi dizininden yeniden okur.

Protokolün tam tanımı ve örnekleri `cekirdek/olaylar.py` ile
`cekirdek/sahte_yardimci.py` içinde.

## Çeviri (G-18)

Kaynak koddaki dizeler **Türkçe**; `po/en.po` İngilizceye çevirir,
`po/tr.po` kimlik çevirisi olarak tutulur. Böylece çeviri bulunamazsa
arayüz Türkçe kalır.

```sh
make -C po pot        # kaynaklardan şablonu üret
make -C po guncelle   # .po dosyalarını şablona göre tazele
make -C po            # .mo dosyalarını po/yerel/ altına derle
make -C po kontrol    # çeviri sayıları ve biçim denetimi
make -C po kur DESTDIR=... PREFIX=/usr
```

Yeni bir modül eklerken `po/POTFILES.in`e (Glade dosyası eklerken
`po/POTFILES.ui`ye) yazmayı unutmayın. Dizeler `_()`, geciktirilmiş
çeviri `N_()`, çoğul biçim `ngettext()` ile işaretleniyor. Arayüz dili
`--dil tr|en` ile ya da menüdeki "Dil" alt menüsünden zorlanabilir.

Glade dosyalarındaki `translatable="yes"` dizeleri GTK tarafından
çevrildiği için `i18n.cevirileri_baslat()` `bindtextdomain`i de ayarlar.

## Testler

```sh
python3 -m pytest testler -q      # 42 test
shellcheck profiller/*/betikler/*.sh
```

Testler profil okumayı (bozuk YAML, `..` içeren hedef yolu gibi
reddedilmesi gereken durumlar dahil), plan çıkarmayı (kurulu paketin
atlanması, grup seçimi, aynı dosyanın atlanması, adım sırası), olay
protokolünü, ilerleme takipçisini (yarıda kesilme ve iptal dahil),
komut satırını (onay verilmeden kurulum başlamaması dahil) ve çeviri
altyapısını kapsıyor. Grafik arayüz dört sayfa boyunca elle denendi;
görüntüler `belgeler/ekran-goruntuleri/` altında.

## Bilinen sınırlar

- `cekirdek/profil.py` ve `profiller/` altındaki içerik geçicidir;
  Merve'nin doğrulayıcısı ve profilleriyle değiştirilecek.
- Yetkili yardımcı yazılana kadar kurulum benzetimle gösterilir.
- Dil menüsünden yapılan değişiklik, açık olan pencerede Glade'den gelen
  dizelere uygulanmıyor; uygulamayı yeniden açmak gerekiyor. `--dil`
  seçeneği ve sistem dili ilk açılışta doğru çalışıyor.
- `veri/masaustu/*.desktop` burada duruyor ama `.deb` paketlemesi ve
  polkit eylem dosyası Mahmut'un kaleminde.
