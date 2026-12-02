@echo off
rem Double-click this file to update AuctionForever.exe in this folder.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Update-AuctionForever.ps1" %*
echo.
pause
