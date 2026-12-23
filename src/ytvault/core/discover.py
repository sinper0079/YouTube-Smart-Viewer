"""
Discover: build Netflix-style poster rows from the user's interests.

Metadata only: every network call uses yt-dlp with skip_download=True and
extract_flat where the listing already carries titles and thumbnails.
No media files are downloaded for posters.
"""

from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Starter topics shown when the user has no interests, subscriptions or history yet.
DEFAULT_TOPICS: List[Tuple[str, str]] = [
    ("熱門音樂", "popular music"),
    ("科技新品", "tech reviews"),
    ("遊戲精華", "gameplay highlights"),
    ("教學", "tutorial"),
]

# Category folder name -> (display label, search query, preferred site)
CATEGORY_TOPICS: Dict[str, Tuple[str, str, str]] = {
    "Tutorial": ("教學", "tutorial", "youtube"),
    "Gameplay": ("遊戲", "gameplay", "youtube"),
    "Bilibili": ("Bilibili", "熱門", "bilibili"),
}

YT_THUMB = "https://i.ytimg.com/vi/{id}/hqdefault.jpg"


@dataclass
class PosterItem:
    title: str
    url: str
    thumbnail: str = ""
    channel: str = ""
    duration: Optional[float] = None
    view_count: Optional[int] = None
    site: str = "youtube"

    @property
    def duration_text(self) -> str:
        if not self.duration:
            return ""
        s = int(self.duration)
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


@dataclass
class PosterRow:
    key: str
    title: str
    query: str = ""
    site: str = "youtube"
    kind: str = "search"          # search | channel | recent
    items: List[PosterItem] = field(default_factory=list)
    error: str = ""


@dataclass
class Source:
    key: str
    label: str
    kind: str                     # foryou | site | category | subscription
    site: str = "youtube"         # youtube | bilibili | all
    query: str = ""
    url: str = ""


# --------------------------------------------------------------------------
# interests
# --------------------------------------------------------------------------
def parse_interests(text: str) -> List[str]:
    """Split a user typed interest string on commas / semicolons / newlines."""
    parts = re.split(r"[,，;；\n]+", text or "")
    out: List[str] = []
    for p in parts:
        p = p.strip()
        if p and p.lower() not in [o.lower() for o in out]:
            out.append(p)
    return out[:20]


def _clean_title(title: str) -> str:
    title = re.sub(r"\[[^\]]*\]|\([^\)]*\)|【[^】]*】", " ", title or "")
    title = re.sub(r"https?://\S+", " ", title)
    words = title.split()
    return " ".join(words[:6]).strip()


def derive_interests(
    stated: Iterable[str] = (),
    subscriptions: Iterable[dict] = (),
    recent: Iterable[dict] = (),
    categories: Iterable[str] = (),
) -> List[Tuple[str, str]]:
    """Return [(label, query)] ordered by strength of signal.

    Order: interests the user typed, subscribed channel names, titles of
    recently used links, then library categories. Duplicates are removed.
    """
    out: List[Tuple[str, str]] = []
    seen = set()

    def add(label: str, query: str) -> None:
        q = (query or "").strip()
        if not q or q.lower() in seen:
            return
        seen.add(q.lower())
        out.append(((label or q).strip(), q))

    for s in stated or ():
        add(str(s), str(s))
    for sub in subscriptions or ():
        name = (sub.get("name") or "").strip()
        if name and not name.startswith("http"):
            add(name, name)
    for r in list(recent or ())[:5]:
        t = _clean_title(r.get("title") or "")
        if t:
            add(t, t)
    for c in categories or ():
        if c in CATEGORY_TOPICS:
            label, q, _site = CATEGORY_TOPICS[c]
            add(label, q)
        elif c and c.lower() not in ("uncategorized", "dubbing", "unknown"):
            add(c, c)
    return out


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------
def list_sources(categories: Iterable[str] = (), subscriptions: Iterable[dict] = ()) -> List[Source]:
    sources = [
        Source("foryou", "為你推薦", "foryou", "all"),
        Source("youtube", "YouTube", "site", "youtube"),
        Source("bilibili", "Bilibili", "site", "bilibili"),
    ]
    for c in categories or ():
        if not c or c.startswith("."):
            continue
        label, q, site = CATEGORY_TOPICS.get(c, (c, c, "youtube"))
        sources.append(Source(f"cat:{c}", f"分類 · {c}", "category", site, q))
    for sub in subscriptions or ():
        url = sub.get("url") or ""
        if not url:
            continue
        name = sub.get("name") or url
        site = "bilibili" if "bilibili.com" in url.lower() else "youtube"
        sources.append(Source(f"sub:{url}", f"訂閱 · {name}", "subscription", site, name, url))
    return sources


def build_rows(source: Source, interests: List[Tuple[str, str]], recent: Iterable[dict] = ()) -> List[PosterRow]:
    """Decide which rows a source shows (no network)."""
    rows: List[PosterRow] = []
    if source.kind == "subscription":
        name = source.label.replace("訂閱 · ", "")
        rows.append(PosterRow(f"sub:{source.url}", f"{name} 最新影片", site=source.site, kind="channel", query=source.url))
        if source.query and not source.query.startswith("http"):
            rows.append(PosterRow(f"rel:{source.query}", f"與「{name}」相關", source.query, source.site))
        return rows

    if source.kind == "category":
        q = source.query or source.label
        site = source.site
        cname = source.label.replace("分類 · ", "")
        rows.append(PosterRow(f"cat:{cname}:main", f"{cname} 精選", q, site))
        rows.append(PosterRow(f"cat:{cname}:new", f"{cname} 最新", f"{q} 最新" if site == "bilibili" else f"{q} new", site))
        for label, iq in interests[:4]:
            if iq.lower() != q.lower():
                rows.append(PosterRow(f"cat:{cname}:{iq}", f"{label} · {cname}",
                                      f"{iq} {q}" if site == "youtube" else f"{q} {iq}", site))
        return rows

    # foryou / site sources
    site = source.site if source.site in ("youtube", "bilibili") else "youtube"
    recent_items = recent_to_items(recent)
    if source.kind == "foryou" and recent_items:
        rows.append(PosterRow("recent", "最近連結", kind="recent", items=recent_items))

    topics = list(interests)
    if not topics:
        topics = list(DEFAULT_TOPICS)
    elif len(topics) < 2:
        topics += [t for t in DEFAULT_TOPICS if t[1].lower() != topics[0][1].lower()][:2]

    for label, q in topics[:6]:
        if source.kind == "foryou":
            row_site = "bilibili" if "bilibili" in q.lower() or "b站" in q.lower() else "youtube"
        else:
            row_site = site
        if source.kind == "foryou":
            title = f"因為你鍾意「{label}」" if interests else label
        else:
            title = ("YouTube · " if row_site == "youtube" else "Bilibili · ") + label
        rows.append(PosterRow(f"{source.key}:{row_site}:{q}", title, q, row_site))

    if source.kind == "foryou" and interests:
        label, q = DEFAULT_TOPICS[0]
        rows.append(PosterRow(f"foryou:default:{q}", label, q, "youtube"))
    return rows


def recent_to_items(recent: Iterable[dict]) -> List[PosterItem]:
    items: List[PosterItem] = []
    for r in recent or ():
        url = r.get("url") or ""
        if not url:
            continue
        site = "bilibili" if "bilibili.com" in url.lower() or "b23.tv" in url.lower() else "youtube"
        thumb = ""
        m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", url)
        if m:
            thumb = YT_THUMB.format(id=m.group(1))
        items.append(PosterItem(title=r.get("title") or url, url=url, thumbnail=thumb, site=site))
    return items


# --------------------------------------------------------------------------
# fetching (yt-dlp metadata only)
# --------------------------------------------------------------------------
class Discoverer:
    """Fetches poster listings with yt-dlp, with an in-memory cache."""

    def __init__(self, limit: int = 14, timeout: int = 20):
        self.limit = limit
        self.timeout = timeout
        self._cache: Dict[str, List[PosterItem]] = {}
        self._lock = threading.Lock()

    def _ydl(self, flat: bool, url: str = ""):
        import yt_dlp
        class _Silent:
            def debug(self, msg): pass
            def info(self, msg): pass
            def warning(self, msg): pass
            def error(self, msg): pass

        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": self.timeout,
            "playlistend": self.limit,
            "ignoreerrors": True,
            "extractor_args": {"youtube": {"player_client": ["android", "tv", "web"]}},
            "logger": _Silent(),
        }
        if flat:
            opts["extract_flat"] = True
        u = (url or "").lower()
        if "bilibili.com" in u or "b23.tv" in u:
            opts["http_headers"] = {
                "Origin": "https://www.bilibili.com",
                "Referer": "https://www.bilibili.com/",
            }
            try:
                from ytvault.core.bili_cookies import bili_cookiefile
                ck = bili_cookiefile()
                if ck:
                    opts["cookiefile"] = str(ck)
            except Exception:
                pass
        return yt_dlp.YoutubeDL(opts)

    def search(self, query: str, site: str = "youtube") -> List[PosterItem]:
        key = f"search:{site}:{query}:{self.limit}"
        cached = self._cache.get(key)
        if cached is not None:
            return list(cached)
        if site == "bilibili":
            items = self._bilibili_search(query)
        else:
            items = self._youtube_search(query)
        if items:
            with self._lock:
                self._cache[key] = list(items)
        return items

    def _youtube_search(self, query: str) -> List[PosterItem]:
        with self._ydl(flat=True) as ydl:
            info = ydl.extract_info(f"ytsearch{self.limit}:{query}", download=False)
        items = []
        for e in (info or {}).get("entries") or []:
            if not e:
                continue
            vid = e.get("id") or ""
            url = e.get("url") or e.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")
            if not url:
                continue
            thumb = _best_thumb(e) or (YT_THUMB.format(id=vid) if vid else "")
            items.append(PosterItem(
                title=e.get("title") or vid,
                url=url,
                thumbnail=thumb,
                channel=e.get("channel") or e.get("uploader") or "",
                duration=e.get("duration"),
                view_count=e.get("view_count"),
                site="youtube",
            ))
        return items

    def _bilibili_search(self, query: str) -> List[PosterItem]:
        # bilisearch flat entries often only carry an av id/url.
        # Resolve metadata per video, but keep a usable fallback so one failure
        # does not empty the whole recommendation row.
        with self._ydl(flat=True) as ydl:
            info = ydl.extract_info(f"bilisearch{self.limit}:{query}", download=False)
        entries = [e for e in (info or {}).get("entries") or [] if e and e.get("url")]

        def resolve(e: dict) -> Optional[PosterItem]:
            u = e.get("url") or ""
            # Fallback from flat entry (title/id may still be present)
            fallback = PosterItem(
                title=e.get("title") or e.get("id") or u,
                url=u,
                thumbnail=_best_thumb(e) or "",
                channel=e.get("uploader") or "",
                duration=e.get("duration"),
                view_count=e.get("view_count"),
                site="bilibili",
            )
            try:
                with self._ydl(flat=False, url=u) as ydl:
                    d = ydl.extract_info(u, download=False)
                if d:
                    thumb = d.get("thumbnail") or _best_thumb(d) or fallback.thumbnail
                    if thumb and thumb.startswith("http://"):
                        thumb = "https://" + thumb[len("http://"):]
                    return PosterItem(
                        title=d.get("title") or fallback.title,
                        url=d.get("webpage_url") or u,
                        thumbnail=thumb,
                        channel=d.get("uploader") or fallback.channel,
                        duration=d.get("duration") or fallback.duration,
                        view_count=d.get("view_count") or fallback.view_count,
                        site="bilibili",
                    )
            except Exception:
                logger.debug("bilibili resolve failed, using fallback: %s", u, exc_info=True)
            return fallback if fallback.url else None

        with ThreadPoolExecutor(max_workers=4) as pool:
            resolved = list(pool.map(resolve, entries[: self.limit]))
        return [r for r in resolved if r]

    def channel(self, url: str, site: str = "youtube") -> List[PosterItem]:
        key = f"channel:{url}:{self.limit}"
        cached = self._cache.get(key)
        if cached is not None:
            return list(cached)
        with self._ydl(flat=True) as ydl:
            info = ydl.extract_info(url, download=False)
        entries = list((info or {}).get("entries") or [])
        if entries and all(isinstance(e, dict) and e.get("entries") for e in entries if e):
            flat: list = []
            for tab in entries:
                flat.extend(tab.get("entries") or [])
            entries = flat
        items = []
        for e in entries:
            if not e:
                continue
            vid = e.get("id") or ""
            u = e.get("url") or e.get("webpage_url") or ""
            if u and not u.startswith("http"):
                u = ""
            if not u and vid and site == "youtube":
                u = f"https://www.youtube.com/watch?v={vid}"
            if not u:
                continue
            thumb = e.get("thumbnail") or _best_thumb(e) or (YT_THUMB.format(id=vid) if site == "youtube" and vid else "")
            items.append(PosterItem(
                title=e.get("title") or vid,
                url=u,
                thumbnail=thumb,
                channel=(info or {}).get("channel") or (info or {}).get("uploader") or "",
                duration=e.get("duration"),
                view_count=e.get("view_count"),
                site=site,
            ))
            if len(items) >= self.limit:
                break
        if items:
            with self._lock:
                self._cache[key] = list(items)
        return items

    def fill_row(self, row: PosterRow) -> PosterRow:
        """Fetch a row's items. Never raises: errors are stored on the row."""
        if row.kind == "recent":
            return row
        try:
            if row.kind == "channel":
                row.items = self.channel(row.query, row.site)
            else:
                row.items = self.search(row.query, row.site)
            if not row.items:
                row.error = "冇搵到結果"
        except Exception as ex:
            logger.info("discover row failed %s: %s", row.key, ex)
            row.items = []
            row.error = str(ex)[:160] or ex.__class__.__name__
        return row


def _best_thumb(entry: dict) -> str:
    thumbs = [t for t in (entry.get("thumbnails") or []) if isinstance(t, dict) and t.get("url")]
    if not thumbs:
        return entry.get("thumbnail") or ""
    for t in thumbs:
        if "hq720" in t["url"] or "mqdefault" in t["url"]:
            return t["url"]
    return thumbs[-1]["url"]
