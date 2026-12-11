@echo off
rem Fill / change the API Key later (does not print the key back).
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0.."
if not exist "app\.venv\Scripts\python.exe" (
  echo  [!] Run start.bat first (it creates the environment).
  pause
  exit /b 1
)
echo  Current config:
"app\.venv\Scripts\python.exe" scripts\setup_env.py --show
echo.
echo  Paste your API Key (starts with sk-):
set "KEY="
set /p "KEY=> "
if not defined KEY (
  echo  Nothing entered, exit.
  pause
  exit /b 0
)
echo  Base URL - press Enter for https://api.deepseek.com/v1
set "BASE="
set /p "BASE=> "
echo  Model - press Enter for deepseek-chat
set "MODEL="
set /p "MODEL=> "
"app\.venv\Scripts\python.exe" scripts\setup_env.py --key "%KEY%" --base "%BASE%" --model "%MODEL%"
echo.
echo  Restart start.bat to take effect.
pause
