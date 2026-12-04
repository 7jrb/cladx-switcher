@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0studio.pyw"
) else (
    python "%~dp0studio.pyw"
)
