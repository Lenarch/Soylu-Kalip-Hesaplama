@echo off
rem Soylu Kalip uretim API'sini baslatir; kapanirsa 10 saniye sonra yeniden acar.
rem Bilgisayar acilinca "SoyluUretim API" zamanlanmis gorevi bunu calistirir.
rem Port ve veritabani baglantisi backend\ayarlar.ini dosyasindan okunur.
chcp 65001 >nul
setlocal
set "BACKEND=%~dp0..\backend"
set "GUNLUK=%~dp0..\gunluk"
if not exist "%GUNLUK%" mkdir "%GUNLUK%"
cd /d "%BACKEND%"

:dongu
rem Gunluk 20 MB'i gecerse eskisini .eski yap (en fazla iki dosya kalir)
for %%F in ("%GUNLUK%\api.log") do if %%~zF GTR 20000000 move /y "%GUNLUK%\api.log" "%GUNLUK%\api.eski.log" >nul
echo %date% %time% API baslatiliyor >> "%GUNLUK%\api.log"
".venv\Scripts\python.exe" -c "import uvicorn; from app import config; uvicorn.run('app.main:app', host='0.0.0.0', port=config.PORT, **config.ssl_ayarlari())" >> "%GUNLUK%\api.log" 2>&1
echo %date% %time% API kapandi (cikis kodu %errorlevel%), 10 sn sonra yeniden aciliyor >> "%GUNLUK%\api.log"
rem (timeout komutu gorev altinda calismaz; ping ile 10 sn beklenir)
ping -n 11 127.0.0.1 >nul
goto dongu
