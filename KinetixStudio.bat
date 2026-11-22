@echo off
rem Double-click to open Kinetix Studio Home in your browser. Keep this window open.
cd /d "%~dp0"
where uv >nul 2>nul || (
  echo uv is not installed. Get it in one line: https://docs.astral.sh/uv/getting-started/installation/
  pause
  exit /b 1
)
uv run kinetix studio %*
if errorlevel 1 pause
