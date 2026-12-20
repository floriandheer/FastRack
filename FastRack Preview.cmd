@echo off
setlocal
if not exist "C:\Python313\pythonw.exe" (
  echo This preview requires Python 3.13 with Tk in C:\Python313.
  pause
  exit /b 1
)
start "FastRack Preview" "C:\Python313\pythonw.exe" -I -S -B "%~dp0tests\windows_preview.py"
