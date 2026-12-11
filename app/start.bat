@echo off
rem One-click start (ASCII only). chcp 65001 keeps Chinese logs readable.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] .venv not found. Run: py -3.12 -m venv .venv
  echo         then: .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)
set PYTHONUTF8=1
echo Starting http://127.0.0.1:8000  (API docs: /docs)
".venv\Scripts\python.exe" run.py --port 8000
pause
