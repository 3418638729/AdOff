"""生成 AdAway 能识别的 hosts 文件。

AdAway 只接受标准 hosts 格式（每行 `0.0.0.0 域名`），
纯域名列表和 Adblock 语法都会被解析成 0 条，所以这里统一转换。
"""

from __future__ import annotations

import re
import time
import warnings
import urllib.request
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
BUILD_DIR = PROJECT_ROOT / "build"
EXTRA_DOMAINS = DATA_DIR / "sdk-domains.txt"
CACHE_FILE = BUILD_DIR / "anti-ad-domains.raw"
OUTPUT_FILE = BUILD_DIR / "anti-ad.hosts"

ANTI_AD_URL = (
    "https://cdn.jsdelivr.net/gh/privacy-protection-tools/anti-AD@master/anti-ad-domains.txt"
)
ANTI_AD_FALLBACK = (
    "https://raw.githubusercontent.com/privacy-protection-tools/anti-AD/master/anti-ad-domains.txt"
)

DOMAIN_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}$")
DOWNLOAD_TIMEOUT = 60


class HostsError(RuntimeError):
    """下载或生成 hosts 失败。"""


def _download(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "AdOff/1.0"})
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:
        return response.read().decode("utf-8", errors="replace")


MOBILE_URL = "https://raw.githubusercontent.com/AdAway/adaway.github.io/master/hosts.txt"
MOBILE_CACHE = BUILD_DIR / "adaway.raw"


def download_source(force: bool = False, *, mobile: bool = False) -> Path:
    cache = MOBILE_CACHE if mobile else CACHE_FILE
    urls = (MOBILE_URL,) if mobile else (ANTI_AD_URL, ANTI_AD_FALLBACK)
    if cache.exists() and not force and time.time() - cache.stat().st_mtime < 86400:
        return cache
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    for url in urls:
        try:
            text = _download(url)
            # 拒绝错误页和明显截断的下载，保留上次可用的缓存。
            if len(parse_domains(text)) < (1000 if mobile else 10000):
                raise HostsError("有效规则过少")
            tmp = cache.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(cache)
            return cache
        except (OSError, HostsError) as exc:
            error = exc
    if cache.exists():
        warnings.warn(f"{cache.name} 更新失败，继续使用缓存：{error}")
        return cache
    raise HostsError(f"下载 {cache.name} 失败：{error}") from error


def read_extra_domains() -> list[str]:
    return parse_domains(EXTRA_DOMAINS.read_text(encoding="utf-8")) if EXTRA_DOMAINS.exists() else []


def parse_domains(text: str) -> list[str]:
    """只接受纯域名和指向本机或空地址的 hosts 记录。"""
    domains = {}
    for line in text.splitlines():
        parts = line.partition("#")[0].lower().split()
        if not parts:
            continue
        if parts[0] in {"0.0.0.0", "127.0.0.1", "::", "::1"}:
            parts = parts[1:]
        elif len(parts) != 1:
            continue
        for value in parts:
            name = value.removesuffix(".")
            if len(name) > 253 or not DOMAIN_PATTERN.fullmatch(name):
                continue
            if all(0 < len(label) <= 63 and not label.startswith("-")
                   and not label.endswith("-") for label in name.split(".")):
                domains[name] = None
    return list(domains)


def build(force_download: bool = False, *, extended: bool = False) -> tuple[Path, int]:
    """生成 hosts 文件，返回（路径, 规则条数）。"""
    source = download_source(force=force_download)
    domains = parse_domains(source.read_text(encoding="utf-8", errors="replace"))
    if not domains:
        raise HostsError("anti-AD 名单解析出 0 条域名，文件可能已损坏，请加 --refresh 重试")

    extra = read_extra_domains()
    if extended:
        mobile = download_source(force_download, mobile=True)
        extra.extend(parse_domains(mobile.read_text(encoding="utf-8")))
    allow_file = DATA_DIR / "allowlist.txt"
    allowed = set(parse_domains(allow_file.read_text(encoding="utf-8"))) if allow_file.exists() else set()
    merged = [d for d in dict.fromkeys(domains + extra) if d not in allowed]
    if not merged:
        raise HostsError("没有剩余规则，请检查放行名单")

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# AdOff 生成的 hosts 文件",
        f"# 生成日期：{date.today().isoformat()}",
        f"# 来源：{ANTI_AD_URL}",
        f"# 规则数：{len(merged)}",
    ]
    if extended:
        lines.append(f"# AdAway contributors, CC BY 3.0 https://creativecommons.org/licenses/by/3.0/ 合并去重 {MOBILE_URL}")
    lines += [f"0.0.0.0 {domain}" for domain in merged]
    OUTPUT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return OUTPUT_FILE, len(merged)
