@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Please run Setup.cmd first.
  pause
  popd
  exit /b 1
)
".venv\Scripts\python.exe" -I -B -X utf8 dualcaption.py --check
set "rc=%errorlevel%"
popd
pause
exit /b %rc%
