@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo DualCaption - first-time setup for Python 3.12 x64
where py >nul 2>nul
if errorlevel 1 (
  python -I -c "import sys; assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32" || goto :missing
  python -I -m venv .venv || goto :failed
) else (
  py -3.12 -I -m venv .venv || goto :missing
)
".venv\Scripts\python.exe" -I -m pip --isolated --disable-pip-version-check install --require-hashes --only-binary=:all: -r requirements.txt || goto :failed
".venv\Scripts\python.exe" -I -B -X utf8 dualcaption.py --build || goto :failed
echo Setup complete. Open Start.cmd to continue.
popd
pause
exit /b 0
:missing
echo Install Python 3.12 x64 with the Python launcher, then retry.
:failed
echo Setup failed. See README.md for help.
popd
pause
exit /b 1
