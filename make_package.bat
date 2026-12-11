@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\package\make_package.ps1" %*
pause
