# ⏱️ Ders Sayacı

Bilgisayarda ders çalışırken **gerçekten çalıştığın süreyi** ölçen bir Windows uygulaması.

Normal bir kronometre, YouTube'a kaydığında da saymaya devam eder. Ders Sayacı ise sadece senin "çalışma" diye işaretlediğin pencerelerde sayar: ders PDF'i, Moodle sekmesi, MATLAB… Başka bir şeye geçtiğin an durur, geri döndüğünde kaldığı yerden devam eder.

Pomodoro gibi molalı modlarda da aynı mantık geçerli: 25 dakikalık odak, gerçekten çalıştığın 25 dakikadır. İstersen kamerayla ya da telefonunu bağlayarak telefona daldığında sayacı durdurur.

<p align="center"><img src="ekran/sayac.png" width="760" alt="Sayaç ekranı: Pomodoro modunda 14:28 kalan odak süresi, bugün çalışılan 2 saat 23 dakika"></p>

## Neler yapıyor?

- **Sadece çalışma pencerelerinde sayar.** Bir programın tamamını (ör. PDF okuyucu) ya da tek bir tarayıcı sekmesini (ör. "Anten hafta 3") işaretleyebilirsin.
- **Üç mod.**
  - **Serbest:** sadece sayar.
  - **Pomodoro:** 25 dk odak, 5 dk mola, 4 turda bir 15 dk uzun mola.
  - **Özel:** kendi aralığın, mesela 50 dk odak ve 10 dk mola.
- **Odak süresi sadece çalışırken ilerler.** Başka pencereye geçince, boşta kalınca ya da telefona bakınca bekler.
- **Videoları kendisi anlar.** Çalıştığın sayfadan ses geliyorsa (ders videosu gibi) klavyeye dokunmasan da saymaya devam eder.
- **Mini sayaç.** Ekranın köşesinde hep üstte duran küçük sayaç. Üstündeki **+ Ekle** tuşuyla, o an çalıştığın sayfayı tek tıkla listeye ekleyebilirsin. Saat yazısından tutup istediğin yere sürükleyebilirsin; yeri hatırlanır. Üç boyutu var: küçük, orta, büyük.
- **Kısayollar.** Çalıştığın sayfadayken `Ctrl+Alt+F8`'e basman yeterli.
- **Kamera kontrolü (isteğe bağlı).** Ara ara birkaç saniye kameraya bakar. Elinde telefon görürse o anın süresini geri alır ve uyarır. Deftere eğilmek sorun değil.
- **Telefon bağlantısı (isteğe bağlı).** Telefon USB kablosuyla bağlıyken kilidini açtığın an sayaç durur.
- **İstatistik.** Bugün neye ne kadar çalıştığını, son 7 günü, biten odak turlarını ve hedefini kaç gün üst üste tutturduğunu gösterir.

<p align="center"><img src="ekran/mini.png" width="300" alt="Mini sayaç: 14:29 ve + Ekle tuşu"></p>

## Kurulum

Bilgisayarında **Python 3.9 veya üstü** kurulu olmalı. Yoksa [python.org](https://www.python.org/downloads/)'dan kur ve kurulumda **"Add python.exe to PATH"** kutusunu işaretle.

1. Bu sayfada sağ üstteki **Code → Download ZIP** ile dosyaları indir ve zip'i çıkar.
2. **`KUR.bat`** dosyasına çift tıkla.
3. Bitti. Masaüstünde **Ders Sayacı** simgesi çıkar.

`KUR.bat` şunları yapar:
- Arayüz için `pywebview`, kamera için `opencv-python`, video algılama için `pycaw` kütüphanelerini kurar.
- Telefon bağlantısı için Google'ın `adb` aracını indirir.
- Programı `%LOCALAPPDATA%\Programs\DersSayaci` klasörüne kopyalar.
- Masaüstüne ve Başlat menüsüne kısayol ekler. İstersen bilgisayar açılınca otomatik başlamasını da ayarlar.

Eski sürüm açıksa kapatıp günceller, verilerin silinmez.

> Windows "bilinmeyen yayımcı" uyarısı verirse **Ek bilgi → Yine de çalıştır** de.

Arayüz Windows'un kendi Edge WebView2 motorunu kullanır. Windows 10 ve 11'de genelde zaten kuruludur.

## Kullanım

### 1. Çalışma sayfalarını işaretle

Üç yolu var:

- **Mini sayaçtan:** Çalıştığın sayfadayken mini sayaçtaki **+ Ekle**'ye bas. Sayfa listedeyse tuş **Ekli ✓** gösterir; tekrar basınca listeden çıkar.
- **Kısayolla:** Çalışacağın sayfaya geç ve tuşa bas. Bip sesi gelir. Aynı tuşa tekrar basarsan listeden çıkar.

  | Kısayol | Ne yapar |
  |---|---|
  | `Ctrl+Alt+F8` | Bu sayfayı / sekmeyi ekler veya çıkarır |
  | `Ctrl+Alt+F9` | Bu programın tamamını ekler veya çıkarır |
  | `Ctrl+Alt+F10` | Durdurur / devam ettirir |
  | `Ctrl+Alt+F11` | Mini sayacı açar / kapatır |

- **Listeden:** "Pencereler" sayfasında **Bu sayfa** ya da **Tüm uygulama**'ya tıkla.

> 💡 Tarayıcıda sadece o an açık olan sekme görünür. Başka bir sekmeyi eklemek için o sekmeye geç.

"Liste" sayfasında kayıtları düzenleyebilirsin:

- Başlığı sürekli değişen bir site için anahtar kelimeyi kısalt, mesela sadece `Moodle` yaz.
- Program yerine `*` yazarsan, başlığında o kelime geçen **her pencere** sayılır. Mesela `*` + `Anten`.
- Sesli videolar kendiliğinden algılanır. **Video** düğmesini sadece sessiz videolar ya da sunumlar için aç; o zaman ses olmasa da sayar.

### 2. Modunu seç

Sayaç ekranının üstünden **Serbest**, **Pomodoro** ya da **Özel**'i seç. Süreleri **Ayarlar**'dan değiştirebilirsin.

- Odak süresi bitince "Mola zamanı" uyarısı çıkar ve mola geri sayımı başlar.
- Mola bitince sıradaki odak kendiliğinden başlar. İstersen Ayarlar'dan bunu kapatıp **Başla**'ya basmayı bekletebilirsin.
- **Molaya geç** ve **Molayı atla** ile turu erken bitirebilirsin, **+5 dk** ile odağı uzatabilirsin.
- Odak süresini değiştirirsen o ana kadar geçen süre korunur.

### 3. Kamera kontrolünü aç (isteğe bağlı)

"Kamera" sayfasında:

1. **Canlı test**'e bas ve telefonu eline al. Telefonun etrafında kırmızı bir kutu çıkmalı.
2. **Kamerayla kontrol et**'i aç.

Varsayılan olarak 3 dakikada bir, 20 saniye boyunca bakar. Elinde telefon görürse ya da masada kimse yoksa:

- o 20 saniye sayaçtan (ve odak süresinden) geri alınır,
- sayaç durur ve bir uyarı çıkar,
- telefonu bırakınca sayaç kendiliğinden devam eder.

| Mod | Ne zaman durur |
|---|---|
| **Sadece telefon görürse** (önerilen) | Görüntüde telefon varsa. Deftere eğilmek sorun değil. |
| **Ekrana bakmadığım her an** | Kafa açısına da bakar. Önce **Kalibre et**'e basıp 5 saniye normal şekilde ekrana bakman gerekir. |

### 4. Telefonu bağla (isteğe bağlı)

Telefonu kameranın görmediği yerde tutsan bile yakalamak için. Telefonun kilidini açtığın an sayaç durur, kilitleyince devam eder.

**USB kablosuyla (önerilen, telefona uygulama kurmak gerekmez):**

1. Telefonda **Ayarlar → Telefon hakkında → Yapım numarası**'na 7 kez dokun. Samsung'da bu, "Yazılım bilgileri" altında.
2. **Ayarlar → Geliştirici seçenekleri → USB hata ayıklama**'yı aç.
3. Kabloyu tak. Telefonda çıkan soruda **Bu bilgisayara her zaman izin ver**'i işaretleyip **İzin ver** de.
4. Uygulamada "Telefon" sayfasında anahtarı aç. Durum satırında **bağlı ✔** görünce hazırsın.

**Wi-Fi üzerinden (MacroDroid ile):** Telefona MacroDroid kurup iki makro yaparsın. Birincisi "Cihaz kilidi açıldı" olunca, ikincisi "Ekran kapalı" olunca bir HTTP isteği gönderir. Gerekli adresler uygulamanın "Telefon" sayfasında yazıyor.

<p align="center"><img src="ekran/istatistik.png" width="760" alt="İstatistik ekranı: son 7 günün çubuk grafiği ve bugünün dağılımı"></p>

## Gizlilik

- Kamera görüntüsü **hiçbir yere kaydedilmez ve gönderilmez.** Kareler anlık olarak işlenip atılır.
- Kamera sadece kontrol sırasında açılır, o sırada kameranın ışığı yanar.
- Telefondan sadece "ekran açık mı, kilitli mi" bilgisi okunur; mesajlarına ya da fotoğraflarına bakılmaz.
- Tüm veriler senin bilgisayarında kalır: `%APPDATA%\DersSayaci\veri.json`

## Nasıl çalışıyor?

Teknik merak edenler için:

- **Pencere takibi:** Saniyede bir, Windows API ile öndeki pencerenin program adını ve başlığını okur. Tarayıcılar aktif sekmenin adını pencere başlığına yazdığı için sekme bazında ayırmak mümkün oluyor.
- **Boşta kalma:** `GetLastInputInfo` ile son klavye veya fare hareketinden bu yana geçen süreye bakar.
- **Video algılama:** [pycaw](https://github.com/AndreMiras/pycaw) ile Windows ses karıştırıcısındaki programların ses seviyesi saniyede bir okunur. Öndeki program son 8 saniye içinde ses çıkardıysa video oynuyor sayılır ve boşta kalma kuralı uygulanmaz.
- **Arayüz:** Python tarafındaki motor saniyede bir çalışır. Arayüz (`ui/index.html`) [pywebview](https://pywebview.flowrl.com/) ile açılan pencerede durumu yarım saniyede bir okur. Mini sayaç ve uyarılar hep üstte duran ayrı pencerelerdir. Mini sayaç odağı çalmaz, bu yüzden tıklasan da çalıştığın sayfa öndeki pencere olarak kalır.
- **Telefonu görme:** [NanoDet](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) adlı küçük bir nesne tanıma modeli (3.8 MB) her karede "kişi" ve "cep telefonu" arar. Kontrol karelerinin %30'unda telefon görünürse ya da karelerin yarısından fazlasında masada kimse yoksa sayaç durur.
- **Kafa açısı (2. mod):** OpenCV'nin yüz bulucusu [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) yüzdeki 5 noktayı (gözler, burun, ağız köşeleri) bulur. Burnun gözlerle ağız arasındaki konumundan kafanın ne kadar eğildiği anlaşılır.
- **Telefon (USB):** `adb` ile 2 saniyede bir `dumpsys power` ve `dumpsys window` çıktısına bakılır. Ekran açık ve kilit açıksa telefon kullanımda sayılır.
- **Telefon (Wi-Fi):** Uygulama yerel ağda küçük bir web sunucusu açar (port 8765). MacroDroid `/acik` ya da `/kapali` adresine istek atınca sayaç durur ya da devam eder.

## Sınırlamalar

- Sadece **Windows** üzerinde çalışır.
- Kamera telefonu ancak **görüntüdeyse** fark eder. Telefonu masanın altında tutarsan göremez; bunun için telefon bağlantısını kullan.
- Hesap makinesi gibi telefona benzeyen şeyler bazen telefon sanılabilir.
- Çok karanlık ortamda kamera seni göremeyebilir ve "masada değil" sayabilir.
- USB yolu sadece Android'de ve kablo takılıyken çalışır.
- Video algılama sesi programa göre ayırır, sekmeye göre değil. Çalıştığın sayfa Opera'dayken başka bir Opera sekmesinde müzik çalıyorsa, o da video sayılır.

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `ders_sayaci.pyw` | Uygulamanın motoru (pencere takibi, modlar, kamera, telefon) |
| `ui/index.html` | Arayüz |
| `KUR.bat` / `kur.ps1` | Tek tıkla kurulum |
| `object_detection_nanodet_2022nov.onnx` | Telefon ve kişi tanıma modeli (OpenCV Zoo, NanoDet-Plus, Apache 2.0) |
| `face_detection_yunet_2023mar.onnx` | Yüz bulma modeli (OpenCV Zoo, MIT lisansı) |
| `ders_sayaci.ico`, `ikon.png` | Uygulama ikonu |
| `ekran/` | README'deki ekran görüntüleri |

Bir şey ters giderse ayrıntılar `%APPDATA%\DersSayaci\hata.log` dosyasına yazılır.

## Kaldırma

1. `%LOCALAPPDATA%\Programs\DersSayaci` klasörünü sil.
2. Masaüstündeki ve Başlat menüsündeki kısayolu sil.
3. Verilerini de silmek istersen `%APPDATA%\DersSayaci` klasörünü sil.
