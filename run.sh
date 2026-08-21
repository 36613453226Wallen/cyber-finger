#!/usr/bin/env bash
# 电脑连点器 · cyber-finger 桌面版 —— macOS / Linux 启动脚本
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[错误] 未检测到 python3，请先安装 Python 3.8+。"
  exit 1
fi

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
  echo "[提示] 未检测到 tkinter。"
  echo "  Ubuntu/Debian: sudo apt-get install -y python3-tk"
  echo "  Fedora:        sudo dnf install -y python3-tkinter"
  echo "  macOS:         官方 python.org 安装包已内置 tkinter"
  exit 1
fi

echo "正在检查/安装依赖（pynput）..."
python3 -m pip install --disable-pip-version-check -q -r requirements.txt || true

echo "启动中..."
exec python3 main.py
