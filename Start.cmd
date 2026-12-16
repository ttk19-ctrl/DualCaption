@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Please run Setup.cmd first.
  pause
  popd
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -I -B -X utf8 dualcaption.py
popd
