@echo off
rem Entry point for the To-Recomp launcher and for a command prompt: runs top.ps1 (no PowerShell policy change needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0top.ps1" %*
exit /b %ERRORLEVEL%
