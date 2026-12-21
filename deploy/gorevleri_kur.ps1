<#
  Sunucu bilgisayarında BİR KEZ, yönetici PowerShell'de çalıştır:
    powershell -ExecutionPolicy Bypass -File C:\SoyluUretim\deploy\gorevleri_kur.ps1
  Yedeğin bir kopyası başka diske / ağ klasörüne de gitsin istersen:
    powershell -ExecutionPolicy Bypass -File C:\SoyluUretim\deploy\gorevleri_kur.ps1 -KopyaKlasoru 'D:\SoyluYedek'

  Kurdukları (tekrar çalıştırmak zararsızdır, var olanı günceller):
  1) "SoyluUretim API" görevi: bilgisayar açılınca, kimse oturum açmasa da API'yi başlatır
     (SYSTEM hesabıyla; kapanırsa sunucu_baslat.bat yeniden açar).
  2) "SoyluUretim Gece Yedegi" görevi: her gece -YedekSaati'nde gece_yedegi.ps1'i çalıştırır.
  3) Güvenlik duvarı: API portuna sadece yerel ağdan (aynı alt ağ) giriş izni.
  4) yedek ve gunluk klasörleri; SQL Server'ın yedek klasörüne yazma izni.
#>
param(
    [string]$YedekSaati   = '02:30',
    [string]$KopyaKlasoru = '',
    [string]$SqlServisi   = 'MSSQL$SQLEXPRESS'
)

$ErrorActionPreference = 'Stop'

$yonetici = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
            ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $yonetici) { throw 'Bu betiği "Yönetici olarak çalıştır" ile açılmış PowerShell''de çalıştır.' }

$kok      = Split-Path -Parent $PSScriptRoot          # C:\SoyluUretim
$backend  = Join-Path $kok 'backend'
$yedek    = Join-Path $kok 'yedek'
$gunluk   = Join-Path $kok 'gunluk'
$baslat   = Join-Path $PSScriptRoot 'sunucu_baslat.bat'
$yedekPs1 = Join-Path $PSScriptRoot 'gece_yedegi.ps1'

if (-not (Test-Path (Join-Path $backend '.venv\Scripts\python.exe'))) {
    throw "Python ortamı yok: $backend\.venv. Önce kurulum notundaki Python adımını yap."
}
if (-not (Test-Path (Join-Path $backend 'ayarlar.ini'))) {
    throw "$backend\ayarlar.ini yok. ayarlar.ini.ornek'i kopyalayıp düzenle."
}

# Port: ayarlar.ini [sunucu] port (yoksa 8000)
$port = 8000
$m = Select-String -Path (Join-Path $backend 'ayarlar.ini') -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -First 1
if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }

# --- Klasörler ve izin ---
foreach ($k in @($yedek, $gunluk)) { if (-not (Test-Path $k)) { New-Item -ItemType Directory -Path $k | Out-Null } }
# Gizli dosyaları ve yedekleri sadece Yöneticiler (*S-1-5-32-544) ve SYSTEM (*S-1-5-18) okuyabilsin:
# yedekte bütün veriler ve şifre özetleri, gizli_anahtar.txt'de oturum imza anahtarı var.
# (SID ile yazıldı: Türkçe Windows'ta grup adı "Yöneticiler" olduğu için.)
$anahtar = Join-Path $backend 'gizli_anahtar.txt'
if (-not (Test-Path $anahtar)) {
    $b = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    [IO.File]::WriteAllText($anahtar, (($b | ForEach-Object { $_.ToString('x2') }) -join ''))
}
foreach ($d in @($anahtar, (Join-Path $backend 'ayarlar.ini'))) {
    & icacls $d /inheritance:r /grant:r '*S-1-5-32-544:(F)' '*S-1-5-18:(F)' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls başarısız: $d" }
}
# HTTPS sertifikasının özel anahtarı da sadece yöneticiler ve SYSTEM tarafından okunur.
$sertifika = Join-Path $backend 'sertifika'
if (Test-Path $sertifika) {
    & icacls $sertifika /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls başarısız: $sertifika" }
}
# BACKUP dosyasını SQL Server servisi yazar; onun hesabına yedek klasöründe değiştirme izni ver.
& icacls $yedek /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' "NT Service\$($SqlServisi):(OI)(CI)M" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "icacls başarısız. SQL servis adı doğru mu? ($SqlServisi)" }

$sistem = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest

# --- 1) API görevi ---
$ayarApi = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
           -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew `
           -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$tetikApi = New-ScheduledTaskTrigger -AtStartup
$tetikApi.Delay = 'PT30S'   # açılışta SQL Server'ın kalkmasına 30 sn fırsat
$isApi = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$baslat`"" -WorkingDirectory $backend
Register-ScheduledTask -TaskName 'SoyluUretim API' -Action $isApi -Trigger $tetikApi -Principal $sistem `
    -Settings $ayarApi -Description 'Soylu Kalıp üretim API ve işçi sayfası' -Force | Out-Null
Write-Output "Görev kuruldu: SoyluUretim API (açılışta, port $port)"

# --- 2) Gece yedeği görevi ---
$arg = "-NoProfile -ExecutionPolicy Bypass -File `"$yedekPs1`" -Klasor `"$yedek`""
if ($KopyaKlasoru) { $arg += " -KopyaKlasoru `"$KopyaKlasoru`"" }
$ayarYedek = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries `
             -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
$tetikYedek = New-ScheduledTaskTrigger -Daily -At $YedekSaati
$isYedek = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
Register-ScheduledTask -TaskName 'SoyluUretim Gece Yedegi' -Action $isYedek -Trigger $tetikYedek -Principal $sistem `
    -Settings $ayarYedek -Description 'SoyluUretim veritabanı tam yedeği' -Force | Out-Null
Write-Output "Görev kuruldu: SoyluUretim Gece Yedegi (her gece $YedekSaati, klasör $yedek)"

# --- 3) Güvenlik duvarı: sadece yerel ağdan ---
$kural = 'SoyluUretim API'
Get-NetFirewallRule -DisplayName $kural -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $kural -Direction Inbound -Protocol TCP -LocalPort $port `
    -RemoteAddress LocalSubnet -Profile Domain, Private -Action Allow | Out-Null
Write-Output "Güvenlik duvarı: TCP $port yerel ağa açıldı (Özel/Etki alanı ağı)"
$genel = Get-NetConnectionProfile | Where-Object NetworkCategory -eq 'Public'
if ($genel) {
    $uyari = ("Ağ bağlantısı 'Ortak' (Public) görünüyor: '{0}'. İşçi tabletleri bağlanamaz. " +
              "Düzeltmek için: Set-NetConnectionProfile -InterfaceAlias '{1}' -NetworkCategory Private") -f `
              $genel[0].Name, $genel[0].InterfaceAlias
    Write-Warning $uyari
}

# --- API'yi şimdi başlat ---
Start-ScheduledTask -TaskName 'SoyluUretim API'
Write-Output "API başlatıldı. 30 sn sonra dene: http://localhost:$port/  (günlük: $gunluk\api.log)"
