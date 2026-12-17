@echo off
rem Launch the xingce desktop client from source, no console window.
rem Keep this file ASCII-only; it resolves the project root via %~dp0.
setlocal
cd /d "%~dp0"

set "PYTHONUTF8=1"
if exist "%~dp0data\desktop-poc-deps\PySide6" set "PYTHONPATH=%~dp0data\desktop-poc-deps"

set "RUN="
if not defined RUN (
  where py >nul 2>nul && set "RUN=py -3.9"
)
if not defined RUN (
  where python >nul 2>nul && set "RUN=python"
)
if not defined RUN (
  echo [xc] Python not found. Install Python 3.9+ and retry.
  pause
  exit /b 1
)

%RUN% -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo [xc] PySide6 is missing. Run:
  echo      %RUN% -m pip install -r requirements-desktop.txt
  pause
  exit /b 1
)

set "PYW="
for /f "usebackq delims=" %%i in (`%RUN% -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"`) do set "PYW=%%i"

rem Prefer the formal data root (private imported papers) when present;
rem keep learning records in this repo's data dir either way.
set "ARGS="
if exist "%~dp0..\xc-data-root\questions" set ARGS=--root "%~dp0..\xc-data-root" --data-dir "%~dp0data"

if exist "%PYW%" (
  start "" "%PYW%" -m xc %ARGS%
) else (
  %RUN% -m xc %ARGS%
)
endlocal
