@echo off
rem Builds dist\AuctionForever.exe. Run this from the "downloader" folder.
python -m pip install -r requirements-dev.txt || goto :error
python -m PyInstaller --onefile --windowed --name AuctionForever --hidden-import pystray._win32 run.py || goto :error
echo.
echo Done: dist\AuctionForever.exe
goto :eof
:error
echo Build failed.
exit /b 1
