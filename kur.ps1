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

& $py -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Python'da tkinter yok. Python kurulumunu 'Modify' ile açıp 'tcl/tk and IDLE' seçeneğini işaretle." -ForegroundColor Red
  exit 1
}

# 2) Kamera kütüphanesi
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

# 3) Açıksa eski sürümü kapat, dosyaları kalıcı yere kopyala
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -like '*ders_sayaci.pyw*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force -Path $dst | Out-Null
foreach ($f in @("ders_sayaci.pyw", "face_detection_yunet_2023mar.onnx", "object_detection_nanodet_2022nov.onnx", "ders_sayaci.ico")) {
  Copy-Item (Join-Path $src $f) -Destination $dst -Force
}

# 4) Telefon bağlantısı için adb (Google'ın resmi Android platform-tools paketi)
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

# 5) Kısayollar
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
