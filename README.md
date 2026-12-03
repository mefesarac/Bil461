# Pardus Ortam Kurucu

*Kullanım alanına göre tek tıkla bağımlılık ve yapılandırma kurulumu*

Pardus Ortam Kurucu, bir Pardus bilgisayarını belirli bir iş için hazır hale
getiren bir GTK 3 ve komut satırı uygulamasıdır. Kullanıcı ekranda "Hastane",
"Ofis", "Akıllı Tahta", "Okul Laboratuvarı" ya da "Yazılım Geliştirme"
profilini seçer; uygulama ne yapılacağını kurulumdan **önce** gösterir, onay
gelince paketleri kurar, yapılandırma dosyalarını yedekleyerek kopyalar,
gerekli betikleri çalıştırır ve sonunda bir özet verir. Yapılan kurulum
sonradan **geri alınabilir**.

BİL 461 İşletim Sistemleri dersi projesi, sürüm 0.4.0, lisans GPL-3.0-or-later.

| Üye | Sorumluluk |
|---|---|
| Mahmut Tosun | Yetkili yardımcı süreç (`pkexec`), APT entegrasyonu, kilitler, günlük ve yedekleme, polkit kuralı, `.deb` paketleme |
| Mehmet Efe Saraç | Çekirdek veri modeli ve kurulum planı, GTK arayüzü, komut satırı, olay protokolü, çeviri, oturum kaydı ve geri alma |
| Merve Gül Yıldız | Profil biçimi ve doğrulayıcı, profil içerikleri ve betikleri, doğrulama betikleri, Pardus testleri |

---

## 1. Hedef sistem ve gereksinimler

| | |
|---|---|
| Hedef sürüm | **Pardus 25** (Debian 13 "trixie" tabanlı), XFCE ve GNOME masaüstleri. Pardus 23.x üzerinde de çalışır (profiller `pardus: ">=23.0"`). Debian 13 üzerinde de çalışır; Pardus'a özgü paketler (ör. `akia`, `codium`) o zaman "depoda bulunamadı" olarak atlanır. |
| Mimari | amd64 (uygulama `Architecture: all`; paketler deponun sunduğu mimariye göre kurulur) |
| Bellek / disk | Uygulamanın kendisi birkaç MB. Kurulum için ön koşul kontrolü en az **1 GB** boş alan arar; profillere göre 300 MB – 2 GB paket indirilir. |
| Ağ | Paket deposuna (`depo.pardus.org.tr` veya yerel ayna) erişim. Deneme kipi ağsız da çalışır. |
| Yetki | Kurulum için yönetici (sudo grubu) parolası; arayüz sıradan kullanıcı olarak çalışır. |

## 2. Gerekli yazılım ve kütüphaneler

Çalışma zamanı (Pardus 25'te hepsi `main` deposundadır; `.deb` paketi
bunları bağımlılık olarak kendisi çeker):

| Paket | Ne için |
|---|---|
| `python3` (≥ 3.11) | Programlama dili |
| `python3-gi`, `gir1.2-gtk-3.0` | GTK 3 grafik arayüz (PyGObject) |
| `python3-yaml` | Profil dosyalarını okuma (PyYAML) |
| `python3-apt` | Paket durumlarını sorgulama (yoksa `dpkg-query` / `apt-cache` kullanılır) |
| `apt`, `dpkg` | Paket kurulumu (alt süreç olarak) |
| `polkitd` (`pkexec`) | Yetkili işlemlerin yetkilendirilmesi |
| `psmisc` (önerilen) | `fuser`: APT kilidini tutan süreci bulma |

Derleme / paketleme: `debhelper`, `dh-python`, `gettext`, `python3-all`.
Geliştirme ve test: `python3-pytest`, `shellcheck`.

Tek seferde:

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 python3-yaml python3-apt polkitd psmisc \
                 gettext python3-pytest shellcheck
```

## 3. Kurulum

### 3.1 `.deb` paketi olarak (önerilen)

```sh
sudo apt install debhelper dh-python gettext python3-all
cd pardus-ortam-kurucu
dpkg-buildpackage -us -uc -b
sudo apt install ../pardus-ortam-kurucu_0.4.0_all.deb
```

Paket şunları kurar:

| Yol | İçerik |
|---|---|
| `/usr/bin/pardus-ortam-kurucu` | Uygulama (arayüz + komut satırı) |
| `/usr/libexec/pardus-ortam-kurucu-yardimci` | `pkexec` ile çalışan yetkili yardımcı |
| `/usr/share/pardus-ortam-kurucu/profiller/` | Hazır profiller (yalnızca root yazabilir) |
| `/usr/share/polkit-1/actions/tr.org.pardus.ortam-kurucu.policy` | Polkit eylemi |
| `/usr/share/applications/tr.org.pardus.OrtamKurucu.desktop` | Menü kısayolu ("Pardus Ortam Kurucu") |
| `/etc/pardus-ortam-kurucu/profiller/` | Kurumun kendi profilleri için boş dizin |
| `/var/log/pardus-ortam-kurucu/` | Kurulum günlükleri |
| `/var/backups/pardus-ortam-kurucu/` | Üzerine yazılan dosyaların yedekleri |
| `/var/lib/pardus-ortam-kurucu/oturumlar/` | Geri alma için oturum kayıtları |

Kaldırmak için: `sudo apt remove pardus-ortam-kurucu`.

### 3.2 Kaynak ağacından (kurulumsuz)

```sh
cd pardus-ortam-kurucu
make -C po                       # çevirileri derle (bir kez)
./bin/pardus-ortam-kurucu        # grafik arayüz
```

Kaynak ağacından çalışırken uygulama `profiller/` dizinini kullanır. Gerçek
kurulumda yetkili yardımcı yalnızca **root'a ait** dizinlerdeki profilleri
kabul ettiği için (güvenlik gereği), kaynak ağacından gerçek kurulum yerine
**deneme kipi** ya da **benzetim** (`--sahte-yardimci`) kullanın; gerçek
kurulum için paketi kurun.

## 4. Çalıştırma komutları

Tek bir komut vardır: seçenek verilmezse grafik arayüz, `--profil` gibi bir
seçenek verilirse komut satırı arayüzü çalışır. İkisi de aynı çekirdeği,
aynı planı ve aynı yetkili yardımcıyı kullanır.

```sh
pardus-ortam-kurucu                                   # grafik arayüz
pardus-ortam-kurucu --listele                         # profilleri listele
pardus-ortam-kurucu --profil hastane --plan-goster    # yalnızca planı göster
pardus-ortam-kurucu --profil hastane --deneme         # deneme kipi: hiçbir şey değişmez
pardus-ortam-kurucu --profil hastane                  # kur (onay sorar)
pardus-ortam-kurucu --profil hastane --grup eski_java --evet   # grup seç, sormadan kur
pardus-ortam-kurucu --profil-dosyasi ~/profilim.yaml  # sistem dışı profil dosyası
pardus-ortam-kurucu --gecmis                          # önceki kurulumlar
pardus-ortam-kurucu --geri-al 2026-12-02-103000-hastane         # bir kurulumu geri al
pardus-ortam-kurucu --dil en --listele                # İngilizce arayüz
```

| Seçenek | Açıklama |
|---|---|
| `-l`, `--listele` | Tanımlı profilleri listeler |
| `-p`, `--profil KİMLİK` | Kurulacak profil |
| `--profil-dosyasi YOL` | Sistem dışı bir profil dosyası (`.yaml`) kullanır |
| `-g`, `--grup KİMLİK` | İsteğe bağlı paket grubunu seçer (tekrarlanabilir) |
| `-n`, `--deneme` | Deneme kipi: ne yapılacağını gösterir, sistemi değiştirmez |
| `-y`, `--evet` | Onay sormaz (çok makinede betikle kullanım için) |
| `--plan-goster` | Yalnızca planı yazar, kurulum başlatmaz |
| `--gecmis` | Kurulum oturumlarını listeler |
| `--geri-al OTURUM` | Bir oturumun değişikliklerini geri alır (`--deneme` ile birlikte kullanılabilir) |
| `--dil tr\|en` | Arayüz dilini zorlar |
| `--sahte-yardimci` | Yetkili yardımcı yerine benzetimi kullanır (geliştirme/demo) |
| `-V`, `--surum` | Sürümü yazar |

Çıkış kodları: `0` başarılı, `1` kurulum başarısız, `2` kullanım hatası
(bilinmeyen profil/grup), `3` yardımcı başlatılamadı, `4` kullanıcı iptal
etti, `5` ön koşullar sağlanmadı.

## 5. Temel işlevlerin kullanımı

### 5.1 Grafik arayüz (en fazla üç tıklama)

1. **Profiller**: Menüden "Pardus Ortam Kurucu"yu açın. Her kullanım alanı
   için simge, ad ve açıklama içeren bir düğme görünür; kapalı lisanslı paket
   içeren profiller işaretlidir.
2. **Önizleme**: Profili seçin. Kurulacak paketler, zaten kurulu olanlar
   (atlanır), depoda bulunamayanlar, isteğe bağlı gruplar (onay kutusu; seçim
   listeyi anında günceller), açılacak depo bileşenleri, değişecek dosyalar,
   çalışacak betikler ve sağlanmayan ön koşullar listelenir. Onay verilmeden
   sistemde hiçbir şey değişmez. "Deneme kipi" kutusu işaretlenirse hiçbir
   şey kurulmaz.
3. **Onayla ve kur**: Polkit yönetici parolasını sorar. İlerleme ekranında
   toplam yüzde, o anda kurulan paket, adım listesi ve açılır ayrıntılı
   günlük görünür; pencere kurulum boyunca donmaz.
4. **Özet**: Başarılı / atlanan / başarısız adımlar ve günlük dosyasının yolu.

Menü (☰) ayrıca şunları içerir:

* **Geçmiş kurulumlar…**: Önceki oturumları listeler. "Geri al…" düğmesi ne
  yapılacağını gösterip onay ister; oturumda kurulan paketleri kaldırır,
  değişen yapılandırma dosyalarını yedekten geri yükler (kurulumdan sonra
  elle değiştirilen dosyalara dokunmaz).
* **Profil dosyası aç…**: Sistem dışı bir profil dosyasını önizler (ayrıca
  uyarı gösterilir). Bkz. 5.3.
* **Dil**: Türkçe / İngilizce.

Ekran görüntüleri: `belgeler/ekran-goruntuleri/`.

### 5.2 Hazır profiller

| Kimlik | Kimin için | Öne çıkanlar |
|---|---|---|
| `hastane` | Poliklinik, kayıt, laboratuvar | Java 21 + Java Web Start, kart okuyucu (`pcscd`), e-imza (AKİS, ArkSigner), isteğe bağlı Java 8/11, etiket/barkod, uzaktan destek; Firefox kurum politikası; varsayılan Java'yı 21'de tutan betik |
| `ofis` | Belediye ve bakanlık ofisleri | LibreOffice + Türkçe, MS Office uyumlu yazı tipleri, yazıcı/tarayıcı, varsayılan uygulamalar; e-imza, VPN, etki alanı, UYAP, e-Beyanname grupları |
| `akilli-tahta` | Etkileşimli tahtalar | Ekran klavyesi, dokunmatik kalibrasyon, çizim; ekranın kararmaması; ETAP'ta ETA bileşenleri |
| `okul-laboratuvari` | BT sınıfları | Thonny, Geany, LibreOffice, GIMP, Inkscape; Ebeveyn Denetimi, Epoptes (öğrenci/öğretmen), Arduino, PictoBlox |
| `yazilim-gelistirme` | Yazılım birimleri | `build-essential`, Git, Python, Java, Node.js; VSCodium, NetBeans, Docker/Podman, DBeaver |

### 5.3 Kendi profilinizi eklemek

Profil, `profil.yaml` + `betikler/` + `dosyalar/` + `dogrula.sh` içeren bir
klasördür; kod değiştirmek gerekmez. Biçimin tamamı:
[`belgeler/profil-bicimi.md`](belgeler/profil-bicimi.md). Profilinizi
denetlemek için:

```sh
python3 -m pardus_ortam_kurucu.dogrula profilim/profil.yaml
```

Profil nereye konursa ne olur:

| Dizin | Kim yazabilir | Kurulumda |
|---|---|---|
| `/usr/share/pardus-ortam-kurucu/profiller/` | paket | Tüm özellikler |
| `/etc/pardus-ortam-kurucu/profiller/` | root (kurumun bilgi işlemi) | Tüm özellikler |
| `~/.local/share/pardus-ortam-kurucu/profiller/` veya "Profil dosyası aç…" | kullanıcı | **Yalnızca paket ve depo bileşeni**; betik ve dosya içeren profil reddedilir |

Bir profil `temel: ofis` yazarak başka bir profili temel alabilir; paketler,
gruplar, dosyalar ve betikler birleşir, aynı adlı grupta ya da aynı hedef
dosyada yeni profilinki geçerli olur.

## 6. Örnek kullanım / test senaryosu

Aşağıdaki senaryo temiz bir Pardus 25 kurulumunda baştan sona izlenebilir
(sanal makinede anlık görüntü alarak denemeniz önerilir).

**Senaryo: hastanenin kayıt birimine gelen bilgisayarın hazırlanması**

```sh
# 0) Uygulamayı kurun (bkz. 3.1) ve profilleri görün
pardus-ortam-kurucu --listele

# 1) Kurulumdan önce: Java ve kart okuyucu yok
sh /usr/share/pardus-ortam-kurucu/profiller/hastane/dogrula.sh   # EKSİK satırları, çıkış kodu 1

# 2) Ne yapılacağını görün; sistem değişmez
pardus-ortam-kurucu --profil hastane --deneme

# 3) Kurun (arayüzden de aynı: Hastane → Onayla ve kur)
pardus-ortam-kurucu --profil hastane
#    → polkit parolası → ilerleme → özet; sonunda geri alma komutu yazılır

# 4) Doğrulayın: tüm satırlar TAMAM, çıkış kodu 0
sh /usr/share/pardus-ortam-kurucu/profiller/hastane/dogrula.sh
java -version
systemctl is-active pcscd.socket

# 5) İkinci kez çalıştırın: "Yapılacak bir şey yok" (idempotent)
pardus-ortam-kurucu --profil hastane

# 6) Günlük ve yedekler
ls /var/log/pardus-ortam-kurucu/
sudo ls -R /var/backups/pardus-ortam-kurucu/

# 7) Geri alın: önce deneme, sonra gerçek
pardus-ortam-kurucu --gecmis
pardus-ortam-kurucu --geri-al <oturum> --deneme
pardus-ortam-kurucu --geri-al <oturum>
sh /usr/share/pardus-ortam-kurucu/profiller/hastane/dogrula.sh   # yine EKSİK
```

Beklenen sonuçlar: 1. adımda eksikler, 4. adımda tümü TAMAM, 5. adımda yeni
paket kurulmaz, 7. adımdan sonra oturumda gelen paketler kaldırılmış ve
Firefox politika dosyası silinmiş olur.

Diğer denenebilecek durumlar: ağ kablosu çıkarılmışken kurulum (ön koşul
"Depo erişimi" kurulumu başlatmaz); başka bir `apt` işlemi sürerken kurulum
(kilit algılanır); polkit penceresinde "İptal" (kurulum iptal edilir, sistem
değişmez); hatalı profil dosyası (`..` içeren hedef yol, bozuk YAML —
profil listede gösterilmez, uyarı çubuğunda nedeni yazar).

**Pardus'suz hızlı deneme** (kurulumsuz, sistem değişmez):

```sh
./bin/pardus-ortam-kurucu --sahte-yardimci                       # arayüz, benzetim kipi
./bin/pardus-ortam-kurucu --profil ofis --evet --sahte-yardimci  # komut satırı
```

## 7. Testler

```sh
python3 -m pytest testler -q          # 228 test
shellcheck profiller/*/betikler/*.sh profiller/*/dogrula.sh debian/pardus-ortam-kurucu.postinst
python3 -m pardus_ortam_kurucu.dogrula profiller/*/profil.yaml
```

Testler sistem paketlerine dokunmaz: paket durumları sahte bir
sorgulayıcıyla, yardımcı ise geçici dizinlerde ve deneme kipinde ya da
sahte APT işlevleriyle sınanır. Kapsam: profil okuma ve doğrulayıcının tüm
kuralları (tehlikeli yollar, bozuk YAML), temel alma, sistem dışı profiller,
plan çıkarma, olay protokolü ve takipçi, komut satırı (onaysız kurulum
başlamaması dahil), çeviriler, yetkili yardımcının güvenlik/kilit/yedekleme/
günlük/APT bileşenleri, oturum kaydı ve geri alma, polkit ve paketleme
dosyaları, beş profilin içeriği ve betik sözdizimi.

## 8. Mimari (özet)

```
 kullanıcı (root değil)                         root (pkexec)
┌───────────────────────────┐   JSON seçimler   ┌──────────────────────────────┐
│ GTK arayüz / komut satırı │ ───── stdin ────▶ │ yetkili yardımcı             │
│  profil okuma+doğrulama   │                   │  profili güvenilir dizinden  │
│  plan (sistem değişmez)   │ ◀──── stdout ──── │  yeniden okur, doğrular      │
│  ilerleme / özet          │  satır başına     │  apt-get, betikler, dosyalar │
└───────────────────────────┘  bir JSON olayı   │  günlük, yedek, oturum kaydı │
                                                └──────────────────────────────┘
```

Yardımcıya paket listesi değil yalnızca kullanıcının onayladığı **seçimler**
(profil kimliği, gruplar, deneme kipi) gönderilir; yardımcı profili kendi
güvenilir dizininden yeniden okur. Ayrıntılar teknik raporda.

```
bin/pardus-ortam-kurucu           tek giriş noktası (GUI + CLI)
bin/pardus-ortam-kurucu-yardimci  pkexec ile çalışan yetkili yardımcı
pardus_ortam_kurucu/
  yollar.py                       kaynak ağacı / kurulu sistem yol çözümü, profil dizinleri
  i18n.py                         çeviri altyapısı (gettext)
  cli.py                          komut satırı arayüzü
  dogrula.py                      profil doğrulayıcının komut satırı girişi
  cekirdek/
    modeller.py                   Profil, Plan, Adim … (ortak sözleşme)
    dogrulayici.py                profil.yaml kuralları (tüm hatalar birden)
    profil.py                     profil okuma, temel alma (temel:), sistem dışı profil
    paket_sorgu.py                python3-apt / dpkg-query ile paket durumu
    plan.py                       kurulum planı ve ön koşullar
    olaylar.py                    yardımcı ↔ arayüz olay protokolü
    oturumlar.py                  oturum kaydı ve geri alma adımları
    yardimci_istemci.py           pkexec ile yardımcıyı başlatma
    sahte_yardimci.py             yardımcının benzetimi (geliştirme/demo)
    takipci.py                    olay akışı → adım durumları + özet
    dosya_araclari.py             içerik karşılaştırma, sha256
  yardimci/
    yurutucu.py                   kurulum ve geri alma orkestrasyonu
    guvenlik.py                   root sahipliği, izin ve yol doğrulaması
    kilit.py                      uygulama kilidi (flock), APT/dpkg kilit algılama
    apt_yonetici.py               depo bileşeni, dpkg kurtarma, Status-Fd, paket kaldırma
    yedekleme.py                  atomik ve yedekli dosya kopyalama, geri yükleme
    betik.py                      kabuk kullanmadan betik yürütme
    gunluk.py                     kalıcı oturum günlüğü
  arayuz/                         GTK sayfaları (profiller, önizleme, ilerleme, özet, geçmiş)
veri/arayuz/*.ui                  Glade (GtkBuilder) dosyaları
veri/masaustu/, veri/polkit/      masaüstü kısayolu, polkit eylemi
debian/                           .deb paketleme
po/                               çeviriler (tr, en)
profiller/                        beş hazır profil
testler/                          pytest testleri
belgeler/                         profil biçimi, ekran görüntüleri
```

## 9. Çeviri

Kaynak koddaki dizeler Türkçedir; `po/en.po` İngilizceye çevirir. Çeviri
bulunamazsa arayüz Türkçe kalır.

```sh
make -C po guncelle   # .pot ve .po dosyalarını kaynaklardan tazele
make -C po            # .mo dosyalarını po/yerel/ altına derle
make -C po kontrol    # çeviri sayıları ve biçim denetimi
```

## 10. Bilinen sınırlar

* Betiklerin yaptığı değişiklikler (ör. `pcscd.socket`'in etkinleştirilmesi)
  geri almada otomatik geri alınmaz; geri alma bunu önizlemede belirtir.
  Paketler `apt-get remove` ile kaldırılır, paketlerin kendi yapılandırma
  dosyaları (`dpkg` "rc" durumu) yerinde kalır.
* Geri alma, kurulumdan sonra bu paketlere bağımlı başka bir paket kurulduysa
  hiçbir şey kaldırmadan durur (başka paketleri götürmemek için).
* Sistem dışı (kullanıcı) profilleri betik ve dosya içeremez; bu güvenlik
  gereği bilinçli bir sınırdır.
* Ekran kararma ayarı (`akilli-tahta`) X11 oturumları içindir; GNOME
  Wayland oturumunda etkisizdir.
* ETA uygulamaları yalnızca Pardus ETAP deposunda bulunur; normal Pardus'ta
  bu grup "depoda bulunamadı" olarak atlanır.
* Profil içerikleri açık kaynaklara ve depo taramasına dayanır; kurumlarla
  doğrulanmadı. Donanıma bağlı kısımlar (kart okuyucu, dokunmatik ekran)
  gerçek donanımda sınırlı denendi.
* Dil menüsünden yapılan değişiklik Glade dizelerine uygulamanın yeniden
  açılmasıyla yansır; `--dil` ve sistem dili ilk açılışta doğru çalışır.
