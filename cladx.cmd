@echo off
setlocal
set "HERE=%~dp0"
where py >nul 2>nul && (py -3 "%HERE%cladx.py" %*) || (python "%HERE%cladx.py" %*)
