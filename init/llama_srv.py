# -*- coding: utf-8 -*-
"""llama-server 单实例生命周期管理（全局唯一入口）。

背景：旧流程每次翻译都会新起一个 llama-server.exe；异常/中断后进程残留，
占着 2GB+ 显存，后续 MOSS 识别只能走 WDDM 共享内存分页，慢 20~40 倍。

本模块保证：
  1. 同一个端口、同一模型：直接复用已运行的实例，不再重复启动；
  2. 端口被旧模型/残留 llama-server 占用：先终止旧实例，等端口释放后再启动；
  3. 启动的服务挂到 Windows Job Object（KILL_ON_JOB_CLOSE）：即使主进程被强杀，
     子服务也会跟着退出，不再留下孤儿；
  4. 端口级文件锁：多进程同时启动时串行检查，避免并发重复拉起两个服务；
  5. 对外提供 kill_stale_for_asr() / stop_owned() / port 清理工具，供各流水线调用。
"""
from __future__ import annotations

import atexit
import ctypes
import json
import os
import subprocess
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

def _taskkill_exe():
    """返回系统 taskkill 的运行时路径（不写死盘符）。"""
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or ""
    p = os.path.join(root, "System32", "taskkill.exe") if root else ""
    return p if p and os.path.isfile(p) else "taskkill"



try:
    from paths import RUNS_DIR
except Exception:  # 独立运行时兜底
    RUNS_DIR = Path(__file__).resolve().parent.parent / "运行记录"

RUNTIME_DIR = Path(RUNS_DIR) / ".runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0

# ---------------------------------------------------------------- Windows Job Object
if IS_WIN:
    from ctypes import wintypes

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.restype = wintypes.BOOL
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.restype = wintypes.BOOL
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.GetExitCodeProcess.restype = wintypes.BOOL
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]

_JOBS = []          # 保持 job handle 存活；进程退出时系统关闭句柄并杀掉子进程
_OWNED = {}         # port -> dict(proc, pid, model, started, adopted)
_JOB_FAILED = False


def _make_job():
    """创建一个 KILL_ON_JOB_CLOSE 的 Job Object；失败返回 None（不阻断主流程）。"""
    global _JOB_FAILED
    if not IS_WIN or _JOB_FAILED:
        return None
    try:
        h = _k32.CreateJobObjectW(None, None)
        if not h:
            raise OSError(ctypes.get_last_error())
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = _k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))
        if not ok:
            _k32.CloseHandle(h)
            raise OSError(ctypes.get_last_error())
        _JOBS.append(h)
        return h
    except Exception:
        _JOB_FAILED = True
        return None


def _bind_job(proc):
    """把子进程加入 Job：主进程无论正常退出、崩溃还是被 taskkill，子进程都会被系统结束。"""
    if not IS_WIN:
        return
    job = _make_job()
    if not job:
        return
    try:
        _k32.AssignProcessToJobObject(job, int(proc._handle))
    except Exception:
        pass


# ---------------------------------------------------------------- 基础工具
def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _norm_path(p: str) -> str:
    try:
        s = str(p or "").strip().strip('"')
        if not s:
            return ""
        s = os.path.realpath(os.path.abspath(s))
        return os.path.normcase(s.replace("/", os.sep))
    except Exception:
        return os.path.normcase(str(p or ""))


def _pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    if not IS_WIN:
        try:
            os.kill(pid, 0)
            return True
        except Exception:
            return False
    h = _k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        if not _k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)


def _run(cmd, timeout=15):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="mbcs", errors="ignore",
                              timeout=timeout)
    except Exception:
        return None


def _http_json(port: int, path: str, timeout: float = 2.0):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}{path}", timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
        return json.loads(raw) if raw.strip() else {}
    except Exception:
        return None


def healthy(port: int) -> bool:
    """服务是否已就绪（/health 返回 200）。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/health", timeout=1.5) as r:
            return int(getattr(r, "status", r.getcode())) == 200
    except Exception:
        return False


def server_model(port: int):
    """返回当前端口 llama-server 正在加载的模型路径（归一化）；取不到返回 None。"""
    props = _http_json(port, "/props", 2.0)
    if not isinstance(props, dict):
        return None
    for k in ("model_path", "model", "model_alias"):
        v = props.get(k)
        if v:
            return _norm_path(v)
    # 部分版本放在 default_generation_settings 里
    dgs = props.get("default_generation_settings")
    if isinstance(dgs, dict):
        v = dgs.get("model") or dgs.get("model_path")
        if v:
            return _norm_path(v)
    return None


def port_listener_pid(port: int) -> int | None:
    """查监听指定 TCP 端口的 PID（Windows netstat 解析，不依赖第三方库）。"""
    try:
        port = int(port)
    except Exception:
        return None
    if IS_WIN:
        r = _run(["netstat", "-ano", "-p", "tcp"], timeout=10)
        if not r or not r.stdout:
            return None
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) < 5:
                continue
            if parts[0].upper() != "TCP":
                continue
            if parts[3].upper() != "LISTENING":
                continue
            local = parts[1]
            if local.endswith(":%d" % port):
                try:
                    return int(parts[4])
                except Exception:
                    return None
    return None


def _proc_name(pid) -> str:
    try:
        pid = int(pid)
    except Exception:
        return ""
    r = _run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], timeout=10)
    if not r or not r.stdout:
        return ""
    line = r.stdout.strip().splitlines()[0]
    if line.startswith('"'):
        return line.split('"')[1]
    return line.split(",")[0].strip()


def kill_pid(pid, log=None, reason: str = ""):
    """终止进程树。"""
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    if log:
        log("     [翻译服务] 终止 %sPID %d%s" % (reason + " " if reason else "", pid,
                                             "（%s）" % _proc_name(pid) if _proc_name(pid) else ""))
    if IS_WIN:
        subprocess.run([_taskkill_exe(), "/F", "/T", "/PID", str(pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.kill(pid, 9)
        except Exception:
            pass
    return True


def _wait_port_free(port: int, timeout: float = 10.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if port_listener_pid(port) is None:
            return True
        time.sleep(0.3)
    return port_listener_pid(port) is None


def _wait_gone(pid, timeout: float = 8.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not _pid_alive(pid):
            return True
        time.sleep(0.25)
    return not _pid_alive(pid)


def list_llama_pids() -> list[int]:
    """列出所有 llama-server.exe 的 PID。"""
    r = _run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"], timeout=10)
    pids = []
    if not r or not r.stdout:
        return pids
    for line in r.stdout.splitlines():
        if "llama-server.exe" not in line.lower():
            continue
        try:
            pids.append(int(line.split(",")[1].strip().strip('"')))
        except Exception:
            pass
    return pids


def gpu_used_mib():
    """nvidia-smi 当前显存占用（MiB）；取不到返回 None。"""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return int(r.stdout.strip().splitlines()[0].strip())
    except Exception:
        pass
    return None


def kill_all(log=None, reason: str = "残留") -> int:
    """清理所有 llama-server.exe（在 MOSS 识别前/流水线收尾时调用，释放显存防分页）。"""
    if os.environ.get("SUBAUTO_KEEP_LLAMA") == "1":
        if log:
            log("     [翻译服务] SUBAUTO_KEEP_LLAMA=1，跳过清理残留 llama-server")
        return 0
    pids = list_llama_pids()
    for pid in pids:
        if pid != os.getpid():
            kill_pid(pid, log=log, reason=reason)
    if pids:
        t0 = time.time()
        while time.time() - t0 < 6 and list_llama_pids():
            time.sleep(0.25)
        if log:
            left = list_llama_pids()
            if left:
                log("     [翻译服务] 仍有残留 llama-server：%s" % ", ".join(map(str, left)))
            else:
                log("     [翻译服务] 已清理 %d 个 llama-server.exe，显存已释放" % len(pids))
    for port in list(_OWNED.keys()):
        _OWNED.pop(port, None)
    return len(pids)


# ---------------------------------------------------------------- 端口锁 + 注册表
class _PortLock:
    def __init__(self, port: int, timeout: float = 300.0):
        self.port = int(port)
        self.timeout = timeout
        self.f = None

    def __enter__(self):
        p = RUNTIME_DIR / f"llama_{self.port}.lock"
        self.f = open(p, "a+b")
        try:
            if self.f.tell() == 0 or os.path.getsize(p) == 0:
                self.f.write(b"0")
                self.f.flush()
        except Exception:
            pass
        self.f.seek(0)
        t0 = time.time()
        while True:
            try:
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                return self
            except Exception:
                if time.time() - t0 > self.timeout:
                    raise TimeoutError("等待 llama-server 端口锁超时：端口 %d" % self.port)
                time.sleep(0.2)

    def __exit__(self, exc_type, exc, tb):
        try:
            import msvcrt
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        except Exception:
            pass
        try:
            self.f.close()
        except Exception:
            pass
        return False


def _reg_path(port: int) -> Path:
    return RUNTIME_DIR / f"llama_{int(port)}.json"


def _read_reg(port: int) -> dict:
    try:
        return json.loads(_reg_path(port).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_reg(port: int, data: dict):
    try:
        _reg_path(port).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------- 核心 API
@dataclass
class ServerHandle:
    port: int
    model: str
    pid: int | None = None
    proc: object = None
    reused: bool = False
    adopt: bool = False            # 复用的是孤儿实例（原属主已死），本次结束时负责关闭
    started: float = field(default_factory=time.time)

    @property
    def should_stop(self) -> bool:
        return bool(self.proc is not None or self.adopt)


def _log_line(port: int, msg: str):
    try:
        with open(RUNTIME_DIR / f"llama_{int(port)}.log", "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (_now(), msg))
    except Exception:
        pass


def ensure_server(bin_path: str, gguf: str, port: int, server_args: list[str],
                  timeout: float = 180.0, log=print, tag: str = "翻译服务") -> ServerHandle:
    """确保端口上运行着指定模型的 llama-server。

    - 已在运行且模型一致 → 复用，不重复启动；
    - 端口被别的模型/残留 llama-server 占用 → 终止后重启；
    - 其他端口残留的 llama-server → 一并清理，释放显存；
    - 新启动的实例绑定 Job Object，父进程退出/被强杀时自动跟随退出。
    """
    if not os.path.isfile(bin_path):
        raise RuntimeError(f"找不到 llama-server：{bin_path}")
    if not gguf or not os.path.isfile(gguf):
        raise RuntimeError(f"找不到翻译模型：{gguf}")
    port = int(port)
    want = _norm_path(gguf)
    with _PortLock(port):
        pid = port_listener_pid(port)
        if pid:
            cur = server_model(port)
            if cur and cur == want and healthy(port):
                reg = _read_reg(port)
                owner = reg.get("owner_pid")
                adopt = not _pid_alive(owner) or int(owner) == os.getpid()
                log(f"     [{tag}] 复用已运行实例 端口 {port} PID {pid} 模型 {os.path.basename(gguf)}"
                    + ("（接管孤儿实例）" if adopt and not _pid_alive(owner) else ""))
                if adopt:
                    _OWNED[port] = {"proc": None, "pid": pid, "model": want, "started": time.time(), "adopted": True}
                return ServerHandle(port=port, model=want, pid=pid, reused=True, adopt=adopt)

            if "llama-server" not in _proc_name(pid).lower():
                raise RuntimeError(f"端口 {port} 被其他程序占用：{_proc_name(pid)} PID={pid}，请先关闭它")
            log(f"     [{tag}] 端口 {port} 运行的是其他模型/未就绪实例（PID {pid}，模型 {os.path.basename(cur or '?')}），先终止再启动")
            kill_pid(pid, log=log, reason="[旧翻译服务]")
            _wait_gone(pid, 8)
            if not _wait_port_free(port, 10):
                raise RuntimeError(f"端口 {port} 终止旧 llama-server 后仍未释放")

        # 清理其他端口的残留 llama-server（占显存会让新模型/识别走共享内存分页）；
        # 本进程刚启动的其他实例（如主翻译 8099 + 英文专用 8097）不能误杀。
        owned_pids = {int(v["pid"]) for v in _OWNED.values() if v.get("pid")}
        others = [p for p in list_llama_pids() if p != os.getpid() and p not in owned_pids]
        for op in others:
            kill_pid(op, log=log, reason="[残留 llama-server]")
        if others:
            for p in list(_OWNED.keys()):
                if not _OWNED[p].get("proc"):
                    _OWNED.pop(p, None)

        before = gpu_used_mib()
        cmd = [bin_path, "-m", gguf, "--host", "127.0.0.1", "--port", str(port)] + list(server_args or [])
        log(f"     [{tag}] 启动 llama-server（端口 {port}，模型 {os.path.basename(gguf)}）…")
        _log_line(port, "START cmd=" + " ".join(cmd) + f" gpu_before={before}")
        logf = open(RUNTIME_DIR / f"llama_{port}_stderr.log", "ab")
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=logf,
                                creationflags=CREATE_NO_WINDOW)
        _bind_job(proc)
        _OWNED[port] = {"proc": proc, "pid": proc.pid, "model": want, "started": time.time(), "adopted": False}
        _write_reg(port, {"owner_pid": os.getpid(), "server_pid": proc.pid, "model": want,
                          "started": _now(), "port": port})
        t0 = time.time()
        while time.time() - t0 < timeout:
            if proc.poll() is not None:
                tail = _tail_log(port)
                _OWNED.pop(port, None)
                raise RuntimeError(f"llama-server 启动失败（退出码 {proc.returncode}）。日志：{tail}")
            if healthy(port):
                cur = server_model(port)
                if cur and cur != want:
                    kill_pid(proc.pid, log=log, reason="[模型不符]")
                    _OWNED.pop(port, None)
                    raise RuntimeError(f"端口 {port} 启动后的模型不符：期望 {want}，实际 {cur}")
                after = gpu_used_mib()
                log(f"     [{tag}] 加载完成 {time.time() - t0:.1f}s（PID {proc.pid}"
                    + (f"，显存 {before}→{after} MiB" if before is not None and after is not None else "") + "）")
                _log_line(port, f"READY pid={proc.pid} cost={time.time() - t0:.1f}s gpu_after={after}")
                return ServerHandle(port=port, model=want, pid=proc.pid, proc=proc, reused=False)
            time.sleep(0.5)
        tail = _tail_log(port)
        try:
            kill_pid(proc.pid, log=log, reason="[启动超时]")
        except Exception:
            pass
        _OWNED.pop(port, None)
        raise RuntimeError(f"llama-server {timeout:.0f}s 内未就绪，见 {RUNTIME_DIR}\\llama_{port}.log / {tail}")


def _tail_log(port: int, n: int = 240) -> str:
    try:
        p = RUNTIME_DIR / f"llama_{port}_stderr.log"
        data = p.read_bytes()[-4000:]
        txt = data.decode("utf-8", "ignore")
        return txt.strip()[-n:].replace("\n", " ")
    except Exception:
        return ""


def stop_server(handle: ServerHandle | None = None, port: int | None = None, log=print,
                force: bool = False, tag: str = "翻译服务") -> bool:
    """停止指定实例。reused 且非接管（属于其他存活进程）时默认不动它。"""
    if handle is not None:
        port = handle.port
        if handle.reused and not handle.adopt and not force:
            log(f"     [{tag}] 实例由其他运行中的进程管理，保留不关（端口 {port}）")
            return False
    if port is None:
        return False
    port = int(port)
    own = _OWNED.pop(port, None)
    proc = handle.proc if (handle is not None and handle.proc is not None) else (own or {}).get("proc")
    pid = handle.pid if (handle is not None and handle.pid) else (own or {}).get("pid")
    if not pid:
        pid = port_listener_pid(port)
    if pid and _pid_alive(pid):
        if "llama-server" in _proc_name(pid).lower():
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=4)
                except Exception:
                    pass
            if _pid_alive(pid):
                kill_pid(pid, log=None)
            _wait_gone(pid, 6)
    _wait_port_free(port, 6)
    reg = _read_reg(port)
    if reg and (not reg.get("server_pid") or not _pid_alive(reg.get("server_pid"))):
        try:
            _reg_path(port).unlink()
        except Exception:
            pass
    return True


def stop_owned(log=print, tag: str = "翻译服务") -> int:
    """停止本进程启动/接管的全部实例（流水线收尾调用）。"""
    n = 0
    for port in list(_OWNED.keys()):
        info = _OWNED.get(port) or {}
        h = ServerHandle(port=port, model=info.get("model", ""), pid=info.get("pid"),
                         proc=info.get("proc"), reused=bool(info.get("adopted")), adopt=bool(info.get("adopted")))
        try:
            if stop_server(h, port=port, log=log, force=True, tag=tag):
                n += 1
        except Exception:
            pass
    return n


def kill_stale_for_asr(log=print) -> int:
    """ASR/人声分离前调用：清理全部 llama-server，避免占用显存导致 MOSS 分页变慢。"""
    if os.environ.get("SUBAUTO_KEEP_LLAMA") == "1":
        return 0
    before = gpu_used_mib()
    n = kill_all(log=log, reason="[识别前清理]")
    if n and log:
        after = gpu_used_mib()
        if before is not None and after is not None and before - after > 50:
            log("     [显存] 清理 llama-server 后显存 %d → %d MiB（释放 %d MiB）" % (before, after, before - after))
    return n


def shutdown_all(log=print) -> int:
    """流水线 finally 收尾：停掉本进程实例；没设 KEEP 时再清一次残留（含孤儿）。"""
    n = stop_owned(log=log)
    if os.environ.get("SUBAUTO_KEEP_LLAMA") != "1":
        left = list_llama_pids()
        for pid in left:
            kill_pid(pid, log=log, reason="[收尾清理]")
        n += len(left)
    return n


@atexit.register
def _on_exit():
    try:
        stop_owned(log=lambda *a, **k: None)
    except Exception:
        pass
    # 关闭 job handle 会触发 KILL_ON_JOB_CLOSE，双保险
    for h in list(_JOBS):
        try:
            _k32.CloseHandle(h)
        except Exception:
            pass