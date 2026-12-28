# -*- coding: utf-8 -*-
"""Python 虚拟环境健康检查（纯标准库，可被任意 Python 3.8+ 运行）。

解决的问题：
  Windows 下 venv 的 Scripts\\python.exe 只是一个 launcher stub，启动时会读
  上层 pyvenv.cfg 的 home 去找"创建这个 venv 时"的那套基础 Python 及 DLL。
  把整个项目（连同 env）拷到另一台电脑后，home 指向的路径不存在，于是
  python.exe 一启动就报：
      No Python at '"<创建 venv 时的基础 Python 路径>\\python.exe"'
  返回码 103。venv 天生不能跨机器/跨目录复制，必须在本机重建。

本模块提供：
  - venv_status(py_path)  : 检查某个 python.exe 是否真的能跑，并给出原因
  - resolve_python(base)  : 按 KOESUB_PYTHON -> 项目 env -> 系统 python 找可用解释器
  - diagnose(base)        : 人类可读的全环境诊断报告
  - repair_hint()         : 统一的中文修复指引

命令行自检：
    python init/env_check.py            # 打印诊断；全部正常返回 0，否则返回 1
    python init/env_check.py --json     # 输出 JSON
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name.lower() == "init" else HERE
IS_WIN = sys.platform.startswith("win")


def repair_hint() -> str:
    return (
        "修复方法（二选一）：\n"
        "  1) 推荐：删除项目根目录下的 env 文件夹（以及 env_cohere、"
        "init\\flowocr_runtime\\venv，如果存在），然后在本机运行：\n"
        "       scripts\\setup_env.bat\n"
        "     让它按你本机 Python 重新创建虚拟环境并安装依赖。\n"
        "  2) 应急：如果你本机已装好带全部依赖的 Python 3.11，可设置环境变量\n"
        "       KOESUB_PYTHON=<你本机 python.exe 的完整路径>\n"
        "     绕过项目自带 env。\n"
        "  注意：Python 虚拟环境不能跨电脑拷贝，pyvenv.cfg 里的 home 写死了"
        "原来那台电脑的 Python 路径。"
    )


def _read_cfg(cfg: Path) -> dict:
    out = {}
    try:
        for line in cfg.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip().lower()] = v.strip()
    except Exception:
        pass
    return out


def venv_status(py_path) -> dict:
    """检查一个 python.exe 能否真正启动；返回结构化结果。"""
    p = Path(py_path) if py_path else None
    res = {
        "path": str(p) if p else "",
        "exists": False,
        "usable": False,
        "is_venv": False,
        "home": "",
        "home_ok": True,
        "error": "",
    }
    if p is None or not p.is_file():
        res["error"] = "解释器文件不存在"
        return res
    res["exists"] = True

    # 检查 pyvenv.cfg：Scripts/python.exe 的上级目录，或 bin/python 的上级目录
    cfg = None
    for parent in (p.parent, p.parent.parent):
        c = parent / "pyvenv.cfg"
        if c.is_file():
            cfg = c
            break
    if cfg is not None:
        res["is_venv"] = True
        info = _read_cfg(cfg)
        home = info.get("home", "")
        res["home"] = home
        if home:
            home_p = Path(home)
            # Windows: home 下应有 python.exe（或 python3.dll）；POSIX: home/bin/python*
            if IS_WIN:
                home_candidates = [home_p / "python.exe", home_p / "python3.dll"]
                found = any(x.is_file() for x in home_candidates)
            else:
                found = (home_p / "bin" / "python3").exists() or any(
                    (home_p / "bin").glob("python3.*")
                ) if (home_p / "bin").is_dir() else False
            res["home_ok"] = bool(found)
            if not found:
                res["error"] = (
                    f"pyvenv.cfg 指向的基础 Python 不存在：{home}\n"
                    f"  （配置文件：{cfg}）\n"
                    f"  这通常是因为把 env 从别的电脑拷了过来，venv 不能跨机器使用。"
                )
                return res

    # 真正执行一次，抓 No Python at ... / 缺 DLL / 返回码 103 等情况
    try:
        r = subprocess.run(
            [str(p), "-c", "import sys"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if r.returncode == 0:
            res["usable"] = True
        else:
            tail = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
            msg = tail[-1] if tail else f"退出码 {r.returncode}"
            res["error"] = f"解释器启动失败（退出码 {r.returncode}）：{msg}"
    except subprocess.TimeoutExpired:
        res["error"] = "解释器启动超时（15 秒）"
    except Exception as e:
        res["error"] = f"解释器调用异常：{e}"
    return res


def resolve_python(base=None, include_system: bool = True):
    """返回 (Path | None, 诊断信息 dict)。

    优先级：KOESUB_PYTHON > 项目 env > 系统 python。
    关键：env 的文件存在但坏掉时，不静默回退，而是把诊断返回给调用方，
    让他弹窗给出明确修复指引（否则只会看到晦涩的 No Python at ... 103）。
    """
    root = Path(base) if base else ROOT
    ov = os.environ.get("KOESUB_PYTHON", "").strip().strip('"')
    env_py = root / "env" / "Scripts" / "python.exe"
    if IS_WIN:
        env_cands = [env_py]
    else:
        env_cands = [root / "env" / "bin" / "python", root / "env" / "bin" / "python3"]

    diag = {
        "override": None,
        "env": None,
        "chosen": None,
        "blocked_env": None,   # env 存在但坏掉 → 需要提示用户重建
    }

    if ov:
        st = venv_status(ov)
        diag["override"] = st
        if st["usable"]:
            diag["chosen"] = Path(ov)
            return diag["chosen"], diag

    for c in env_cands:
        st = venv_status(c)
        diag["env"] = st
        if st["usable"]:
            diag["chosen"] = c
            return diag["chosen"], diag
        if st["exists"]:
            diag["blocked_env"] = st
            # 存在但坏：不要静默回退到系统 python（它多半没装项目依赖），
            # 直接把阻塞信息交回上层提示重建。
            return None, diag

    if include_system:
        for name in ("python", "python3", "py"):
            found = shutil.which(name)
            if found:
                st = venv_status(found)
                if st["usable"]:
                    diag["chosen"] = Path(found)
                    return diag["chosen"], diag
    return None, diag


def diagnose(base=None) -> dict:
    """全环境诊断：主 env、env_cohere、FlowOCR venv，以及最终选用的解释器。"""
    root = Path(base) if base else ROOT
    py, info = resolve_python(root)
    envs = {}
    for name, rel in (
        ("env", "env"),
        ("env_cohere", "env_cohere"),
        ("flowocr_venv", "init/flowocr_runtime/venv"),
    ):
        d = root / rel
        if IS_WIN:
            exe = d / "Scripts" / "python.exe"
        else:
            exe = d / "bin" / "python"
        if not exe.is_file():
            envs[name] = {"path": str(exe), "exists": False, "usable": False,
                          "error": "未安装（可选）" if name != "env" else "未安装（必须）"}
        else:
            envs[name] = venv_status(exe)
    return {
        "root": str(root),
        "chosen_python": str(py) if py else None,
        "override": info["override"],
        "blocked_env": info["blocked_env"],
        "envs": envs,
        "all_required_ok": bool(py) and envs["env"]["usable"],
        "repair_hint": repair_hint(),
    }


def format_report(d: dict) -> str:
    lines = ["KoeSub 运行环境自检", "=" * 56, f"项目根目录：{d['root']}", ""]
    for name, st in d["envs"].items():
        tag = {"env": "主环境", "env_cohere": "Cohere 环境", "flowocr_venv": "FlowOCR 环境"}[name]
        status = "OK" if st["usable"] else ("未安装" if not st["exists"] else "损坏")
        lines.append(f"[{status}] {tag}：{st['path']}")
        if st.get("home"):
            lines.append(f"       home = {st['home']}")
        if st.get("error") and st["exists"]:
            lines.append(f"       {st['error']}")
    lines.append("")
    lines.append(f"当前选用解释器：{d['chosen_python'] or '（无可用解释器）'}")
    if d["all_required_ok"]:
        lines.append("\n结论：环境正常，可以运行。")
    else:
        lines.append("\n结论：环境不可用，需要修复。")
        lines.append(d["repair_hint"])
    return "\n".join(lines)


if __name__ == "__main__":
    rep = diagnose()
    if "--json" in sys.argv:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))
    raise SystemExit(0 if rep["all_required_ok"] else 1)
