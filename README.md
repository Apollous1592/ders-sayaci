# ⏱️ Ders Sayacı

Bilgisayarda ders çalışırken **gerçekten çalıştığın süreyi** ölçen küçük bir Windows uygulaması.

Normal bir kronometre, YouTube'a kaydığında da saymaya devam eder. Ders Sayacı ise sadece senin "çalışma" diye işaretlediğin pencerelerde sayar: ders PDF'i, Moodle sekmesi, MATLAB… Başka bir şeye geçtiğin an durur, geri döndüğünde kaldığı yerden devam eder.

İstersen kamerayla ara ara kontrol de eder: elinde telefon görürse sayacı durdurur ve seni uyarır. Deftere yazarken başını eğmen sorun değil, sadece telefona bakınca durur.

<p align="center"><img src="ikon.png" width="96" alt="Ders Sayacı ikonu"></p>

## Neler yapıyor?

- **Sadece çalışma pencerelerinde sayar.** Bir programın tamamını (ör. PDF okuyucu) ya da tek bir tarayıcı sekmesini (ör. "Anten hafta 3") işaretleyebilirsin.
- **Kısayolla tek tuşta işaretleme.** Çalıştığın sayfadayken `Ctrl+Alt+F8`'e basman yeterli.
- **Boşta kalınca durur.** Birkaç dakika klavyeye ve fareye dokunmazsan sayaç durur. Ders videosu izlerken durmasın diye o sayfayı "video" olarak işaretleyebilirsin.
- **Kamera kontrolü (isteğe bağlı).** Belirli aralıklarla birkaç saniye kameraya bakar. Elinde telefon görürse ya da masada değilsen o anın süresini geri alır ve uyarı verir.
- **Telefon bağlantısı (isteğe bağlı).** Telefon USB kablosuyla bağlıyken kilidini açtığın an sayaç durur, kilitleyince devam eder.
- **Günlük hedef ve istatistik.** Bugün neye ne kadar çalıştığını ve son 7 günü gösterir.
- **Mini sayaç.** Ekranın köşesinde hep üstte duran küçük bir sayaç. Sayarken yeşil, durunca gri.

## Kurulum

Bilgisayarında **Python 3.8 veya üstü** kurulu olmalı. Yoksa [python.org](https://www.python.org/downloads/)'dan kur ve kurulumda **"Add python.exe to PATH"** kutusunu işaretle.

1. Bu sayfada sağ üstteki **Code → Download ZIP** ile dosyaları indir ve zip'i çıkar.
2. **`KUR.bat`** dosyasına çift tıkla.
3. Bitti. Masaüstünde **Ders Sayacı** simgesi çıkar.

`KUR.bat` şunları yapar: kamera için gereken `opencv-python` kütüphanesini kurar, programı `%LOCALAPPDATA%\Programs\DersSayaci` klasörüne kopyalar, masaüstüne ve Başlat menüsüne kısayol ekler. İstersen bilgisayar açılınca otomatik başlamasını da ayarlar.

> Windows "bilinmeyen yayımcı" uyarısı verirse **Ek bilgi → Yine de çalıştır** de.

Kurulum yapmadan denemek istersen `ders_sayaci.pyw` dosyasına çift tıklaman da yeterli. Bu durumda kamera özelliği için `pip install opencv-python` komutunu kendin çalıştırman gerekir.

## Kullanım

### 1. Çalışma pencerelerini işaretle

İki yolu var:

- **Kısayolla (en pratiği):** Çalışacağın sayfaya geç ve tuşa bas. Bip sesi gelir. Aynı tuşa tekrar basarsan listeden çıkar.

  | Kısayol | Ne yapar |
  |---|---|
  | `Ctrl+Alt+F8` | Bu sayfayı / sekmeyi ekler veya çıkarır |
  | `Ctrl+Alt+F9` | Bu programın tamamını ekler veya çıkarır |
  | `Ctrl+Alt+F10` | Mola ver / devam et |

- **Listeden:** "Açık pencereler" sekmesinde ☐ kutucuklarına tıkla. **Sayfa** sadece o sekme veya dosya demek, **Uygulama** programın tamamı demek.

> 💡 Tarayıcıda sadece o an açık olan sekme görünür. Başka bir sekmeyi eklemek için o sekmeye geçip `Ctrl+Alt+F8`'e bas.

### 2. Gerekirse ince ayar yap

"Çalışma listesi" sekmesinde:

- Bir satıra **çift tıklayarak** anahtar kelimeyi kısaltabilirsin. Mesela başlığı sürekli değişen bir site için sadece `Moodle` yaz.
- Program adına `*` yazarsan, başlığında o kelime geçen **her pencere** sayılır. Mesela `*` + `Anten`.
- **Video** kutusunu işaretlersen, o sayfada hiç dokunmasan da sayaç çalışmaya devam eder.

### 3. Kamera kontrolünü aç (isteğe bağlı)

"Kamera" sekmesinde:

1. **Canlı test**'e bas ve telefonu eline al. Telefonun etrafında kırmızı bir kutu ve "TELEFON GORULDU" yazısı çıkmalı.
2. **Kamerayla kontrol et** kutusunu işaretle.

Varsayılan olarak 3 dakikada bir, 20 saniye boyunca bakar. Elinde telefon görürse ya da masada kimse yoksa:

- o 20 saniye sayaçtan geri alınır,
- sayaç durur ve bir uyarı çıkar,
- telefonu bırakıp çalışmaya döndüğünde sayaç kendiliğinden devam eder.

İki mod var:

| Mod | Ne zaman durur |
|---|---|
| **Sadece telefon** (önerilen) | Görüntüde telefon varsa. Deftere eğilmek sorun değil. |
| **Kafa açısı + telefon** | Ekrana bakmadığın her an. Önce **Kalibre et**'e basıp 5 saniye normal şekilde ekrana bakman gerekir. |

### 4. Telefonu bağla (isteğe bağlı)

Telefonu kameranın görmediği yerde tutsan bile yakalamak için. Telefonun kilidini açtığın an sayaç durur, kilitleyince devam eder. Phone Link telefonun ekran durumunu başka programlara vermediği için iki yol var.

**USB kablosuyla (önerilen, telefona uygulama kurmak gerekmez):**

1. Telefonda **Ayarlar → Telefon hakkında → Yapım numarası**'na 7 kez dokun. Samsung'da bu, "Yazılım bilgileri" altında. Geliştirici seçenekleri açılır.
2. **Ayarlar → Geliştirici seçenekleri → USB hata ayıklama**'yı aç.
3. Kabloyu tak. Telefonda çıkan soruda **Bu bilgisayara her zaman izin ver**'i işaretleyip **İzin ver** de.
4. Uygulamada "Telefon" sekmesinde kutuyu işaretle. Durum satırında **bağlı ✔** görünce hazırsın.

Bilgisayar telefona 2 saniyede bir "ekranın ve kilidin açık mı?" diye sorar. Bunun için gereken `adb` aracını `KUR.bat` Google'ın resmi sitesinden indirir.

**Wi-Fi üzerinden (MacroDroid ile):** Telefona MacroDroid kurup iki makro yaparsın. Birincisi "Cihaz kilidi açıldı" olunca bir HTTP isteği, ikincisi "Ekran kapalı" olunca başka bir HTTP isteği gönderir. Gerekli adresler uygulamanın "Telefon" sekmesinde yazıyor. Telefon ve bilgisayar aynı Wi-Fi'da olmalı.

## Gizlilik

- Kamera görüntüsü **hiçbir yere kaydedilmez ve gönderilmez.** Kareler anlık olarak işlenip atılır.
- Kamera sadece kontrol sırasında açılır, o sırada kameranın ışığı yanar.
- Telefondan sadece "ekran açık mı, kilitli mi" bilgisi okunur; mesajlarına, fotoğraflarına vb. bakılmaz. Hiçbir şey internete gönderilmez.
- Tüm veriler senin bilgisayarında kalır: `%APPDATA%\DersSayaci\veri.json`

## Nasıl çalışıyor?

Teknik merak edenler için:

- **Pencere takibi:** Saniyede bir, Windows API ile öndeki pencerenin program adını ve başlığını okur. Tarayıcılar aktif sekmenin adını pencere başlığına yazdığı için sekme bazında ayırmak mümkün oluyor. Ek kütüphane gerekmez, sadece `ctypes` kullanılıyor.
- **Boşta kalma:** `GetLastInputInfo` ile son klavye veya fare hareketinden bu yana geçen süreye bakar.
- **Telefonu görme:** [NanoDet](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) adlı küçük bir nesne tanıma modeli (3.8 MB) her karede "kişi" ve "cep telefonu" arar. Kontrol karelerinin %30'unda telefon görünürse ya da karelerin yarısından fazlasında masada kimse yoksa sayaç durur.
- **Kafa açısı (2. mod):** OpenCV'nin yüz bulucusu [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) yüzdeki 5 noktayı (gözler, burun, ağız köşeleri) bulur. Burnun gözlerle ağız arasındaki konumundan kafanın ne kadar eğildiği anlaşılır.
- **Telefon (USB):** `adb` ile 2 saniyede bir `dumpsys power` ve `dumpsys window` çıktısına bakılır. Ekran açık ve kilit açıksa telefon kullanımda sayılır.
- **Telefon (Wi-Fi):** Uygulama yerel ağda küçük bir web sunucusu açar (port 8765). MacroDroid `/acik` ya da `/kapali` adresine istek atınca sayaç durur ya da devam eder.
- **Arayüz:** Python'un hazır gelen `tkinter` kütüphanesi.

## Sınırlamalar

- Sadece **Windows** üzerinde çalışır.
- Kamera telefonu ancak **görüntüdeyse** fark eder. Telefonu masanın altında tutarsan göremez; bunun için telefon bağlantısını kullan.
- USB yolu sadece Android'de ve kablo takılıyken çalışır.
- Hesap makinesi gibi telefona benzeyen şeyler bazen telefon sanılabilir.
- Çok karanlık ortamda kamera seni göremeyebilir ve "masada değil" sayabilir.

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `ders_sayaci.pyw` | Uygulamanın kendisi |
| `KUR.bat` / `kur.ps1` | Tek tıkla kurulum |
| `object_detection_nanodet_2022nov.onnx` | Telefon ve kişi tanıma modeli (OpenCV Zoo, NanoDet-Plus, Apache 2.0) |
| `face_detection_yunet_2023mar.onnx` | Yüz bulma modeli (OpenCV Zoo, MIT lisansı) |
| `ders_sayaci.ico`, `ikon.png` | Uygulama ikonu |

## Kaldırma

1. `%LOCALAPPDATA%\Programs\DersSayaci` klasörünü sil.
2. Masaüstündeki ve Başlat menüsündeki kısayolu sil.
3. Verilerini de silmek istersen `%APPDATA%\DersSayaci` klasörünü sil.
