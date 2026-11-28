@echo off
rem Instala o The Gazette neste computador (rode uma vez)
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 windows\instalar.py
) else (
    python windows\instalar.py
)
