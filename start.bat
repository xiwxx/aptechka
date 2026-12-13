@echo off
chcp 65001 >nul
title Capsula server
cd /d "%~dp0"

echo ============================================
echo   Capsula — запуск локального сервера
echo ============================================
echo.

REM Ставим зависимости, только если их нет
python -c "import fastapi, uvicorn" 2>nul
if errorlevel 1 (
    echo Устанавливаю зависимости...
    pip install -r requirements.txt
)

echo Сервер запускается: http://localhost:8000
echo Остановить: закрыть это окно или Ctrl+C
echo.
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
