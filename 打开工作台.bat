@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\anaconda3\python.exe" set "PY=%LOCALAPPDATA%\anaconda3\python.exe"
if not defined PY (
  echo.
  echo [!] Python not found on this computer. Tell Claude, or install Python 3 from python.org.
  pause
  exit /b 1
)
echo Using Python: %PY%
if not exist "data\workbench.db" %PY% wb.py import 试跑任务.csv --project 工作台试跑 --name 第一次真出图
start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8765"
%PY% review_server.py
pause
