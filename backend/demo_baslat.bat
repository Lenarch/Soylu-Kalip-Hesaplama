@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo Ilk calistirma: gerekli paketler kuruluyor, bir kac dakika surebilir...
  python -m venv .venv || (echo Python bulunamadi. python.org'dan Python 3.11+ kurun. & pause & exit /b 1)
  .venv\Scripts\python -m pip install --quiet fastapi "uvicorn[standard]" jinja2 python-multipart
)
.venv\Scripts\python demo.py
pause
