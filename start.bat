@echo off
rem =====================================================================
rem  Meeting Minutes Assistant - one click start
rem  Steps: find Python 3.12 -^> create app\.venv -^> install deps
rem         -^> ask API Key (optional) -^> start server -^> open browser
rem  Note: uses goto/labels on purpose, avoids nested if(...) parsing.
rem =====================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "ROOT=%CD%"

echo.
echo  ==========================================
echo   Meeting Minutes Assistant  (T1 + T2)
echo  ==========================================
echo.

rem ---------- 1. find python ----------
set "PY="
where py >nul 2>nul
if not errorlevel 1 py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3.12"
if defined PY goto python_ok
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto python_ok
echo  [X] Python not found.
echo      Install Python 3.12:  winget install -e --id Python.Python.3.12
echo      Then run this file again.
pause
exit /b 1

:python_ok
echo  [OK] Python: %PY%

rem ---------- 2. venv ----------
if exist "app\.venv\Scripts\python.exe" goto venv_ok
echo  [..] Creating virtual environment (first run, about 10s)
%PY% -m venv app\.venv
if errorlevel 1 goto venv_fail

:venv_ok
echo  [OK] venv: app\.venv

rem ---------- 3. dependencies ----------
if exist "app\.venv\.deps_ok" goto deps_ok
echo  [..] Installing dependencies (first run, 1-3 min)
"app\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r app\requirements.txt
if not errorlevel 1 goto deps_mark
echo  [..] Retry with Tsinghua mirror
"app\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -i https://pypi.tuna.tsinghua.edu.cn/simple -r app\requirements.txt
if errorlevel 1 goto deps_fail

:deps_mark
echo ok> "app\.venv\.deps_ok"

:deps_ok
echo  [OK] dependencies

if exist "app\.venv\.asr_ok" goto asr_done
echo  [..] Installing voice module (optional, ~200MB, 3-5 min)
"app\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r app\requirements-asr.txt
if not errorlevel 1 goto asr_mark
echo  [..] Retry voice module with Tsinghua mirror
"app\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -i https://pypi.tuna.tsinghua.edu.cn/simple -r app\requirements-asr.txt
if errorlevel 1 goto asr_fail
:asr_mark
echo ok> "app\.venv\.asr_ok"
goto asr_done
:asr_fail
echo  [!!] voice module skipped - text features still work
echo       install later: app\.venv\Scripts\python.exe -m pip install -r app\requirements-asr.txt
:asr_done

rem ---------- 4. API key ----------
if exist "app\.env" goto env_ok
copy /y "app\.env.example" "app\.env" >nul
echo  [OK] created app\.env from .env.example

:env_ok
"app\.venv\Scripts\python.exe" scripts\setup_env.py --check >nul 2>nul
if not errorlevel 2 goto key_ok
echo.
echo  No API Key yet. The app still runs in offline "rule mode".
echo  Paste your API Key now (starts with sk-), or press Enter to skip:
set "KEY="
set /p "KEY=> "
if not defined KEY goto key_skip
"app\.venv\Scripts\python.exe" scripts\setup_env.py --key "%KEY%"
goto key_ok

:key_skip
echo  [OK] skipped - rule mode (mock). Add a key later: scripts\set_key.bat

:key_ok
echo.
echo  Starting http://127.0.0.1:8000   (API docs: http://127.0.0.1:8000/docs)
echo  Press Ctrl+C to stop.
echo.

rem ---------- 5. run ----------
start "" http://127.0.0.1:8000
set PYTHONUTF8=1
"app\.venv\Scripts\python.exe" app\run.py --port 8000
pause
exit /b 0

:venv_fail
echo  [X] Failed to create venv. If python.exe is locked, close other copies first.
pause
exit /b 1

:deps_fail
echo  [X] pip install failed. Check network / proxy, then run this file again.
pause
exit /b 1
