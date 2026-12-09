@echo off
REM ORION MEDIA - offline 43 s silent preview. No uploads, no publishing, no paid services.
setlocal
cd /d "%~dp0"

set "PY="
python --version >nul 2>&1 && set "PY=python"
if not defined PY py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
  echo [ERROR] Python 3.10+ not found. Install from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH", then open a new window.
  goto :fail
)

ffmpeg -version >nul 2>&1 || (
  echo [ERROR] ffmpeg not found. Run:  winget install --id Gyan.FFmpeg -e
  echo         then close this window and run render_preview.cmd again.
  goto :fail
)
ffprobe -version >nul 2>&1 || (
  echo [ERROR] ffprobe not found. Reinstall FFmpeg: winget install --id Gyan.FFmpeg -e
  goto :fail
)

echo.
echo [1/2] Running tests...
%PY% -m unittest discover -s tests || (
  echo [ERROR] Tests failed - video not rendered.
  goto :fail
)

echo.
echo [2/2] Rendering output\video.mp4 ...
%PY% render.py content\pilot.json output || (
  echo [ERROR] Render failed - see message above.
  goto :fail
)

echo.
echo [OK] output\video.mp4 is ready (SILENT PREVIEW, not for publication).
start "" "output\video.mp4"
pause
exit /b 0

:fail
pause
exit /b 1
