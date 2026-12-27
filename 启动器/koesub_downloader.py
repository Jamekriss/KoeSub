# -*- coding: utf-8 -*-
"""KoeSub 加速下载组件（仅标准库，可被界面、脚本、右键菜单等任意下载入口复用）

核心能力（借鉴 IDM / aria2 的多连接思路，不依赖它们的程序或授权）：
  * 文件切成 8MB 小块，N 个连接动态抢块（最多 32 连接），单连接被限速时靠多连接叠加带宽；
  * 每块独立断点续传：中断 / 换镜像后只补没下完的块；
  * GitHub Release 文件一律走加速镜像（gh-proxy.cc / gh-proxy.org / v6.gh-proxy.com / …），
    不直连 github.com；下载前逐个镜像实测吞吐（MB/s），按从快到慢排序，失败自动换下一个；
  * HF / ModelScope 源同样按真实文件吞吐（MB/s）测速选源（自动模式）。

用法（界面里）：
    from koesub_downloader import download_file, download_github, order_sources, source_file_url
    download_github(github_url, dest, label, log_fn, prog_fn, stop_ev)   # GitHub 资产（自动加速）
    download_file(url, dest, label, log_fn, prog_fn, stop_ev)            # 普通 URL（自动多连接）
"""
from __future__ import annotations

import concurrent.futures
import json
import shutil
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

__all__ = [
    "GH_ACCELERATORS", "MODEL_SOURCES", "SOURCE_NAMES", "BLOCK_SIZE",
    "urlopen_retry", "http_json", "probe_download", "download_segmented", "download_file",
    "measure_url_mbps", "accelerated_urls", "cleanup_partials", "download_github",
    "probe_url_ms", "order_sources", "source_file_url", "source_tree_files",
    "hf_tree_files", "ms_tree_files", "github_release_asset",
]

UA = {"User-Agent": "KoeSub"}
BLOCK_SIZE = 8 * 1024 * 1024          # 动态分块大小：8MB
SEGMENT_MIN = 8 * 1024 * 1024         # 小于 8MB 的文件直接单连接
MAX_CONNECTIONS = 32                  # 连接数上限（IDM 默认 8 / 最大 32，这里按体积自适应）
READ_CHUNK = 256 * 1024


# ---------------------------------------------------------------------------
# 基础 HTTP
# ---------------------------------------------------------------------------
def urlopen_retry(req: urllib.request.Request, timeout: int = 60):
    """urlopen；证书校验失败时回退到不校验（镜像站自签证书场景）。"""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", None)
        if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
            return urllib.request.urlopen(req, timeout=timeout, context=ssl._create_unverified_context())
        raise


def http_json(url: str) -> object:
    req = urllib.request.Request(url, headers=UA)
    with urlopen_retry(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def probe_download(url: str) -> tuple[int, bool]:
    """探测远端文件大小与是否支持 Range 分段。"""
    req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-0"})
    with urlopen_retry(req, timeout=25) as r:
        cr = str(r.headers.get("Content-Range", "") or "")
        total = 0
        if "/" in cr:
            try:
                total = int(cr.rsplit("/", 1)[1])
            except Exception:
                total = 0
        if not total:
            try:
                total = int(r.headers.get("Content-Length", 0) or 0)
            except Exception:
                total = 0
        accept = "bytes" in str(r.headers.get("Accept-Ranges", "") or "").lower()
        # 不少 CDN（如 hf-mirror）不回 Accept-Ranges 头，但对 Range 请求确实回了 206 + Content-Range → 即可分段
        return total, getattr(r, "status", 0) == 206 and total > 0


# ---------------------------------------------------------------------------
# 多连接动态分块下载
# ---------------------------------------------------------------------------
class RangeUnsupported(Exception):
    """该源不支持 Range（或在代理处被拦截）。"""


def connections_for_size(total: int) -> int:
    gb = 1024 * 1024 * 1024
    if total >= int(1.5 * gb):
        return MAX_CONNECTIONS
    if total >= 256 * 1024 * 1024:
        return 24
    if total >= 20 * 1024 * 1024:
        return 16
    if total >= SEGMENT_MIN:
        return 8
    return 1


def download_segmented(urls, dest: Path, label: str, log_fn, prog_fn, stop_ev: threading.Event,
                       total: int, workers: int) -> None:
    """多连接动态抢块下载：整文件切成 8MB 小块，workers 个连接谁空谁拿下一块，逐块断点续传。
    urls 可以是单个地址或地址列表：多个加速镜像会按块轮流分担（带宽叠加），某镜像失败自动换下一个。
    不按“每线程一大段”死分，慢连接不会拖住整段；换镜像 / 重启后按块续传。"""
    if isinstance(urls, str):
        urls = [urls]
    urls = [u for u in urls if u]
    partdir = dest.with_name(dest.name + ".parts")
    partdir.mkdir(parents=True, exist_ok=True)
    block = BLOCK_SIZE
    nblocks = (total + block - 1) // block
    blocks = [(i * block, min(total - 1, (i + 1) * block - 1)) for i in range(nblocks)]
    lock = threading.Lock()
    cancel = threading.Event()
    progress = [0] * nblocks
    queue_blk: list[int] = []
    for i, (a, b) in enumerate(blocks):
        cp = partdir / f"{i:05d}.part"
        if cp.exists():
            sz = cp.stat().st_size
            if sz > b - a + 1:
                cp.unlink(missing_ok=True)
                sz = 0
            progress[i] = sz
        if progress[i] < b - a + 1:
            queue_blk.append(i)
    last_prog = [0.0]

    def report(force=False):
        now = time.time()
        if not force and now - last_prog[0] < 0.22:
            return
        last_prog[0] = now
        prog_fn(label, min(total, sum(progress)), total)

    def take_block():
        with lock:
            return queue_blk.pop(0) if queue_blk else None

    def worker() -> None:
        while True:
            if stop_ev.is_set() or cancel.is_set():
                raise RuntimeError("已取消")
            i = take_block()
            if i is None:
                return
            a, b = blocks[i]
            expect = b - a + 1
            cp = partdir / f"{i:05d}.part"
            have = progress[i]
            tries = 0
            while have < expect:
                if stop_ev.is_set() or cancel.is_set():
                    raise RuntimeError("已取消")
                cur = urls[(i + tries) % len(urls)]
                try:
                    req = urllib.request.Request(cur, headers={**UA, "Range": f"bytes={a + have}-{b}"})
                    with urlopen_retry(req, timeout=60) as resp:
                        if getattr(resp, "status", 200) != 206:
                            raise RangeUnsupported()
                        with open(cp, "ab" if have else "wb") as f:
                            while have < expect:
                                if stop_ev.is_set() or cancel.is_set():
                                    raise RuntimeError("已取消")
                                buf = resp.read(min(READ_CHUNK, expect - have))
                                if not buf:
                                    break
                                f.write(buf)
                                have += len(buf)
                                progress[i] = have
                                report()
                    if have < expect:
                        raise ConnectionError("连接提前结束")
                except RangeUnsupported:
                    tries += 1
                    if tries >= len(urls) * 2:
                        raise RuntimeError("下载源不支持 Range")
                    time.sleep(0.3)
                except RuntimeError:
                    raise
                except Exception as e:
                    if stop_ev.is_set() or cancel.is_set():
                        raise RuntimeError("已取消")
                    tries += 1
                    if tries > 12:
                        raise RuntimeError(f"分块 {i} 重试失败：{e}")
                    time.sleep(min(4.0, 0.4 * tries))

    nworkers = max(1, min(workers, len(queue_blk) or 1))
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=nworkers)
    futs = [pool.submit(worker) for _ in range(nworkers)]
    try:
        pending = set(futs)
        while pending:
            done, pending = concurrent.futures.wait(pending, timeout=0.5)
            for f in done:
                exc = f.exception()
                if exc is not None:
                    cancel.set()
                    raise exc
            if stop_ev.is_set():
                cancel.set()
                raise RuntimeError("已取消")
        report(True)
    except Exception:
        cancel.set()
        for f in futs:
            f.cancel()
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)
    tmp = dest.with_name(dest.name + ".part")
    with open(tmp, "wb") as out:
        for i, (a, b) in enumerate(blocks):
            cp = partdir / f"{i:05d}.part"
            if not cp.exists() or cp.stat().st_size != b - a + 1:
                raise RuntimeError(f"分块 {i} 大小不符")
            with open(cp, "rb") as src:
                shutil.copyfileobj(src, out, length=4 * 1024 * 1024)
    if tmp.stat().st_size != total:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("合并后大小不符")
    tmp.replace(dest)
    shutil.rmtree(partdir, ignore_errors=True)
    prog_fn(label, total, total)
    log_fn(f"[完成] {dest}")


def download_file(url, dest: Path, label: str, log_fn, prog_fn, stop_ev: threading.Event) -> None:
    """下载到 dest：≥8MB 自动多连接动态分块（.parts 断点续传），否则单连接续传。
    url 可以是单个地址或地址列表（列表时多镜像按块轮流分担带宽）。"""
    urls = [url] if isinstance(url, str) else [u for u in url if u]
    if not urls:
        raise RuntimeError(f"{label}：没有可用的下载地址")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        log_fn(f"[跳过] 已存在：{dest.name}")
        return
    if not dest.with_name(dest.name + ".part").exists():
        total0, ranged = 0, False
        for u in urls:
            try:
                total0, ranged = probe_download(u)
            except Exception as e:
                log_fn(f"[探测] 源不可用：{str(e)[:80]}")
                continue
            if ranged and total0 > 0:
                break
        if ranged and total0 >= SEGMENT_MIN:
            try:
                free = shutil.disk_usage(str(dest.parent)).free
                if free < total0 * 0.98:
                    raise RuntimeError(f"磁盘空间不足：需约 {total0/1e9:.2f}GB，可用 {free/1e9:.2f}GB（{dest}）")
                workers = connections_for_size(total0)
                extra = f" · {len(urls)} 个加速镜像分担" if len(urls) > 1 else ""
                log_fn(f"[分段] {label}：{total0/1e9:.2f}GB，{workers} 连接动态分块{extra} · 断点续传")
                try:
                    download_segmented(urls, dest, label, log_fn, prog_fn, stop_ev, total0, workers)
                    return
                except RuntimeError as e:
                    if stop_ev.is_set() or "磁盘空间不足" in str(e):
                        raise
                    log_fn(f"[分段] 失败，改用单线程：{dest.name}（{e}）")
                    cleanup_partials(dest)
            except Exception as e:
                if isinstance(e, RuntimeError) and "磁盘空间不足" in str(e):
                    raise
                log_fn(f"[探测] 跳过分段：{e}")
    last_exc = None
    for url in urls:
        if stop_ev.is_set():
            raise RuntimeError("已取消")
        try:
            return _download_single(url, dest, label, log_fn, prog_fn, stop_ev)
        except Exception as e:
            msg = str(e)
            if stop_ev.is_set() or "已取消" in msg or "磁盘空间不足" in msg:
                raise
            last_exc = e
            log_fn(f"[重试] 单线程源失败：{msg[:100]}")
    raise RuntimeError(f"{label} 下载失败：{last_exc}")


def _download_single(url: str, dest: Path, label: str, log_fn, prog_fn, stop_ev: threading.Event) -> None:
    part = dest.with_name(dest.name + ".part")
    resume = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers=UA)
    if resume:
        req.add_header("Range", f"bytes={resume}-")
    try:
        resp = urlopen_retry(req, timeout=90)
    except Exception:
        if resume:
            part.unlink(missing_ok=True)
            return download_file(url, dest, label, log_fn, prog_fn, stop_ev)
        raise
    with resp:
        status = getattr(resp, "status", 200)
        total = int(resp.headers.get("Content-Length", 0) or 0)
        if status == 206:
            total += resume
        elif resume:
            resume = 0
        if total:
            free = shutil.disk_usage(str(dest.parent)).free
            if free < total * 0.98:
                raise RuntimeError(f"磁盘空间不足：需约 {total/1e9:.2f}GB，可用 {free/1e9:.2f}GB（{dest}）")
        done = resume
        last = 0.0
        with open(part, "ab" if resume else "wb") as f:
            while True:
                if stop_ev.is_set():
                    raise RuntimeError("已取消")
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                now = time.time()
                if now - last >= 0.25 or (total and done >= total):
                    last = now
                    prog_fn(label, done, total)
        part.replace(dest)
        prog_fn(label, done, total or done)
        log_fn(f"[完成] {dest}")


# ---------------------------------------------------------------------------
# 吞吐测速（MB/s）
# ---------------------------------------------------------------------------
def measure_url_mbps(url: str, timeout: float = 3.5, max_bytes: int = 3 * 1024 * 1024) -> float:
    """真实吞吐探测：最多读 max_bytes、最多花 timeout 秒，返回 MB/s（失败 / 返回网页 = 0）。"""
    t0 = time.time()
    got = 0
    try:
        req = urllib.request.Request(url, headers={**UA, "Range": f"bytes=0-{max_bytes - 1}"})
        with urlopen_retry(req, timeout=timeout) as r:
            if getattr(r, "status", 200) not in (200, 206):
                return 0.0
            if "text/html" in str(r.headers.get("Content-Type", "") or "").lower():
                return 0.0
            while got < max_bytes:
                if time.time() - t0 > timeout:
                    break
                buf = r.read(65536)
                if not buf:
                    break
                got += len(buf)
    except Exception:
        pass
    dt = time.time() - t0
    if got < 48 * 1024 or dt <= 0.05:
        return 0.0
    return got / dt / 1048576.0


def probe_url_ms(url: str, timeout: int = 7):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-1023"})
        with urlopen_retry(req, timeout=timeout) as r:
            r.read(1024)
        return int((time.time() - t0) * 1000)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# GitHub 加速镜像（不直连 github.com）
# ---------------------------------------------------------------------------
GH_ACCELERATORS = [
    ("gh-proxy.cc", "https://gh-proxy.cc/"),
    ("gh-proxy.org", "https://gh-proxy.org/"),
    ("v6.gh-proxy.com", "https://v6.gh-proxy.com/"),
    ("gh-proxy.com", "https://gh-proxy.com/"),
    ("ghfast.top", "https://ghfast.top/"),
    ("ghproxy.net", "https://ghproxy.net/"),
]


def accelerated_ranked(github_url: str, log_fn=None) -> list[tuple[float, str, str]]:
    """对 GitHub 文件资产逐个镜像实测吞吐（MB/s），返回 [(mbps, 镜像名, 加速地址)]，从快到慢。"""
    ranked = []
    for name, pfx in GH_ACCELERATORS:
        url = pfx + github_url
        mbps = measure_url_mbps(url)
        if log_fn:
            log_fn(f"[测速] 加速镜像 {name}：{'不可用' if mbps <= 0 else f'{mbps:.1f} MB/s'}")
        if mbps > 0:
            ranked.append((mbps, name, url))
    ranked.sort(key=lambda x: -x[0])
    if log_fn and ranked:
        log_fn("[加速] 选用 " + " → ".join(f"{n}（{s:.1f} MB/s）" for s, n, _ in ranked))
    return ranked


def accelerated_urls(github_url: str, log_fn=None) -> list[str]:
    """返回从快到慢的加速地址列表。"""
    return [u for _, _, u in accelerated_ranked(github_url, log_fn)]


def cleanup_partials(dest: Path) -> None:
    dest = Path(dest)
    try:
        dest.with_name(dest.name + ".part").unlink(missing_ok=True)
    except Exception:
        pass
    try:
        shutil.rmtree(dest.with_name(dest.name + ".parts"), ignore_errors=True)
    except Exception:
        pass


def download_github(github_url: str, dest: Path, label: str, log_fn, prog_fn, stop_ev: threading.Event) -> None:
    """通过加速镜像下载 GitHub Release 文件：实测选最快，失败自动换下一镜像（不直连 github.com）。"""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        log_fn(f"[跳过] 已存在：{dest.name}")
        return
    ranked = accelerated_ranked(github_url, log_fn)
    if not ranked:
        raise RuntimeError(f"{label}：所有加速镜像均不可用，请稍后重试或手动下载")
    urls = [u for _, _, u in ranked]
    # 只有吞吐量接近主镜像（≥最快者的 35% 且 ≥1MB/s）的镜像才参与并行分担；慢镜像会把块拖死
    best = ranked[0][0]
    peers = [(n, u) for s, n, u in ranked if s >= max(1.0, best * 0.35)]
    if len(peers) >= 2:
        log_fn(f"[加速] {len(peers)} 个高速镜像并行分担带宽：{' + '.join(n for n, _ in peers)}")
        primary = [u for _, u in peers]
    else:
        primary = [urls[0]]  # 只用最快的镜像，全部连接压上去；慢镜像不参与（否则会拖死整块）
    last = None
    try:
        download_file(primary, dest, label, log_fn, prog_fn, stop_ev)
        return
    except Exception as e:
        msg = str(e)
        if stop_ev.is_set() or "已取消" in msg or "磁盘空间不足" in msg:
            raise
        last = e
    cleanup_partials(dest)
    log_fn(f"[重试] 并行下载失败（{str(last)[:120]}），逐镜像重试")
    for idx, url in enumerate(urls):
        if stop_ev.is_set():
            raise RuntimeError("已取消")
        try:
            download_file(url, dest, label, log_fn, prog_fn, stop_ev)
            return
        except Exception as e:
            msg = str(e)
            if stop_ev.is_set() or "已取消" in msg or "磁盘空间不足" in msg:
                raise
            last = e
            cleanup_partials(dest)
            log_fn(f"[重试] 加速镜像 {idx + 1}/{len(urls)} 失败：{msg[:120]}")
    raise RuntimeError(f"{label} 下载失败（已尝试 {len(urls)} 个加速镜像）：{last}")


def github_release_asset(repo: str, match, per_page: int = 15) -> str:
    """在 GitHub Releases 里找匹配资产（只取元数据，文件本身走加速镜像）。match(name_lower) -> bool。"""
    api = f"https://api.github.com/repos/{repo}/releases"

    def pick(rel) -> str | None:
        if not isinstance(rel, dict):
            return None
        for a in rel.get("assets", []) or []:
            name = str(a.get("name", ""))
            if match(name.lower()) and a.get("browser_download_url"):
                return str(a["browser_download_url"])
        return None

    try:
        u = pick(http_json(api + "/latest"))
        if u:
            return u
    except Exception:
        pass
    rels = http_json(api + f"?per_page={per_page}")
    if isinstance(rels, list):
        for rel in rels:
            u = pick(rel)
            if u:
                return u
    raise RuntimeError(f"未在 GitHub Releases 中找到匹配的资产：{repo}")


# ---------------------------------------------------------------------------
# 模型源：魔搭 ModelScope / HF-Mirror / HuggingFace 官方（按 MB/s 测速选最快）
# ---------------------------------------------------------------------------
SOURCE_NAMES = {"modelscope": "魔搭 ModelScope", "hf-mirror": "HF-Mirror", "huggingface": "HuggingFace"}
MODEL_SOURCES = {
    "moss": {
        "hf_repo": "OpenMOSS-Team/MOSS-Transcribe-Diarize",
        "ms_repo": "OpenMOSS/MOSS-Transcribe-Diarize",
        "probe": "config.json",
    },
    "c2": {
        "hf_repo": "CohereLabs/cohere-transcribe-2.0",
        "ms_repo": "CohereLabs/cohere-transcribe-2.0",
        "probe": "config.json",
    },
    "sakura": {
        "hf_repo": "SakuraLLM/Sakura-GalTransl-7B-v3.7",
        "ms_repo": None,
        "probe": "README.md",
    },
    "whisper_turbo": {
        "hf_repo": "dropbox-dash/faster-whisper-large-v3-turbo",
        "ms_repo": None,
        "probe": "config.json",
    },
    "ocr_det": {
        "hf_repo": "PaddlePaddle/PP-OCRv6_medium_det_onnx",
        "ms_repo": "PaddlePaddle/PP-OCRv6_medium_det_onnx",
        "probe": "inference.yml",
    },
    "ocr_rec": {
        "hf_repo": "PaddlePaddle/PP-OCRv6_medium_rec_onnx",
        "ms_repo": "PaddlePaddle/PP-OCRv6_medium_rec_onnx",
        "probe": "inference.yml",
    },
}


def source_file_url(source: str, task_key: str, rel_path: str) -> str:
    spec = MODEL_SOURCES[task_key]
    q = urllib.parse.quote(rel_path)
    if source == "modelscope":
        return f"https://modelscope.cn/models/{spec['ms_repo']}/resolve/master/{q}"
    base = "https://hf-mirror.com" if source == "hf-mirror" else "https://huggingface.co"
    return f"{base}/{spec['hf_repo']}/resolve/main/{q}"


def hf_tree_files(api_base: str, repo: str) -> list[dict]:
    data = http_json(f"{api_base}/api/models/{repo}/tree/main?recursive=true")
    if not isinstance(data, list):
        return []
    out = []
    for x in data:
        if x.get("type") != "file":
            continue
        p = str(x.get("path", ""))
        if p.startswith(".eval_results/") or p.startswith("."):
            continue
        out.append(x)
    return out


def ms_tree_files(repo: str) -> list[dict]:
    data = http_json(f"https://modelscope.cn/api/v1/models/{repo}/repo/files?Revision=master&Recursive=true")
    files = data.get("Data", {}).get("Files", []) if isinstance(data, dict) else []
    out = []
    for x in files:
        path = str(x.get("Path") or x.get("path") or "")
        typ = str(x.get("Type") or "blob").lower()
        if not path or typ == "tree" or path.startswith(".") or path.startswith(".eval_results/"):
            continue
        out.append({"path": path, "size": int(x.get("Size") or x.get("size") or 0)})
    return out


def source_tree_files(source: str, task_key: str) -> list[dict]:
    spec = MODEL_SOURCES[task_key]
    if source == "modelscope":
        return ms_tree_files(spec["ms_repo"])
    base = "https://hf-mirror.com" if source == "hf-mirror" else "https://huggingface.co"
    return hf_tree_files(base, spec["hf_repo"])


def order_sources(task_key: str, mode: str, log_fn, sample_rel: str | None = None) -> list[str]:
    """返回可用下载源顺序：自动模式下按真实文件吞吐 MB/s 从快到慢排；sample_rel 为空则按延迟。"""
    spec = MODEL_SOURCES[task_key]
    if mode == "modelscope":
        pref = ["modelscope", "hf-mirror", "huggingface"]
    elif mode == "hf-mirror":
        pref = ["hf-mirror", "huggingface"]
    elif mode == "huggingface":
        pref = ["huggingface", "hf-mirror"]
    else:
        pref = ["modelscope", "hf-mirror", "huggingface"]
    if not spec.get("ms_repo"):
        if mode == "modelscope":
            log_fn("[提示] 魔搭未收录该模型（Sakura 仅 HuggingFace 提供），自动改用 HF-Mirror / 官方。")
        pref = [x for x in pref if x != "modelscope"]
    if mode in ("hf-mirror", "huggingface"):
        pref = [x for x in pref if x != "modelscope"]
    if mode == "auto":
        measured = {}
        for src in pref:
            if sample_rel:
                mbps = measure_url_mbps(source_file_url(src, task_key, sample_rel))
                measured[src] = mbps
                log_fn(f"[测速] {SOURCE_NAMES[src]}：{'失败/超时' if mbps <= 0 else f'{mbps:.2f} MB/s'}")
            else:
                ms = probe_url_ms(source_file_url(src, task_key, spec["probe"]))
                measured[src] = (1_000_000.0 / ms) if ms else 0.0
                log_fn(f"[测速] {SOURCE_NAMES[src]}：{'超时/失败' if ms is None else f'{ms} ms'}")
        ok = sorted((s for s in pref if measured.get(s, 0) > 0), key=lambda s: -measured[s])
        bad = [s for s in pref if s not in ok]
        if ok:
            log_fn("[选源] " + " → ".join(SOURCE_NAMES[s] for s in ok) + "（按实测速度从快到慢）")
            return ok + bad
        log_fn("[选源] 全部测速失败，按默认顺序重试。")
    return pref