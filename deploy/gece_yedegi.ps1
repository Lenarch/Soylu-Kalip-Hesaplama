<#
  Soylu Kalıp üretim veritabanının gece yedeği.
  "SoyluUretim Gece Yedegi" zamanlanmış görevi her gece çalıştırır (gorevleri_kur.ps1 kurar).

  - SoyluUretim veritabanının TAM yedeğini alır (CHECKSUM ile), sonra yedeği doğrular (RESTORE VERIFYONLY).
  - Yedeği -KopyaKlasoru verildiyse oraya da kopyalar (başka disk / ağ klasörü; asıl koruma budur).
  - SaklaGun günden eski yedekleri siler, ama en yeni 7 yedek her zaman kalır.
  - Her çalışmayı <Klasor>\yedek.log dosyasına yazar. Hata olursa çıkış kodu 1 olur;
    Görev Zamanlayıcı'da "Son çalışma sonucu" 0x1 görünür.

  Elle denemek için (yönetici PowerShell):
    powershell -ExecutionPolicy Bypass -File C:\SoyluUretim\deploy\gece_yedegi.ps1
#>
param(
    [string]$Sunucu       = 'localhost\SQLEXPRESS',
    [string]$Veritabani   = 'SoyluUretim',
    [string]$Klasor       = 'C:\SoyluUretim\yedek',
    [string]$KopyaKlasoru = '',
    [int]$SaklaGun        = 30
)

$ErrorActionPreference = 'Stop'
$enAzKalan = 7

function Yaz([string]$mesaj) {
    $satir = '{0:yyyy-MM-dd HH:mm:ss}  {1}' -f (Get-Date), $mesaj
    Add-Content -Path (Join-Path $Klasor 'yedek.log') -Value $satir -Encoding UTF8
    Write-Output $satir
}

function Temizle([string]$yer) {
    $dosyalar = @(Get-ChildItem -Path $yer -Filter "$($Veritabani)_*.bak" -File |
                  Sort-Object LastWriteTime -Descending)
    $sinir = (Get-Date).AddDays(-$SaklaGun)
    foreach ($d in ($dosyalar | Select-Object -Skip $enAzKalan | Where-Object { $_.LastWriteTime -lt $sinir })) {
        Remove-Item -LiteralPath $d.FullName -Force
        Yaz "Eski yedek silindi: $($d.FullName)"
    }
}

try {
    if (-not (Test-Path $Klasor)) { New-Item -ItemType Directory -Path $Klasor | Out-Null }
    $dosya = Join-Path $Klasor ('{0}_{1:yyyy-MM-dd_HHmm}.bak' -f $Veritabani, (Get-Date))
    Yaz "Yedek başlıyor: $dosya"

    $baglanti = New-Object System.Data.SqlClient.SqlConnection(
        "Server=$Sunucu;Database=master;Integrated Security=True;Connect Timeout=30")
    $baglanti.Open()
    try {
        $komut = $baglanti.CreateCommand()
        $komut.CommandTimeout = 0   # büyük veritabanında süre sınırı olmasın
        $komut.Parameters.AddWithValue('@yol', $dosya) | Out-Null
        $komut.Parameters.AddWithValue('@ad', "$Veritabani gece yedegi") | Out-Null
        $komut.CommandText = "BACKUP DATABASE [$Veritabani] TO DISK = @yol WITH INIT, CHECKSUM, NAME = @ad;"
        $komut.ExecuteNonQuery() | Out-Null
        $komut.CommandText = 'RESTORE VERIFYONLY FROM DISK = @yol WITH CHECKSUM;'
        $komut.ExecuteNonQuery() | Out-Null
    } finally {
        $baglanti.Close()
    }
    $mb = [math]::Round((Get-Item $dosya).Length / 1MB, 1)
    Yaz "Yedek alındı ve doğrulandı ($mb MB)."

    if ($KopyaKlasoru) {
        if (-not (Test-Path $KopyaKlasoru)) { New-Item -ItemType Directory -Path $KopyaKlasoru | Out-Null }
        Copy-Item -LiteralPath $dosya -Destination $KopyaKlasoru -Force
        Yaz "Kopyalandı: $KopyaKlasoru"
        Temizle $KopyaKlasoru
    }
    Temizle $Klasor
    exit 0
}
catch {
    Yaz "HATA: $($_.Exception.Message)"
    exit 1
}
