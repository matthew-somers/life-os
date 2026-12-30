@echo off
setlocal
set "ROOT=%~dp0.."
if exist "%ROOT%\LifeOS.exe" (
  start "" "%ROOT%\LifeOS.exe" %*
  exit /b 0
)
if exist "%ROOT%\python\pythonw.exe" (
  start "" "%ROOT%\python\pythonw.exe" "%ROOT%\windows\lifeos_tray.pyw" %*
  exit /b 0
)
where pythonw.exe >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw.exe "%ROOT%\windows\lifeos_tray.pyw" %*
  exit /b 0
)
where python.exe >nul 2>&1
if %errorlevel%==0 (
  start "" python.exe "%ROOT%\server.py" --open
  exit /b 0
)
echo Python 3.10+ was not found. Install Python from https://www.python.org/ or use LifeOS-Setup.exe from GitHub Releases.
pause
exit /b 1
