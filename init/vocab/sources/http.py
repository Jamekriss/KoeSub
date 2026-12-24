# -*- coding: utf-8 -*-
"""带磁盘缓存的 HTTP 小工具：给 Bangumi / Wikipedia / 萌娘百科共用。"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "cache" / "sources"
CACHE.mkdir(parents=True, exist_ok=True)

UA = "SubAuto/1.0 (local anime subtitle pipeline; contact: local-user)"
DEFAULT_TIMEOUT = 20
DEFAULT_TTL = 7 * 86400
_LAST = 0.0
_PROXIES = None


def _system_proxies() -> dict | None:
    """requests 不会自动读 Windows 注册表代理，这里补上；也可用 SUBAUTO_HTTP_PROXY 覆盖。"""
    global _PROXIES
    if _PROXIES is not None:
        return _PROXIES or None
    raw = os.environ.get("SUBAUTO_HTTP_PROXY") or os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not raw:
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            if enabled and server:
                if "=" in server:
                    parts = dict(x.split("=", 1) for x in server.split(";") if "=" in x)
                    raw = parts.get("https") or parts.get("http")
                else:
                    raw = server
        except Exception:
            raw = ""
    if raw and "://" not in raw:
        raw = "http://" + raw
    _PROXIES = {"http": raw, "https": raw} if raw else {}
    return _PROXIES or None


def _cache_path(url: str, params: dict | None) -> Path:
    raw = url
    if params:
        raw += "?" + urllib.parse.urlencode(sorted(params.items()))
    return CACHE / (hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24] + ".json")


def get_text(url: str, params: dict | None = None, *, headers: dict | None = None,
             timeout: int = DEFAULT_TIMEOUT, ttl: int = DEFAULT_TTL,
             use_cache: bool = True, min_interval: float = 0.35) -> str:
    """GET 文本；缓存过期后重新请求。网络错误抛出 requests 异常。"""
    global _LAST
    cp = _cache_path(url, params)
    if use_cache and cp.exists():
        try:
            obj = json.loads(cp.read_text(encoding="utf-8"))
            if time.time() - obj.get("_fetched", 0) < ttl:
                return obj.get("text", "")
        except Exception:
            pass

    wait = min_interval - (time.time() - _LAST)
    if wait > 0:
        time.sleep(wait)
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    last_err = None
    for attempt in range(2):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout,
                             proxies=_system_proxies())
            _LAST = time.time()
            r.raise_for_status()
            break
        except Exception as e:
            last_err = e
            if attempt == 0:
                time.sleep(1.0)
    else:
        _LAST = time.time()
        raise last_err
    # 统一按响应声明的编码解；requests 对中文站点经常猜错
    text = r.content.decode(r.encoding or "utf-8", errors="replace") if r.encoding else r.text
    if use_cache:
        cp.write_text(json.dumps({"_url": r.url, "_fetched": time.time(), "text": text},
                                 ensure_ascii=False), encoding="utf-8")
    return text


def get_json(url: str, params: dict | None = None, **kw) -> dict | list:
    return json.loads(get_text(url, params, **kw))
