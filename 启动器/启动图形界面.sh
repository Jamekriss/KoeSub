#!/usr/bin/env sh
# KoeSub 跨平台图形界面启动脚本（Linux / macOS）
# 用法：在终端运行  sh 启动器/启动图形界面.sh
# 或双击（macOS 首次需在「系统设置 → 隐私与安全性」允许）
DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$DIR" || exit 1

if [ -x "env/bin/python" ]; then
    PY="env/bin/python"
elif [ -x "env/bin/python3" ]; then
    PY="env/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    PY="python3"
else
    echo "[KoeSub] 未找到 Python 3，请先安装 Python 3.11+（Linux 还需 python3-tk）。"
    echo "详见 docs/USAGE.md"
    exit 1
fi

exec "$PY" "启动器/KoeSub_GUI.py" "$@"