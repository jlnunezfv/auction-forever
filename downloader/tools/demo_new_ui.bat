@echo off
rem Auction Forever - demo of the new layout (UX phase 1) on FICTITIOUS data.
rem Double-click this file. It builds a new demo folder with invented data
rem (empty game folders, preview marker) and starts the app on it in preview:
rem nothing of your real installation or of the game is read or written.
rem
rem Requirements: Python 3.12 or newer (python.org, "Add to PATH" or the "py"
rem launcher), then once, in the downloader folder:  pip install -r requirements.txt
rem
rem Options (from a command prompt):  demo_new_ui.bat --classic
rem                                   demo_new_ui.bat --prepare-only
rem                                   demo_new_ui.bat --sync-scenarios
rem                                   demo_new_ui.bat --folder "<demo folder>"
setlocal
cd /d "%~dp0.."
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install Python 3.12 or newer from python.org, then run
  echo   pip install -r requirements.txt
  echo in the folder %CD%
  pause
  exit /b 2
)
%PY% tools\demo_new_ui.py %*
set "RC=%ERRORLEVEL%"
echo.
echo The demo folder named above stays on disk; delete it when you are done.
pause
exit /b %RC%
