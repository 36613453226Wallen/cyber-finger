@echo off
chcp 65001 >nul
REM 电脑连点器 · cyber-finger 桌面版 —— Windows 一键启动
setlocal

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 未检测到 Python，请先到 https://www.python.org/downloads/ 安装 Python 3.8+。
  echo 安装时请勾选 "Add Python to PATH"。
  pause
  exit /b 1
)

echo 正在检查/安装依赖（pynput）...
python -m pip install --disable-pip-version-check -q -r requirements.txt

echo 启动中...
python main.py

if errorlevel 1 pause
endlocal
