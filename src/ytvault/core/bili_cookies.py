"""Anonymous Bilibili fingerprint cookies to get past HTTP 412.

Bilibili's WAF checks buvid3/buvid4 even when Referer and UA are set.
These are anonymous visitor cookies, not a login.
"""

import json
import logging
import secrets
import time
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_CACHE: Path | None = None


def _ck(domain, path, secure, expiry, name, value) -> str:
    return "\t".join([
        domain,
        "TRUE" if domain.startswith(".") else "FALSE",
        path,
        "TRUE" if secure else "FALSE",
        str(expiry),
        name,
        value,
    ])


def bili_cookiefile(cache_dir: Path | None = None, force: bool = False) -> Path | None:
    """Return a Netscape cookie file with fresh buvid cookies, or None."""
    global _CACHE
    if not force and _CACHE and _CACHE.exists():
        return _CACHE
    try:
        req = urllib.request.Request(
            "https://api.bilibili.com/x/frontend/finger/spi",
            headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        data = json.loads(opener.open(req, timeout=15).read().decode())
        if data.get("code"):
            logger.info("bilibili SPI failed: %s", data)
            return None
        b3 = data["data"]["b_3"]
        b4 = data["data"].get("b_4")
        now = int(time.time())
        lines = [
            "# Netscape HTTP Cookie File",
            _ck(".bilibili.com", "/", True, now + 31536000, "buvid3", b3),
        ]
        if b4:
            lines.append(_ck(".bilibili.com", "/", True, now + 31536000, "buvid4", b4))
        lines.append(_ck(".bilibili.com", "/", True, now + 31536000, "b_nut", str(now)))
        lines.append(_ck(
            ".bilibili.com", "/", True, now + 31536000, "b_lsid",
            "".join(secrets.choice("0123456789abcdefxz") for _ in range(32)),
        ))
        folder = cache_dir or Path.home() / ".ytvault"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "bilibili_cookies.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _CACHE = path
        return path
    except Exception:
        logger.info("bilibili cookie fetch failed", exc_info=True)
        return None
