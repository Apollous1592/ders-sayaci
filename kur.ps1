$ErrorActionPreference = "Continue"
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$dst = Join-Path $env:LOCALAPPDATA "Programs\DersSayaci"
Write-Host ""
Write-Host "=== Ders Sayacı kurulumu ===" -ForegroundColor Green
Write-Host ""

# 1) Python'u bul
$py = $null
foreach ($c in @("py", "python", "python3")) {
  try {
    $out = & $c -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $out -and (Test-Path $out.Trim())) { $py = $out.Trim(); break }
  } catch {}
}
if (-not $py) {
  Write-Host "Python bulunamadı. python.org'dan kur ('Add python.exe to PATH' kutusunu işaretle), sonra KUR.bat'ı tekrar çalıştır." -ForegroundColor Red
  exit 1
}
Write-Host "Python: $py"
$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $py }

# 2) Arayüz kütüphanesi (pywebview, Windows'un kendi Edge WebView2 motorunu kullanır)
& $py -c "import webview" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Arayüz kütüphanesi (pywebview) kuruluyor..."
  & $py -m pip install --disable-pip-version-check pywebview
  if ($LASTEXITCODE -ne 0) { & $py -m pip install --user --disable-pip-version-check pywebview }
}
& $py -c "import webview" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "HATA: pywebview kurulamadı, uygulama açılamaz. İnternet bağlantını kontrol edip KUR.bat'ı tekrar çalıştır." -ForegroundColor Red
  exit 1
}
Write-Host "pywebview tamam." -ForegroundColor Green

# 3) Kamera kütüphanesi
& $py -c "import cv2; cv2.imshow" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Kamera kütüphanesi (opencv-python) kuruluyor, 1-2 dakika sürebilir..."
  & $py -m pip install --disable-pip-version-check opencv-python
  if ($LASTEXITCODE -ne 0) { & $py -m pip install --user --disable-pip-version-check opencv-python }
}
& $py -c "import cv2" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "UYARI: opencv kurulamadı; sayaç çalışır ama kamera özelliği kapalı kalır." -ForegroundColor Yellow
} else {
  Write-Host "opencv tamam." -ForegroundColor Green
}

# 3b) Video algılama (Windows ses karıştırıcısını okur)
& $py -c "import pycaw" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Video algılama kütüphanesi (pycaw) kuruluyor..."
  & $py -m pip install --disable-pip-version-check pycaw
  if ($LASTEXITCODE -ne 0) { & $py -m pip install --user --disable-pip-version-check pycaw }
}
& $py -c "import pycaw" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "UYARI: pycaw kurulamadı; videolar otomatik algılanmaz (Liste'deki Video düğmesi yine çalışır)." -ForegroundColor Yellow
}

# 4) Açıksa eski sürümü kapat, dosyaları kalıcı yere kopyala
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -like '*ders_sayaci.pyw*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force -Path $dst | Out-Null
foreach ($f in @("ders_sayaci.pyw", "face_detection_yunet_2023mar.onnx", "object_detection_nanodet_2022nov.onnx", "ders_sayaci.ico")) {
  Copy-Item (Join-Path $src $f) -Destination $dst -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $dst "ui") | Out-Null
Copy-Item (Join-Path $src "ui\index.html") -Destination (Join-Path $dst "ui") -Force

# 5) Telefon bağlantısı için adb (Google'ın resmi Android platform-tools paketi)
$adbLocal = Join-Path $dst "platform-tools\adb.exe"
if (-not (Test-Path $adbLocal) -and -not (Get-Command adb -ErrorAction SilentlyContinue)) {
  Write-Host "Telefon bağlantısı için Android platform-tools (adb) indiriliyor (~10 MB)..."
  try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = "SilentlyContinue"
    $zip = Join-Path $env:TEMP "platform-tools.zip"
    Invoke-WebRequest "https://dl.google.com/android/repository/platform-tools-latest-windows.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath $dst -Force
    Remove-Item $zip -ErrorAction SilentlyContinue
    Write-Host "adb tamam." -ForegroundColor Green
  } catch {
    Write-Host "UYARI: adb indirilemedi; USB ile telefon bağlantısı çalışmaz (Wi-Fi/MacroDroid yolu çalışır)." -ForegroundColor Yellow
  }
}

# 6) Kısayollar
$ws = New-Object -ComObject WScript.Shell
function Make-Link($path) {
  $l = $ws.CreateShortcut($path)
  $l.TargetPath = $pyw
  $l.Arguments = '"' + (Join-Path $dst "ders_sayaci.pyw") + '"'
  $l.WorkingDirectory = $dst
  $l.IconLocation = (Join-Path $dst "ders_sayaci.ico") + ",0"
  $l.Description = "Ders Sayacı"
  $l.Save()
}
Make-Link (Join-Path ([Environment]::GetFolderPath("Desktop")) "Ders Sayacı.lnk")
Make-Link (Join-Path ([Environment]::GetFolderPath("Programs")) "Ders Sayacı.lnk")
Write-Host "Masaüstü ve Başlat menüsü kısayolu oluşturuldu." -ForegroundColor Green

$ans = Read-Host "Bilgisayar açılınca otomatik başlasın mı? (E/H)"
if ($ans -match '^[eEyY]') {
  Make-Link (Join-Path ([Environment]::GetFolderPath("Startup")) "Ders Sayacı.lnk")
  Write-Host "Başlangıca eklendi."
}

Write-Host ""
Write-Host "Kurulum tamam! Masaüstündeki 'Ders Sayacı' simgesiyle açabilirsin." -ForegroundColor Green
Write-Host "Bu kurulum klasörünü artık silebilirsin."
Start-Process -FilePath $pyw -ArgumentList ('"' + (Join-Path $dst "ders_sayaci.pyw") + '"') -WorkingDirectory $dst
