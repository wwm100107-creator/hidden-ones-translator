@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   The Hidden Ones (YiRenZhiXia) - Screen Translator Setup
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11+ chua duoc cai dat hoac chua co trong PATH.
    echo Vui long tai Python 3.12 tai https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Dang tao moi truong ao (.venv)...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Khong the tao .venv.
        pause
        exit /b 1
    )
)

echo [2/4] Dang nang cap pip va cai thu vien giao dien + OCR...
".venv\Scripts\python.exe" -m pip install --no-input --upgrade pip
".venv\Scripts\python.exe" -m pip install --no-input PySide6 mss httpx Pillow opencv-python-headless numpy rapidocr-onnxruntime
if errorlevel 1 (
    echo [ERROR] Cai dat thu vien that bai.
    pause
    exit /b 1
)

echo [3/4] Dang cau hinh tang toc GPU DirectML (Windows 10/11)...
".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime >nul 2>nul
".venv\Scripts\python.exe" -m pip install --no-input onnxruntime-directml
if errorlevel 1 (
    echo [WARN] DirectML khong kha dung, quay ve ONNX Runtime CPU...
    ".venv\Scripts\python.exe" -m pip install --no-input onnxruntime
)

echo [4/4] Dang tao shortcut ngoai Desktop...
".venv\Scripts\python.exe" -X utf8 create_desktop_shortcut.py

echo.
echo ============================================================
echo   HOAN TAT! Ban co the mo app tu Desktop hoac chay
echo   Start_DichGame_Silent.vbs ngay bay gio.
echo ============================================================
pause
