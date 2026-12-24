"""
Flet-based UI for YTVault.
Cross-platform: Desktop (Windows/macOS/Linux) and Android.

Restored from commit 622f9e9 (last complete app.py) and extended with the
NavigationBar layout (Home / Queue / Library / Subscriptions / Settings) that
commit 8327ee7 intended, wiring in the split views and the core modules
(queue history, recent URLs, subscriptions, settings, format catalog, library).
"""

import flet as ft
from pathlib import Path
import logging
import threading
import webbrowser
from typing import Optional

from ytvault.config import Config
from ytvault.core import stt
from ytvault.core import (
    YTDownloader,
    YTStreamer,
    Organizer,
    VideoInfo,
    Dubber,
    DubbingConfig,
    DownloadQueue,
    LibraryManager,
    SubscriptionManager,
    UserSettings,
)
from ytvault.core.notifier import Notifier
from ytvault.core.format_catalog import PRESETS, get_format
from ytvault.ui.home_view import build_home_controls
from ytvault.ui.queue_view import build_queue_controls
from ytvault.ui.library_view import build_library_view
from ytvault.ui.poster_view import PosterBrowser

logger = logging.getLogger(__name__)

# Flet 1.x renamed ft.colors -> ft.Colors; ft.icons still exists as a module alias.
ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

# Flet 1.0 removed ft.ElevatedButton; ft.Button is its replacement.
ELEVATED_BUTTON = getattr(ft, "ElevatedButton", None) or ft.Button
COLORS = ft.Colors if hasattr(ft, "Colors") else ft.colors


def _open_dialog(page: ft.Page, dlg) -> None:
    """Open a dialog. Prefer the classic page.dialog path (most reliable)."""
    dlg.open = True
    page.dialog = dlg
    try:
        page.update()
    except Exception:
        pass
    # Newer Flet also accepts show_dialog / open; try after the classic path
    if hasattr(page, "show_dialog"):
        try:
            page.show_dialog(dlg)
        except Exception:
            pass


def _close_dialog(page: ft.Page, dlg) -> None:
    """Close a dialog."""
    dlg.open = False
    try:
        page.update()
    except Exception:
        pass
    if hasattr(page, "pop_dialog"):
        try:
            page.pop_dialog()
        except Exception:
            pass
    if hasattr(page, "close"):
        try:
            page.close(dlg)
        except Exception:
            pass


def _show_snack(page: ft.Page, message: str) -> None:
    snack = ft.SnackBar(ft.Text(message))
    if hasattr(page, "show_dialog"):
        page.show_dialog(snack)
    else:
        page.snack_bar = snack
        snack.open = True
        page.update()


from ytvault.core.subtitle_select import (
    PLAYBACK_SUB_LANGS as _PLAYBACK_SUB_LANGS,
    PLAYBACK_SUB_EXTS as _PLAYBACK_SUB_EXTS,
    playback_subtitle_candidates as _playback_subtitle_candidates,
)


def _fetch_playback_subtitle(subs, cache_key: str, dest_dir: Optional[Path] = None, url: str = "", downloader=None, prefer_langs=None) -> Optional[tuple]:
    """Download the best playback subtitle to a local file.

    Tries one language at a time with a short delay to avoid 429.
    Returns (path, lang) or None. Never raises.
    """
    import hashlib
    import tempfile
    import time

    try:
        dest_dir = Path(dest_dir) if dest_dir else Path(tempfile.gettempdir()) / "ytvault_playback_subs"
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_key = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:16]

        # Cache hit first
        for p in dest_dir.glob(f"{safe_key}.*"):
            if p.suffix.lower() in (".vtt", ".srt") and p.stat().st_size > 0:
                lang = "und"
                for cand in ("zh-hk", "zh-hant", "zh-tw", "zh", "en"):
                    if cand in p.stem.lower():
                        lang = cand
                        break
                return p, lang

        langs = prefer_langs or ["zh-Hant", "zh-HK", "zh", "en"]
        # One language at a time. On 429, stop — more requests in the same minute will fail.
        if url and downloader is not None:
            for i, lang in enumerate(langs):
                if i > 0:
                    time.sleep(1.5)
                try:
                    files = downloader.download_subtitles(url, langs=[lang], out_dir=dest_dir)
                    for p in files:
                        if p.suffix.lower() in (".vtt", ".srt") and p.stat().st_size > 0:
                            logger.info("playback subtitle via yt-dlp: %s", p)
                            return p, lang
                except Exception as ex:
                    logger.warning("yt-dlp subtitle %s failed: %s", lang, ex)
                    if "429" in str(ex):
                        logger.warning("subtitle rate limited; not trying more languages")
                        return None

        # Fallback: direct download, one at a time. Skip if we already hit a rate limit above.
        for lang, ext, sub_url in _playback_subtitle_candidates(subs):
            dest = dest_dir / f"{safe_key}.{lang}.{ext}"
            try:
                if dest.exists() and dest.stat().st_size > 0:
                    return dest, lang
                import urllib.request
                req = urllib.request.Request(sub_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = resp.read()
                if b"-->" not in data:
                    continue
                dest.write_bytes(data)
                return dest, lang
            except Exception as ex:
                logger.warning("playback subtitle %s/%s failed: %s", lang, ext, ex)
                if "429" in str(ex):
                    time.sleep(1.5)
    except Exception:
        logger.warning("playback subtitle lookup failed", exc_info=True)
    return None


class YTVaultApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.config = Config()
        self.settings: UserSettings = self.config.user_settings
        from ytvault.core.platform import storage_root
        preferred = self.settings.base_download_path or str(self.config.base_download_path)
        base_path = storage_root(preferred)

        cookiefile = None
        cookie_str = self.settings.cookiefile or getattr(self.config, "cookies_path", "") or ""
        if cookie_str:
            cookiefile = Path(cookie_str)

        self.downloader = YTDownloader(
            base_path,
            progress_callback=self._on_progress,
            cookiefile=cookiefile,
            settings=self.settings,
        )
        self.streamer = YTStreamer()
        self.organizer = Organizer(base_path)
        self.library = LibraryManager(base_path)
        self.dubber = Dubber(self.downloader, progress_callback=self._on_dub_progress)
        self.queue = DownloadQueue(self.downloader, on_progress=self._on_queue_progress)
        self.subscriptions = SubscriptionManager()
        self.notifier = Notifier(page)

        self.page.title = "YTVault - YouTube Downloader & Streamer"
        self.page.theme_mode = ft.ThemeMode.DARK if self.settings.dark_mode else ft.ThemeMode.SYSTEM
        self.is_mobile = self._detect_mobile()
        self.page.padding = 8 if self.is_mobile else 20
        if not self.is_mobile:
            try:
                self.page.window.width = 960
                self.page.window.height = 800
            except Exception:
                pass

        self.info_text = ft.Text("請輸入連結後按「取得資訊」", selectable=True)
        self.sub_status = ft.Text("", size=12, color=COLORS.GREY, selectable=True)
        self.category_dropdown = ft.Dropdown(
            label="分類 / 資料夾",
            options=[],
            expand=True,
            on_select=self._on_category_selected,
        )
        self.quality_dropdown = ft.Dropdown(
            label="畫質 / 格式",
            options=[ft.dropdown.Option(p.id, p.label) for p in PRESETS],
            value=self.settings.quick_format if get_format(self.settings.quick_format).id == self.settings.quick_format else "best",
            width=260,
        )
        self.audio_only_switch = ft.Switch(label="僅下載音頻 (MP3)", value=False)
        self.playlist_switch = ft.Switch(label="整個播放清單", value=bool(self.settings.allow_playlist))
        self.progress_bar = ft.ProgressBar(value=0, visible=False)
        self.status_text = ft.Text("")
        # Always-visible download feedback on the home page (poster downloads don't open the link panel)
        self.home_dl_status = ft.Text("", size=13, color="#4CAF50", visible=False)
        self.home_dl_bar = ft.ProgressBar(value=0, visible=False, color="#4CAF50")
        self.video_player = None
        self.current_info: Optional[VideoInfo] = None

        # Dubbing controls
        self.target_lang_dropdown = ft.Dropdown(
            label="目標語言",
            options=[
                ft.dropdown.Option("en", "English"),
                ft.dropdown.Option("zh-HK", "廣東話"),
                ft.dropdown.Option("zh-CN", "普通話"),
                ft.dropdown.Option("ja", "日本語"),
                ft.dropdown.Option("ko", "한국어"),
            ],
            value="en",
            width=160,
        )
        self.tts_voice_field = ft.TextField(
            label="TTS Voice",
            value=self.settings.tts_voice or "en-US-AriaNeural",
            width=200,
        )
        self.llm_url_field = ft.TextField(
            label="LLM Base URL",
            value=self.settings.llm_base_url or self.config.llm_base_url,
            expand=True,
        )
        self.llm_model_field = ft.TextField(
            label="LLM Model",
            value=self.settings.llm_model or self.config.llm_model,
            width=220,
        )
        self.dub_progress_bar = ft.ProgressBar(value=0, visible=False)
        self.dub_status_text = ft.Text("")

        # Queue / history
        self.queue_list = ft.ListView(height=180, spacing=2)
        self.history_list = ft.ListView(height=200, spacing=2)
        self.recent_row = ft.Row([], wrap=True, spacing=4)
        self.queue_status = ft.Text("")

        self.poster_browser = PosterBrowser(
            page=self.page,
            get_interests=lambda: list(getattr(self.settings, "interests", []) or []),
            save_interests=self._save_interests,
            get_subscriptions=lambda: self.subscriptions.list_all(),
            get_recent=lambda: self.subscriptions.get_recent(),
            get_categories=lambda: self.organizer.list_categories(),
            on_open=self._poster_open,
            on_download=self._poster_download,
            on_queue=self._poster_queue,
            on_stream=self._poster_stream,
            header_actions=[
                ft.IconButton(ICONS.LINK, tooltip="貼上連結 / 下載 / 配音", icon_color="white",
                              on_click=self._open_link_panel),
                ft.IconButton(ICONS.SEARCH, tooltip="搜尋影片", icon_color="white",
                              on_click=self._open_search_panel),
            ],
        )

        self._build_ui()
        self._refresh_categories()
        self._refresh_recent()
        self._refresh_queue()
        # Defer recommendation loading so the window appears immediately
        def _deferred_reload():
            import time
            time.sleep(0.3)
            try:
                self.poster_browser.reload()
            except Exception:
                pass
        import threading
        threading.Thread(target=_deferred_reload, daemon=True).start()

    # ------------------------------------------------------------------ UI
    def _detect_mobile(self) -> bool:
        """True on Android/iOS, or when the window is phone-sized."""
        plat = str(getattr(self.page, "platform", "") or "").lower()
        if any(k in plat for k in ("android", "ios")):
            return True
        try:
            w = getattr(self.page, "width", None) or getattr(getattr(self.page, "window", None), "width", None)
            if w and int(w) < 700:
                return True
        except Exception:
            pass
        return False

    def _player_size(self) -> tuple:
        if self.is_mobile:
            return 360, 202
        return 860, 484

    def _build_ui(self):
        home_controls = build_home_controls(
            on_fetch=self._on_fetch_info,
            on_download=self._on_download,
            on_add_queue=self._on_add_queue,
            on_stream=self._on_stream,
            url_field=None,
            mobile=self.is_mobile,
        )
        self.url_field = home_controls.url_field

        # The link / download / dubbing controls live in a closable panel that opens
        # from the link icon, so the home page starts clean with the poster rows.
        self.link_panel_controls = [
                ft.Text("YTVault", size=28, weight=ft.FontWeight.BOLD),
                ft.Text("下載 + 即時串流 + 配音 YouTube 影片", size=14, color=COLORS.GREY),
                ft.Divider(),
                *home_controls,
                self.info_text,
                ft.Row([
                    self.category_dropdown,
                    ft.IconButton(ICONS.ADD, tooltip="新增分類", on_click=self._add_category_dialog),
                ]),
                ft.Row([self.quality_dropdown, self.audio_only_switch, self.playlist_switch], wrap=True),
                ft.Row([
                    ELEVATED_BUTTON("查看字幕語言", icon=ICONS.SUBTITLES if hasattr(ICONS, "SUBTITLES") else ICONS.TEXT_FIELDS,
                                    on_click=self._on_list_subs),
                    ELEVATED_BUTTON("列出格式", icon=ICONS.LIST if hasattr(ICONS, "LIST") else ICONS.INFO,
                                    on_click=self._on_list_formats),
                    ELEVATED_BUTTON("下載字幕", icon=ICONS.DOWNLOAD, on_click=self._on_download_subs),
                ], wrap=True),
                self.sub_status,
                self.progress_bar,
                self.status_text,
                ft.Row([
                    ft.Text("最近連結", weight=ft.FontWeight.BOLD),
                    ft.TextButton("清除", icon=ICONS.CLEAR, on_click=self._on_clear_recent),
                ]),
                self.recent_row,
                ft.Divider(),
                ft.Text("翻譯 / 配音", size=18, weight=ft.FontWeight.BOLD),
                ft.Row([
                    ft.IconButton(ICONS.TRANSLATE, tooltip="翻譯語言", on_click=self._open_translate_menu),
                    self.target_lang_dropdown,
                    self.tts_voice_field,
                ]),
                ft.Row([
                    ELEVATED_BUTTON("翻譯字幕", icon=ICONS.SUBTITLES if hasattr(ICONS, "SUBTITLES") else ICONS.TEXT_FIELDS,
                                    on_click=lambda e: self._on_translate(e, mode="sub")),
                    ELEVATED_BUTTON("翻譯音軌", icon=ICONS.AUDIO_FILE if hasattr(ICONS, "AUDIO_FILE") else ICONS.RECORD_VOICE_OVER,
                                    on_click=lambda e: self._on_translate(e, mode="audio")),
                ], wrap=True),
                self.dub_progress_bar,
                ft.Row([
                    self.llm_url_field,
                    self.llm_model_field,
                ]),
                ELEVATED_BUTTON("開始配音", icon=ICONS.RECORD_VOICE_OVER, on_click=self._on_dub),
                self.dub_progress_bar,
                self.dub_status_text,
        ]
        self.link_panel = None
        self.search_panel = None

        self.home_view = ft.Column(
            [
                self.poster_browser.root,
            ],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        self.queue_view = ft.Column(
            [
                self.home_dl_status,
                self.home_dl_bar,
                *build_queue_controls(
                    self.queue_list,
                    on_start=self._on_queue_start,
                    on_stop=self._on_queue_stop,
                    on_retry=self._on_queue_retry,
                    mobile=self.is_mobile,
                ),
                self.queue_status,
                ft.Divider(),
                ft.Row([
                    ft.Text("下載紀錄", size=16, weight=ft.FontWeight.BOLD),
                    ft.Container(expand=True),
                    ft.OutlinedButton("重新載入標題", icon=ICONS.REFRESH, on_click=self._on_backfill_history),
                ]),
                self.history_list,
            ],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        self.library_container = ft.Container(expand=True, alignment=ft.Alignment.TOP_LEFT)
        self.library_layout = "list"
        self.library_size = "medium"
        self._rebuild_library_view()

        self.subs_view = self._build_subscriptions_view()
        self.settings_view = self._build_settings_view()

        self.views = [self.home_view, self.queue_view, self.library_container, self.subs_view, self.settings_view]
        self.content_area = ft.Container(content=self.home_view, expand=True)

        self.nav_bar = ft.NavigationBar(
            destinations=[
                ft.NavigationBarDestination(icon=ICONS.HOME, label="主頁"),
                ft.NavigationBarDestination(icon=ICONS.QUEUE, label="佇列"),
                ft.NavigationBarDestination(icon=ICONS.FOLDER, label="媒體庫"),
                ft.NavigationBarDestination(icon=ICONS.SUBSCRIPTIONS, label="訂閱"),
                ft.NavigationBarDestination(icon=ICONS.SETTINGS, label="設定"),
            ],
            selected_index=0,
            on_change=self._on_nav_change,
        )
        self.page.navigation_bar = self.nav_bar
        self.page.add(self.content_area)

    def _on_nav_change(self, e):
        idx = int(getattr(e.control, "selected_index", 0) or 0)
        idx = max(0, min(idx, len(self.views) - 1))
        if idx == 1:
            self._refresh_queue()
        elif idx == 2:
            self._rebuild_library_view()
        elif idx == 3:
            self._refresh_subscriptions()
        self.content_area.content = self.views[idx]
        self.page.update()

    # ------------------------------------------------------- link / search panels
    def _open_link_panel(self, e=None):
        """Show the URL input, download actions, options, recent links and dubbing."""
        try:
            open("C:/Users/alexl/yd-poster-read/debug.log", "a", encoding="utf-8").write("link panel clicked\n")
        except Exception:
            pass
        if self.link_panel is None:
            self.link_panel = ft.AlertDialog(
                modal=False,
                title=ft.Row([
                    ft.Icon(ICONS.LINK),
                    ft.Text("連結 / 下載 / 配音"),
                    ft.Container(expand=True),
                    ft.IconButton(ICONS.CLOSE, tooltip="關閉", on_click=lambda _e: _close_dialog(self.page, self.link_panel)),
                ]),
                content=ft.Container(
                    width=340 if self.is_mobile else 760,
                    content=ft.Column(self.link_panel_controls, scroll=ft.ScrollMode.AUTO, tight=True, spacing=10),
                ),
                actions=[ft.TextButton("關閉", on_click=lambda _e: _close_dialog(self.page, self.link_panel))],
            )
        try:
            _open_dialog(self.page, self.link_panel)
            self.page.update()
            open("C:/Users/alexl/yd-poster-read/debug.log", "a", encoding="utf-8").write("link panel opened\n")
        except Exception as ex:
            import traceback
            open("C:/Users/alexl/yd-poster-read/debug.log", "a", encoding="utf-8").write("link panel error: " + traceback.format_exc() + "\n")

    def _open_search_panel(self, e=None):
        if self.search_panel is None:
            self.search_field = ft.TextField(
                label="搜尋",
                hint_text="輸入關鍵字，例如：廣東歌、Python",
                autofocus=True,
                expand=True,
                on_submit=self._on_search_submit,
            )
            self.search_site = ft.Dropdown(
                label="來源",
                width=140,
                options=[ft.dropdown.Option("youtube", "YouTube"), ft.dropdown.Option("bilibili", "Bilibili")],
                value="youtube",
            )
            self.search_status = ft.Text("", size=12)
            self.search_panel = ft.AlertDialog(
                modal=False,
                title=ft.Row([
                    ft.Icon(ICONS.SEARCH),
                    ft.Text("搜尋影片"),
                    ft.Container(expand=True),
                    ft.IconButton(ICONS.CLOSE, tooltip="關閉", on_click=lambda _e: _close_dialog(self.page, self.search_panel)),
                ]),
                content=ft.Container(
                    width=340 if self.is_mobile else 620,
                    content=ft.Column([
                        ft.Row([
                            self.search_field,
                            ft.IconButton(ICONS.MIC, tooltip="語音搜尋", on_click=self._on_voice_search),
                            self.search_site,
                            ELEVATED_BUTTON("搜尋", icon=ICONS.SEARCH, on_click=self._on_search_submit),
                        ], wrap=True),
                        self.search_status,
                        ft.Text("結果會以海報形式顯示喺主頁；撳海報即播放。", size=12, color=COLORS.GREY),
                    ], tight=True, spacing=8),
                ),
                actions=[
                    ft.TextButton("清除結果", on_click=self._on_search_clear),
                    ft.TextButton("關閉", on_click=lambda _e: _close_dialog(self.page, self.search_panel)),
                ],
            )
        _open_dialog(self.page, self.search_panel)
        self.page.update()

    def _on_search_clear(self, e=None):
        self.poster_browser.clear_search_results()
        if getattr(self, "search_status", None) is not None:
            self.search_status.value = ""
        self.page.update()


    def _on_voice_search(self, e=None):
        """Push-to-talk voice search.

        Priority (same spirit as ESP32_Assistent):
          1. Remote MSI CUDA Qwen3-ASR (Cantonese-HK)
          2. Local llama-server Qwen3-ASR
          3. Local SenseVoice (sherpa-onnx)
          4. MiniMax
          5. Google (last resort)
        """
        self.search_status.value = "正在聽取語音..."
        self.page.update()

        def task():
            text = ""
            engine = ""
            err = ""
            try:
                import speech_recognition as sr
                r = sr.Recognizer()
                with sr.Microphone() as source:
                    r.adjust_for_ambient_noise(source, duration=0.4)
                    audio = r.listen(source, timeout=5, phrase_time_limit=6)
                wav_bytes = audio.get_wav_data()
                text, engine = stt.transcribe(wav_bytes)
            except Exception as ex:
                err = str(ex)

            def apply():
                if text:
                    self.search_field.value = text
                    self.search_status.value = f"語音 ({engine}): {text}"
                    self.page.update()
                    self._on_search_submit()
                else:
                    self.search_status.value = f"語音辨識失敗: {err or '所有引擎都失敗'}"
                    self.page.update()
            self.page.run_task(apply) if hasattr(self.page, "run_task") else apply()

        import threading
        threading.Thread(target=task, daemon=True).start()

    def _on_search_submit(self, e=None):
        query = (self.search_field.value or "").strip()
        if not query:
            self.search_status.value = "請輸入關鍵字"
            self.page.update()
            return
        site = self.search_site.value or "youtube"
        self.search_status.value = "搜尋中..."
        self.page.update()

        def task():
            try:
                items = self.poster_browser.discoverer.search(query, site)
                err = "" if items else "冇搵到結果"
            except Exception as ex:
                items, err = [], f"搜尋失敗: {ex}"
            self.poster_browser.show_search_results(query, items, err)
            self.search_status.value = f"找到 {len(items)} 條結果" if items else (err or "冇搵到結果")
            if items and self.search_panel is not None:
                _close_dialog(self.page, self.search_panel)
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    # ------------------------------------------------------- playback
    def _find_local_video(self, url: str) -> Optional[Path]:
        """Return a downloaded video file for this URL if one exists.
        Matches by the YouTube video ID that appears in the filename as [id].
        """
        try:
            import re
            m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/|/video/)([A-Za-z0-9_-]{6,})", url or "")
            if not m:
                return None
            vid = m.group(1)
            base = Path(self.downloader.base_download_path) if self.downloader else None
            if not base or not base.exists():
                return None
            # Filename template is "... [VIDEOID].ext"
            # Do not use glob with raw [ ] — they are character classes.
            needle = f"[{vid}]"
            for p in base.rglob("*"):
                if not p.is_file():
                    continue
                if p.suffix.lower() not in (".mp4", ".mkv", ".webm", ".m4v", ".mov"):
                    continue
                if needle in p.stem or needle in p.name:
                    return p
        except Exception:
            logger.debug("local video lookup failed", exc_info=True)
        return None

    def _probe_video_info(self, path: Path) -> str:
        """Return a short resolution / duration string for a local file."""
        try:
            import subprocess
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height,duration",
                 "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=8,
            )
            if r.returncode == 0 and r.stdout.strip():
                parts = r.stdout.strip().split(",")
                if len(parts) >= 2:
                    w, h = parts[0], parts[1]
                    return f"{w}x{h}"
        except Exception:
            pass
        return "本地檔案"

    def _play_local_in_player(self, path: Path, title: str = "", url: str = ""):
        """Play a downloaded file with info, subtitle controls, and on-demand subtitle download."""
        pw, ph = self._player_size()
        body = ft.Container(
            width=pw,
            height=ph,
            bgcolor="black",
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                [ft.ProgressRing(), ft.Text("正在載入本地檔案...", color="white")],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )
        title_text = ft.Text(title or path.stem, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        info_text = ft.Text(self._probe_video_info(path), size=12, color=COLORS.GREEN)
        state = {"video": None, "sub_path": None}

        def close(_e=None):
            # Do not call video.pause() — flet-video's pause often times out
            # and the control is destroyed with the dialog anyway.
            _close_dialog(self.page, dlg)
            self.page.on_keyboard_event = None

        def rebuild_video(sub_path=None):
            from flet_video import Video, VideoMedia
            from flet_video.types import VideoSubtitleTrack
            kwargs = {}
            if sub_path and Path(sub_path).exists():
                kwargs["subtitle_track"] = VideoSubtitleTrack(
                    src=str(sub_path), title=Path(sub_path).stem, language="und"
                )
                state["sub_path"] = sub_path
            media = VideoMedia(str(path))
            video = Video(playlist=[media], expand=True, autoplay=True, **kwargs)
            state["video"] = video
            body.content = video
            self.page.update()

        sub_btn = ft.TextButton("字幕", icon=ICONS.SUBTITLES if hasattr(ICONS, "SUBTITLES") else ICONS.TEXT_FIELDS)

        def open_sub_menu(_e=None):
            # Collect local subtitle files near the video
            candidates = []
            for ext in ("*.srt", "*.vtt", "*.ass"):
                candidates.extend(path.parent.glob(path.stem + ext))
                candidates.extend(path.parent.glob(ext))
            # Also check Subtitles folder
            sub_dir = Path(self.downloader.base_download_path) / "Subtitles" if self.downloader else None
            if sub_dir and sub_dir.exists():
                candidates.extend(list(sub_dir.glob("*.srt"))[:10])
                candidates.extend(list(sub_dir.glob("*.vtt"))[:10])
            # Dedup
            seen = set()
            unique = []
            for p in candidates:
                if p not in seen and p.is_file():
                    seen.add(p)
                    unique.append(p)

            def apply(p):
                def _do(e):
                    _close_dialog(self.page, menu)
                    rebuild_video(p)
                    sub_btn.text = f"字幕 ({p.stem[:20]})"
                    _show_snack(self.page, f"已載入字幕: {p.name}")
                    self.page.update()
                return _do

            def turn_off(e):
                _close_dialog(self.page, menu)
                rebuild_video(None)
                sub_btn.text = "字幕 (關)"
                _show_snack(self.page, "已關閉字幕")
                self.page.update()

            def download_subs(e):
                _close_dialog(self.page, menu)
                if not url:
                    _show_snack(self.page, "冇原始 URL，無法下載字幕")
                    return
                self.url_field.value = url
                self._on_download_subs()
                # After download, user can reopen menu to pick the new file

            items = [ft.TextButton("關閉字幕", on_click=turn_off)]
            for p in unique[:15]:
                items.append(ft.TextButton(p.name, on_click=apply(p)))
            if url:
                items.append(ft.TextButton("下載字幕...", on_click=download_subs))
            if not unique and not url:
                items.append(ft.Text("冇找到字幕檔"))
            menu = ft.AlertDialog(
                title=ft.Text("字幕"),
                content=ft.Column(items, tight=True, scroll=ft.ScrollMode.AUTO, height=280),
            )
            _open_dialog(self.page, menu)

        sub_btn.on_click = open_sub_menu

        dub_status = ft.Text("")
        dub_ring = ft.ProgressRing(visible=False, width=18, height=18)
        dub_bar = ft.ProgressBar(value=0, visible=False, width=160)

        def start_dub(lang_code, lang_label, max_seconds=None):
            scope = f"頭 {max_seconds // 60} 分鐘" if max_seconds else "全片"
            dub_ring.visible = True
            dub_bar.visible = True
            dub_bar.value = 0
            dub_status.value = f"準備轉做 {lang_label}（{scope}）..."
            self.page.update()

            def progress(message, percent):
                dub_status.value = f"{lang_label}: {message}"
                dub_bar.value = max(0.0, min(1.0, (percent or 0) / 100.0))
                try:
                    self.page.update()
                except Exception:
                    pass

            def work():
                try:
                    from ytvault.core.dubber import Dubber
                    from ytvault.core.dub_models import DubbingConfig
                    source = url or str(path)
                    cfg = DubbingConfig(
                        target_language=lang_code,
                        tts_engine=getattr(self.settings, "tts_engine", "edge") or "edge",
                        max_seconds=max_seconds,
                    )
                    result = Dubber(self.downloader, progress_callback=progress).run_full_dub(source, cfg)
                    if getattr(result, "error", None):
                        dub_status.value = f"失敗: {result.error}"
                    else:
                        dub_status.value = f"完成: {lang_label}"
                        dub_bar.value = 1
                        out = getattr(result, "output_path", None) or getattr(result, "audio_path", None)
                        if out:
                            _show_snack(self.page, f"已儲存: {out}")
                except Exception as ex:
                    dub_status.value = f"失敗: {ex}"
                dub_ring.visible = False
                self.page.update()

            threading.Thread(target=work, daemon=True).start()

        def open_dub_menu(_e=None):
            def pick(code, label):
                def _do(e):
                    _close_dialog(self.page, menu)
                    scope = ft.AlertDialog(
                        title=ft.Text(f"轉做 {label}"),
                        content=ft.Text("長片建議先轉頭 5 分鐘試效果。"),
                        actions=[
                            ft.TextButton("頭 5 分鐘", on_click=lambda e: (
                                _close_dialog(self.page, scope), start_dub(code, label, 300)
                            )),
                            ft.TextButton("全片", on_click=lambda e: (
                                _close_dialog(self.page, scope), start_dub(code, label, None)
                            )),
                        ],
                    )
                    _open_dialog(self.page, scope)
                return _do
            langs = [("yue", "廣東話"), ("en", "English"), ("zh", "普通話")]
            items = [ft.TextButton(label, on_click=pick(code, label)) for code, label in langs]
            menu = ft.AlertDialog(
                title=ft.Text("AI 轉音軌"),
                content=ft.Column(items, tight=True),
            )
            _open_dialog(self.page, menu)

        dub_btn = ft.TextButton("AI 轉音軌", icon=ICONS.RECORD_VOICE_OVER, on_click=open_dub_menu)
        local_actions = [sub_btn, dub_btn]
        dlg = ft.AlertDialog(
            modal=False,
            title=ft.Row([title_text, ft.Container(expand=True), info_text]),
            content=ft.Column([
                body,
                ft.Row([dub_ring, dub_status, dub_bar], spacing=8),
                ft.Row(local_actions, wrap=True) if self.is_mobile else ft.Container(),
            ], tight=True),
            actions=[ft.TextButton("關閉", icon=ICONS.CLOSE, on_click=close)] if self.is_mobile else [
                sub_btn, dub_btn, ft.TextButton("關閉", icon=ICONS.CLOSE, on_click=close),
            ],
            on_dismiss=close,
        )
        def _on_key(e):
            if e.key == "Escape":
                close()
        self.page.on_keyboard_event = _on_key
        _open_dialog(self.page, dlg)
        self.page.update()

        try:
            rebuild_video(None)
            self.status_text.value = f"播放本地: {path.name} ({info_text.value})"
        except Exception as ex:
            body.content = ft.Text(f"無法播放本地檔案: {ex}", color="white")
            self.status_text.value = f"本地播放失敗: {ex}"
        self.page.update()

    def play_url(self, url: str, title: str = ""):
        """Open the player immediately and start playback in the background.
        If the video is already downloaded, play the local file instead of streaming.
        """
        url = (url or "").strip()
        if not url:
            self.status_text.value = "請輸入 URL"
            self.page.update()
            return

        local_path = self._find_local_video(url)
        if local_path:
            self.status_text.value = f"播放本地檔案: {local_path.name}"
            self._play_local_in_player(local_path, title or local_path.stem, url=url)
            return

        pw, ph = self._player_size()
        body = ft.Container(
            width=pw,
            height=ph,
            bgcolor="black",
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                [ft.ProgressRing(), ft.Text("正在準備播放...", color="white")],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )
        title_text = ft.Text(title or "播放", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        state = {"video": None}

        def close(_e=None):
            # Do not call video.pause() — it frequently times out in flet-video.
            _close_dialog(self.page, dlg)
            self.page.on_keyboard_event = None

        def start_download(fmt_id, is_audio):
            """Start a download of the current URL at the chosen format, then close the player."""
            self.url_field.value = url
            preset = get_format(fmt_id)
            if hasattr(self, "quality_dropdown"):
                self.quality_dropdown.value = fmt_id
            if hasattr(self, "audio_only_switch"):
                self.audio_only_switch.value = is_audio
            _close_dialog(self.page, dlg)
            self.page.on_keyboard_event = None
            self.page.update()
            if preset.id == "script":
                self._on_download_subs()
                return
            category = self._suggest_category_for_url(url)
            if category not in [o.key for o in self.category_dropdown.options]:
                self.organizer.add_category(category)
                self._refresh_categories()
            self.category_dropdown.value = category
            self.progress_bar.visible = True
            self.progress_bar.value = 0
            vid_title = self._title_for(url, title)
            self.status_text.value = f"開始下載 ({preset.label}) · {vid_title[:40]}"
            self.home_dl_status.value = f"開始下載 · {preset.label} · {vid_title[:50]}"
            self.home_dl_status.visible = True
            self.home_dl_bar.value = 0
            self.home_dl_bar.visible = True
            _show_snack(self.page, f"已開始下載 {vid_title[:40]}")
            self.page.update()

            def task():
                try:
                    result_path = self.downloader.download(
                        url,
                        category=category,
                        quality=preset.format_selector,
                        audio_only=is_audio,
                        is_playlist=bool(self.playlist_switch.value),
                        format_id=preset.id,
                    )
                    done_title = result_path.stem
                    if "[" in done_title:
                        done_title = done_title[:done_title.rfind("[")].strip() or done_title
                    self.status_text.value = f"下載完成: {done_title}"
                    self.home_dl_status.value = f"下載完成 · {done_title[:50]}"
                    self.home_dl_status.visible = True
                    self._remember_url(url, done_title)
                    self._record_download(url, "success", done_title)
                    self._refresh_library()
                except Exception as ex:
                    self.status_text.value = f"下載失敗: {ex}"
                    self.home_dl_status.value = f"下載失敗: {ex}"
                    self.home_dl_status.visible = True
                    self._record_download(url, "failed", vid_title, str(ex))
                finally:
                    self.progress_bar.visible = False
                    self.page.update()

            threading.Thread(target=task, daemon=True).start()

        download_menu = ft.PopupMenuButton(
            icon=ICONS.DOWNLOAD,
            tooltip="下載",
            items=[
                ft.PopupMenuItem(content=ft.Text("1080p"), on_click=lambda e: start_download("1080", False)),
                ft.PopupMenuItem(content=ft.Text("720p"), on_click=lambda e: start_download("720", False)),
                ft.PopupMenuItem(content=ft.Text("480p"), on_click=lambda e: start_download("480", False)),
                ft.PopupMenuItem(content=ft.Text("360p"), on_click=lambda e: start_download("360", False)),
                ft.PopupMenuItem(content=ft.Text("純音軌 (MP3)"), on_click=lambda e: start_download("mp3", True)),
                ft.PopupMenuItem(content=ft.Text("純音軌 (FLAC)"), on_click=lambda e: start_download("flac", True)),
                ft.PopupMenuItem(content=ft.Text("只下載字幕"), on_click=lambda e: start_download("script", False)),
            ],
        )

        def queue_this(_e=None):
            self.queue.add(url)
            self._refresh_queue()
            _show_snack(self.page, f"已加入佇列: {title or url}")

        # Popup menus do not need a second dialog, so they work inside the player.
        quality_menu = ft.PopupMenuButton(
            icon=ICONS.HIGH_QUALITY if hasattr(ICONS, "HIGH_QUALITY") else ICONS.SETTINGS,
            tooltip="解像度",
            items=[
                ft.PopupMenuItem(content=ft.Text("1080p"), on_click=lambda e: self._player_set_quality(1080)),
                ft.PopupMenuItem(content=ft.Text("720p"), on_click=lambda e: self._player_set_quality(720)),
                ft.PopupMenuItem(content=ft.Text("480p"), on_click=lambda e: self._player_set_quality(480)),
                ft.PopupMenuItem(content=ft.Text("360p"), on_click=lambda e: self._player_set_quality(360)),
            ],
        )
        sub_menu = ft.PopupMenuButton(
            icon=ICONS.SUBTITLES if hasattr(ICONS, "SUBTITLES") else ICONS.TEXT_FIELDS,
            tooltip="字幕",
            items=[ft.PopupMenuItem(content=ft.Text("載入中..."))],
        )
        current_height = {"h": 720}
        self._player_state = {
            "url": url,
            "height": current_height,
            "sub_menu": sub_menu,
            "body": None,
            "rebuild": None,
            "subs": {},
            "langs": [],
        }

        pw, ph = self._player_size()
        body = ft.Container(
            width=pw,
            height=ph,
            bgcolor="black",
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                [ft.ProgressRing(), ft.Text("正在準備播放...", color="white")],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )
        self._player_state["body"] = body
        title_text = ft.Text(title or "播放", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        state = {"video": None}
        dub_status = ft.Text("")
        dub_ring = ft.ProgressRing(visible=False, width=18, height=18)
        dub_bar = ft.ProgressBar(value=0, visible=False, width=160)

        def start_dub(lang_code, lang_label, max_seconds=None):
            scope = f"頭 {max_seconds // 60} 分鐘" if max_seconds else "全片"
            dub_ring.visible = True
            dub_bar.visible = True
            dub_bar.value = 0
            dub_status.value = f"準備轉做 {lang_label}（{scope}）..."
            self.page.update()

            def progress(message, percent):
                dub_status.value = f"{lang_label}: {message}"
                dub_bar.value = max(0.0, min(1.0, (percent or 0) / 100.0))
                try:
                    self.page.update()
                except Exception:
                    pass

            def work():
                try:
                    from ytvault.core.dubber import Dubber
                    from ytvault.core.dub_models import DubbingConfig
                    cfg = DubbingConfig(
                        target_language=lang_code,
                        tts_engine=getattr(self.settings, "tts_engine", "edge") or "edge",
                        max_seconds=max_seconds,
                    )
                    result = Dubber(self.downloader, progress_callback=progress).run_full_dub(url, cfg)
                    if getattr(result, "error", None):
                        dub_status.value = f"失敗: {result.error}"
                    else:
                        dub_status.value = f"完成: {lang_label}"
                        dub_bar.value = 1
                        out = getattr(result, "output_path", None) or getattr(result, "audio_path", None)
                        if out:
                            _show_snack(self.page, f"已儲存: {out}")
                except Exception as ex:
                    dub_status.value = f"失敗: {ex}"
                dub_ring.visible = False
                self.page.update()

            threading.Thread(target=work, daemon=True).start()

        def open_dub_menu(_e=None):
            def pick(code, label):
                def _do(e):
                    _close_dialog(self.page, menu)
                    scope = ft.AlertDialog(
                        title=ft.Text(f"轉做 {label}"),
                        content=ft.Text("長片建議先轉頭 5 分鐘試效果。"),
                        actions=[
                            ft.TextButton("頭 5 分鐘", on_click=lambda e: (
                                _close_dialog(self.page, scope), start_dub(code, label, 300)
                            )),
                            ft.TextButton("全片", on_click=lambda e: (
                                _close_dialog(self.page, scope), start_dub(code, label, None)
                            )),
                        ],
                    )
                    _open_dialog(self.page, scope)
                return _do
            langs = [("yue", "廣東話"), ("en", "English"), ("zh", "普通話")]
            items = [ft.TextButton(label, on_click=pick(code, label)) for code, label in langs]
            menu = ft.AlertDialog(title=ft.Text("AI 轉音軌"), content=ft.Column(items, tight=True))
            _open_dialog(self.page, menu)

        dub_btn = ft.TextButton("AI 轉音軌", icon=ICONS.RECORD_VOICE_OVER, on_click=open_dub_menu)
        stream_actions = [
            quality_menu, sub_menu, download_menu, dub_btn,
            ft.TextButton("加入佇列", icon=ICONS.QUEUE if hasattr(ICONS, "QUEUE") else ICONS.ADD, on_click=queue_this),
        ]

        def close(_e=None):
            _close_dialog(self.page, dlg)
            self.page.on_keyboard_event = None

        dlg = ft.AlertDialog(
            modal=False,
            title=title_text,
            content=ft.Column([
                body,
                ft.Row([dub_ring, dub_status, dub_bar], spacing=8),
                ft.Row(stream_actions, wrap=True) if self.is_mobile else ft.Container(),
            ], tight=True),
            actions=[ft.TextButton("關閉", icon=ICONS.CLOSE, on_click=close)] if self.is_mobile else stream_actions + [
                ft.TextButton("關閉", icon=ICONS.CLOSE, on_click=close),
            ],
            on_dismiss=close,
        )
        def _on_key(e):
            if e.key == "Escape":
                close()
        self.page.on_keyboard_event = _on_key
        _open_dialog(self.page, dlg)
        self.page.update()

        def fail(message: str):
            body.content = ft.Column(
                [
                    ft.Icon(ICONS.ERROR_OUTLINE if hasattr(ICONS, "ERROR_OUTLINE") else ICONS.ERROR, color=COLORS.RED, size=40),
                    ft.Text("播放失敗", color="white", size=18, weight=ft.FontWeight.BOLD),
                    ft.Text(message, color="#dddddd", selectable=True, text_align=ft.TextAlign.CENTER),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            )
            self.status_text.value = f"播放失敗: {message}"
            self.page.update()

        def task(height=None):
            h = height or current_height["h"]
            try:
                pb = self.streamer.get_playback(url, max_height=h)
            except Exception as ex:
                fail(str(ex))
                return
            try:
                from flet_video import Video, VideoMedia
            except ImportError:
                fail("請安裝 flet-video 以支援播放: pip install flet-video")
                return
            try:
                kwargs = {}
                is_bili = "bilibili" in (url or "").lower() or "b23.tv" in (url or "").lower()
                if pb.get("audio") or is_bili:
                    from flet_video.types import VideoConfiguration
                    props = {}
                    if pb.get("audio"):
                        props["audio-file"] = pb["audio"]
                    if is_bili:
                        # Bilibili CDN rejects requests without a Referer, which drops the audio
                        props["referrer"] = "https://www.bilibili.com/"
                        props["http-header-fields"] = "Referer: https://www.bilibili.com/,Origin: https://www.bilibili.com"
                        props["user-agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    if props:
                        kwargs["configuration"] = VideoConfiguration(mpv_properties=props)
                media = VideoMedia(pb["video"], http_headers=pb.get("headers") or None)
                # Do not auto-download subtitles on play (YouTube 429s easily).
                # User picks a language from the subtitle button instead.
                available_langs = []  # list of (lang, label)
                subs = {}
                try:
                    subs = self.downloader.list_subtitles(url) or {}
                    manual = subs.get("manual") or {}
                    auto = subs.get("auto") or {}
                    prefer = list(_PLAYBACK_SUB_LANGS)
                    seen = set()
                    def collect(bucket, prefix=""):
                        for lang in prefer + list(bucket.keys()):
                            if lang in seen or lang not in bucket or not bucket[lang]:
                                continue
                            name = None
                            for fmt in bucket[lang]:
                                name = fmt.get("name")
                                if name:
                                    break
                            label = f"{prefix}{name}" if name else f"{prefix}{lang}"
                            available_langs.append((lang, label))
                            seen.add(lang)
                    collect(manual)
                    collect(auto, "自動: ")
                except Exception:
                    logger.warning("list subtitles failed", exc_info=True)
                    available_langs = []

                current_sub_path = None
                current_sub_lang = None
                # Subtitles are loaded only when the user picks one (avoids 429).

                video = Video(playlist=[media], expand=True, autoplay=True, **kwargs)
                state["video"] = video
                body.content = video

                def _rebuild_with_sub(path_or_none, lang=None):
                    new_kwargs = {}
                    is_bili = "bilibili" in (url or "").lower() or "b23.tv" in (url or "").lower()
                    if pb.get("audio") or is_bili:
                        from flet_video.types import VideoConfiguration
                        props = {}
                        if pb.get("audio"):
                            props["audio-file"] = pb["audio"]
                        if is_bili:
                            props["referrer"] = "https://www.bilibili.com/"
                            props["http-header-fields"] = "Referer: https://www.bilibili.com/,Origin: https://www.bilibili.com"
                            props["user-agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                        if props:
                            new_kwargs["configuration"] = VideoConfiguration(mpv_properties=props)
                    if path_or_none:
                        from flet_video.types import VideoSubtitleTrack
                        track = VideoSubtitleTrack(src=str(path_or_none), title=lang or "sub", language=lang or "und")
                        new_kwargs["subtitle_track"] = track
                    new_video = Video(playlist=[media], expand=True, autoplay=True, **new_kwargs)
                    state["video"] = new_video
                    body.content = new_video
                    self.page.update()

                self._player_state["rebuild"] = _rebuild_with_sub
                self._player_state["subs"] = subs
                self._player_state["langs"] = available_langs
                self._player_state["url"] = url

                # Populate the subtitle popup menu now that we know the languages
                sub_items = []
                for lang, label in available_langs:
                    sub_items.append(ft.PopupMenuItem(
                        content=ft.Text(label),
                        on_click=lambda e, lg=lang, lb=label: self._player_load_subtitle(lg, lb),
                    ))
                if not sub_items:
                    sub_items = [ft.PopupMenuItem(content=ft.Text("冇字幕"))]
                sub_menu.items = sub_items
                try:
                    sub_menu.update()
                except Exception:
                    pass

                if pb.get("title"):
                    title_text.value = pb["title"]
                self.status_text.value = "播放中"
                self.page.update()
            except Exception as ex:
                fail(str(ex))

        threading.Thread(target=lambda: task(height=current_height["h"]), daemon=True).start()

    def _player_set_quality(self, height: int):
        """Called from the quality popup menu in the player."""
        st = getattr(self, "_player_state", None)
        if not st:
            return
        st["height"]["h"] = height
        body = st.get("body")
        if body is not None:
            body.content = ft.Column(
                [ft.ProgressRing(), ft.Text(f"切換到 {height}p...", color="white")],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            )
            self.page.update()
        _show_snack(self.page, f"切換到 {height}p")
        # Re-play at the new height
        url = st.get("url")
        if url:
            self.play_url(url)

    def _player_load_subtitle(self, lang: str, label: str):
        """Called from the subtitle popup menu in the player."""
        st = getattr(self, "_player_state", None)
        if not st:
            return
        url = st.get("url") or ""
        subs = st.get("subs") or {}
        rebuild = st.get("rebuild")
        def load():
            try:
                forced = {
                    "manual": {lang: (subs.get("manual") or {}).get(lang, [])},
                    "auto": {lang: (subs.get("auto") or {}).get(lang, [])},
                }
                fetched = _fetch_playback_subtitle(
                    forced, url + "|" + lang, url=url, downloader=self.downloader, prefer_langs=[lang]
                )
                if fetched and rebuild:
                    path, got_lang = fetched
                    rebuild(path, got_lang)
                    _show_snack(self.page, f"字幕: {label}")
                else:
                    _show_snack(self.page, "無法載入字幕（可能 429，請稍後再試）")
            except Exception as ex:
                _show_snack(self.page, f"字幕載入失敗: {ex}")
            self.page.update()
        threading.Thread(target=load, daemon=True).start()

    # ------------------------------------------------------- poster home
    def _save_interests(self, values):
        s = self.settings
        s.interests = list(values)
        self.config.user_settings = s
        self.settings = self.config.user_settings
        if hasattr(self, "set_interests"):
            self.set_interests.value = ", ".join(s.interests)

    def _on_category_selected(self, e=None):
        category = self.category_dropdown.value
        if category and hasattr(self, "poster_browser"):
            self.poster_browser.select_category(category)

    def _poster_open(self, item):
        """Details: fill the URL field, open the link panel and fetch info."""
        self.url_field.value = item.url
        self._open_link_panel()
        self._on_fetch_info()

    def _poster_download(self, item):
        self.url_field.value = item.url
        # Auto-pick category by site so YouTube never lands in Bilibili folder
        suggested = self._suggest_category_for_url(item.url)
        if suggested not in [o.key for o in self.category_dropdown.options]:
            self.organizer.add_category(suggested)
            self._refresh_categories()
        self.category_dropdown.value = suggested
        self.page.update()
        self._on_download(None)

    def _poster_queue(self, item):
        self.url_field.value = item.url
        suggested = self._suggest_category_for_url(item.url)
        if suggested not in [o.key for o in self.category_dropdown.options]:
            self.organizer.add_category(suggested)
            self._refresh_categories()
        self.category_dropdown.value = suggested
        self.page.update()
        self._on_add_queue(None)

    def _poster_stream(self, item):
        """Poster / hero click: play immediately."""
        self.url_field.value = item.url
        self.play_url(item.url, item.title)

    def _suggest_category_for_url(self, url: str) -> str:
        """Decide storage category from the URL site. Never leave YouTube in Bilibili."""
        u = (url or "").lower()
        if "bilibili.com" in u or "b23.tv" in u:
            return "Bilibili"
        # YouTube / others: prefer channel name later; default folder is YouTube
        return "YouTube"

    # ------------------------------------------------------- dubbing
    def _on_dub_progress(self, message: str, percent: float):
        self.dub_status_text.value = message
        self.dub_progress_bar.value = percent / 100.0
        self.page.update()

    def _on_dub(self, e):
        url = (self.url_field.value or "").strip()
        if not url:
            self.dub_status_text.value = "請先輸入 URL"
            self.page.update()
            return

        config = DubbingConfig(
            source_language="auto",
            target_language=self.target_lang_dropdown.value or "en",
            llm_base_url=(self.llm_url_field.value or "").strip() or "http://localhost:1234/v1",
            llm_model=(self.llm_model_field.value or "").strip() or "qwen2.5-7b-instruct",
            tts_voice=(self.tts_voice_field.value or "").strip() or "en-US-AriaNeural",
            tts_engine=self.settings.tts_engine or "edge",
            whisper_model="base",
            output_dir=self.downloader.base_download_path / "Dubbing",
        )
        self.config.llm_base_url = config.llm_base_url
        self.config.llm_model = config.llm_model

        self.dub_progress_bar.visible = True
        self.dub_progress_bar.value = 0
        self.dub_status_text.value = "開始配音流程..."
        self.page.update()

        def task():
            try:
                result = self.dubber.run_full_dub(url, config)
                if result.status == "audio_ready":
                    self.dub_status_text.value = f"配音完成！音軌同 SRT 已儲存到: {result.audio_path.parent if result.audio_path else config.output_dir}"
                else:
                    self.dub_status_text.value = f"配音失敗: {result.error or result.status}"
            except Exception as ex:
                self.dub_status_text.value = f"配音錯誤: {ex}"
            finally:
                self.dub_progress_bar.visible = False
                self.page.update()

        threading.Thread(target=task, daemon=True).start()

    # ------------------------------------------------------- library
    def _build_library_view(self) -> ft.Column:
        self.library_list = ft.ListView(expand=True, spacing=5)
        return ft.Column([self.library_list], expand=True)

    def _rebuild_library_view(self, files=None):
        if files is None:
            files = self.library.list_files(limit=200)
        layout = getattr(self, "library_layout", "list")
        size = getattr(self, "library_size", "medium")
        self.library_container.content = build_library_view(
            files,
            on_play=self._play_local,
            on_delete=self._on_library_delete,
            on_search=self._on_library_search,
            layout=layout,
            size=size,
            on_mode_change=self._on_library_mode,
            mobile=self.is_mobile,
        )

    def _on_library_mode(self, layout: str, size: str):
        self.library_layout = layout
        self.library_size = size
        self._refresh_library()

    def _refresh_library(self):
        self._rebuild_library_view()
        self.page.update()

    def _on_library_search(self, query: str):
        query = (query or "").strip()
        files = self.library.search(query) if query else self.library.list_files(limit=200)
        self._rebuild_library_view(files)
        self.page.update()

    def _on_library_delete(self, path: Path):
        if self.library.delete(Path(path)):
            self.status_text.value = f"已刪除: {Path(path).name}"
        else:
            self.status_text.value = f"刪除失敗: {path}"
        self._refresh_library()

    def _refresh_categories(self):
        cats = self.organizer.list_categories()
        self.category_dropdown.options = [ft.dropdown.Option(c) for c in cats] or [ft.dropdown.Option("Uncategorized")]
        if cats:
            self.category_dropdown.value = cats[0]
        self.page.update()

    # ------------------------------------------------------- home actions
    def _remember_url(self, url: str, title: str = ""):
        try:
            self.subscriptions.add_recent(url, title)
        except Exception:
            logger.debug("recent save failed", exc_info=True)
        self._refresh_recent()

    def _refresh_recent(self):
        self.recent_row.controls.clear()
        for item in self.subscriptions.get_recent():
            url = item.get("url", "")
            label = item.get("title") or url
            self.recent_row.controls.append(
                ft.TextButton(label[:40], tooltip=url, on_click=lambda e, u=url: self._use_recent(u))
            )
        self.page.update()

    def _use_recent(self, url: str):
        self.url_field.value = url
        self.page.update()
        self._on_fetch_info()

    def _on_clear_recent(self, e):
        self.subscriptions.clear_recent()
        self._refresh_recent()

    def _on_fetch_info(self, e=None):
        url = (self.url_field.value or "").strip()
        if not url:
            self.status_text.value = "請輸入 URL"
            self.page.update()
            return
        self.status_text.value = "正在取得資訊..."
        self.page.update()

        def task():
            try:
                info = self.downloader.get_video_info(url)
                self.current_info = info
                self.info_text.value = f"標題: {info.title}\n頻道: {info.channel}\n時長: {info.duration or 'N/A'} 秒"
                suggested = self.organizer.get_category_for_channel(info.channel)
                if "bilibili.com" in url.lower():
                    suggested = "Bilibili"
                if suggested not in [o.key for o in self.category_dropdown.options]:
                    self.organizer.add_category(suggested)
                    self._refresh_categories()
                self.category_dropdown.value = suggested
                self.status_text.value = "資訊已載入"
                self._remember_url(url, info.title)
            except Exception as ex:
                self.info_text.value = f"錯誤: {ex}"
                self.status_text.value = "取得資訊失敗"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()


    def _on_list_formats(self, e=None):
        url = (self.url_field.value or "").strip()
        if not url:
            self.sub_status.value = "請先輸入 URL"
            self.page.update()
            return
        self.sub_status.value = "正在列出格式..."
        self.page.update()
        def task():
            try:
                fmts = self.downloader.list_formats(url)
                lines = [f"{f['id']:6} {str(f['res'] or ''):8} {f['ext'] or '':4} v={f['vcodec'] or '-'} a={f['acodec'] or '-'}" for f in fmts[:40]]
                text = "\n".join(lines) or "冇格式"
                def apply():
                    self.sub_status.value = f"共 {len(fmts)} 個格式（顯示前 40）"
                    self.info_text.value = text
                    self.page.update()
                self.page.run_task(apply) if hasattr(self.page, "run_task") else apply()
            except Exception as ex:
                def apply():
                    self.sub_status.value = f"列出格式失敗: {ex}"
                    self.page.update()
                self.page.run_task(apply) if hasattr(self.page, "run_task") else apply()
        import threading
        threading.Thread(target=task, daemon=True).start()

    def _on_list_subs(self, e=None):
        url = (self.url_field.value or "").strip()
        if not url:
            self.sub_status.value = "請先輸入 URL"
            self.page.update()
            return
        self.sub_status.value = "正在查詢可用字幕..."
        self.page.update()

        def task():
            try:
                data = self.downloader.list_subtitles(url)
                manual = list((data.get("manual") or {}).keys())
                auto = list((data.get("auto") or {}).keys())
                # Prefer showing original / common langs, truncate long auto list
                auto_show = [a for a in auto if "orig" in a.lower() or a.split("-")[0] in ("en", "zh", "ja", "ko")][:12]
                lines = []
                if manual:
                    lines.append("人手字幕: " + ", ".join(manual[:15]))
                if auto_show:
                    lines.append("自動字幕: " + ", ".join(auto_show))
                if not lines:
                    lines.append("此影片冇可用字幕（之後可用 Whisper 產生）")
                self.sub_status.value = "\n".join(lines)
            except Exception as ex:
                self.sub_status.value = f"查詢字幕失敗: {ex}"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _on_download_subs(self, e=None):
        """Download subtitles only, with language selection and preview."""
        url = (self.url_field.value or "").strip()
        if not url:
            self.sub_status.value = "請先輸入 URL"
            self.page.update()
            return
        self.sub_status.value = "正在查詢可用字幕..."
        self.page.update()

        def task():
            try:
                data = self.downloader.list_subtitles(url)
                manual = data.get("manual") or {}
                auto = data.get("auto") or {}
                langs = []
                for lang in list(manual.keys()) + list(auto.keys()):
                    if lang not in [l[0] for l in langs]:
                        label = lang
                        if lang in auto and lang not in manual:
                            label = f"{lang} (自動)"
                        langs.append((lang, label))
                if not langs:
                    self.sub_status.value = "此影片冇可用字幕"
                    self.page.update()
                    return
                # Show picker on UI thread
                def show_picker():
                    selected = {"langs": set()}
                    checks = []
                    for lang, label in langs[:30]:
                        cb = ft.Checkbox(label=label, value=(lang in ("zh-HK", "zh-Hant", "en")))
                        checks.append((lang, cb))
                    def do_download(e):
                        chosen = [lang for lang, cb in checks if cb.value]
                        if not chosen:
                            _show_snack(self.page, "請至少選一種語言")
                            return
                        _close_dialog(self.page, picker)
                        self.sub_status.value = f"正在下載字幕: {', '.join(chosen)}"
                        self.page.update()
                        def dl():
                            try:
                                files = self.downloader.download_subtitles(url, langs=chosen)
                                if files:
                                    self.sub_status.value = f"已下載 {len(files)} 個字幕"
                                    self._preview_subtitle(files[0])
                                else:
                                    self.sub_status.value = "冇下載到字幕"
                            except Exception as ex:
                                self.sub_status.value = f"下載失敗: {ex}"
                            self.page.update()
                        threading.Thread(target=dl, daemon=True).start()
                    picker = ft.AlertDialog(
                        title=ft.Text("選擇要下載的字幕語言"),
                        content=ft.Column(
                            [ft.Text("可選多個", size=12)] + [cb for _, cb in checks],
                            tight=True, scroll=ft.ScrollMode.AUTO, height=320,
                        ),
                        actions=[
                            ft.TextButton("取消", on_click=lambda e: _close_dialog(self.page, picker)),
                            ft.TextButton("下載", on_click=do_download),
                        ],
                    )
                    _open_dialog(self.page, picker)
                    self.page.update()
                # Schedule on UI
                self.page.run_thread(show_picker) if hasattr(self.page, "run_thread") else show_picker()
            except Exception as ex:
                self.sub_status.value = f"查詢字幕失敗: {ex}"
                self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _preview_subtitle(self, path: Path):
        """Show a preview window with the downloaded subtitle text."""
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            # Keep first ~400 lines so the dialog stays responsive
            lines = text.splitlines()
            preview = "\n".join(lines[:400])
            if len(lines) > 400:
                preview += f"\n\n... （共 {len(lines)} 行，只顯示前 400 行）"
        except Exception as ex:
            preview = f"無法讀取字幕: {ex}"
        dlg = ft.AlertDialog(
            title=ft.Text(f"字幕預覽 — {path.name}", size=14),
            content=ft.Container(
                content=ft.Text(preview, selectable=True, size=12, font_family="monospace"),
                width=620,
                height=420,
                padding=10,
            ),
            actions=[ft.TextButton("關閉", on_click=lambda e: _close_dialog(self.page, dlg))],
        )
        _open_dialog(self.page, dlg)
        self.page.update()

    def _open_translate_menu(self, e=None):
        """Show language picker prioritizing Cantonese and English."""
        def set_lang(lang, label):
            def _set(ev):
                self.target_lang_dropdown.value = lang
                self.page.update()
                _close_dialog(self.page, dlg)
            return _set
        dlg = ft.AlertDialog(
            title=ft.Text("翻譯成邊種語言"),
            content=ft.Column([
                ft.TextButton("廣東話 (zh-HK)", on_click=set_lang("zh-HK", "廣東話")),
                ft.TextButton("英文 (en)", on_click=set_lang("en", "英文")),
                ft.TextButton("普通話 (zh-CN)", on_click=set_lang("zh-CN", "普通話")),
                ft.TextButton("日文 (ja)", on_click=set_lang("ja", "日文")),
                ft.TextButton("韓文 (ko)", on_click=set_lang("ko", "韓文")),
            ], tight=True, spacing=4),
        )
        _open_dialog(self.page, dlg)

    def _on_translate(self, e=None, mode="sub"):
        """mode='sub' → translate subtitles only; mode='audio' → full dub (sub + TTS)."""
        url = (self.url_field.value or "").strip()
        if not url:
            _show_snack(self.page, "請先輸入 URL")
            return
        target = self.target_lang_dropdown.value or "zh-HK"
        self.dub_status_text.value = f"開始翻譯 ({mode}) → {target}..."
        self.dub_progress_bar.value = 0.05
        self.page.update()

        def task():
            try:
                from ytvault.core.dub_models import DubbingConfig
                config = DubbingConfig(
                    target_language=target,
                    llm_base_url=self.llm_url_field.value or "http://localhost:1234/v1",
                    llm_model=self.llm_model_field.value or "qwen2.5-7b-instruct",
                    tts_voice=self.tts_voice_field.value or "zh-HK-HiuMaanNeural",
                )
                if mode == "sub":
                    result = self.dubber.translate_subtitles_only(url, config)
                else:
                    result = self.dubber.run_full_dub(url, config)
                if result.error:
                    self.dub_status_text.value = f"翻譯失敗: {result.error}"
                else:
                    self.dub_status_text.value = f"完成 ({mode}) → {target}"
                    self.dub_progress_bar.value = 1.0
                    _show_snack(self.page, "翻譯完成")
            except Exception as ex:
                self.dub_status_text.value = f"錯誤: {ex}"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _selected_format(self):
        preset = get_format(self.quality_dropdown.value or "best")
        audio_only = bool(self.audio_only_switch.value) or preset.audio_only
        return preset, audio_only

    def _ask_quality_then(self, action_name: str, callback):
        """Show a TubeMate-style quality picker, then call callback(preset, audio_only)."""
        options = [
            ("1080", "1080p (Full HD)", False),
            ("720", "720p (HD)", False),
            ("480", "480p", False),
            ("360", "360p", False),
            ("240", "240p", False),
            ("mp3", "純音軌 (MP3)", True),
            ("flac", "純音軌 (FLAC 無損)", True),
            ("script", "只下載字幕", False),
        ]
        def pick(fmt_id, is_audio):
            def _do(e):
                dlg.open = False
                _close_dialog(self.page, dlg)
                preset = get_format(fmt_id)
                if hasattr(self, "quality_dropdown"):
                    self.quality_dropdown.value = fmt_id
                if hasattr(self, "audio_only_switch"):
                    self.audio_only_switch.value = is_audio
                # Run after the dialog is gone so it does not get dismissed
                callback(preset, is_audio)
            return _do

        items = []
        for fmt_id, label, is_audio in options:
            icon = ICONS.MUSIC_NOTE if is_audio else (ICONS.VIDEO_FILE if hasattr(ICONS, "VIDEO_FILE") else ICONS.DOWNLOAD)
            items.append(
                ft.TextButton(
                    content=ft.Row([ft.Icon(icon), ft.Text(label)]),
                    on_click=pick(fmt_id, is_audio),
                )
            )
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"{action_name} — 選擇品質"),
            content=ft.Column(items, tight=True, scroll=ft.ScrollMode.AUTO, height=340),
            actions=[ft.TextButton("取消", on_click=lambda e: _close_dialog(self.page, dlg))],
        )
        # Use classic dialog path so it stays open until a choice is made
        dlg.open = True
        self.page.dialog = dlg
        self.page.update()

    def _record_download(self, url: str, status: str, title: str = "", error: str = None, extra: dict = None):
        """Append a direct download to history and refresh the queue page."""
        entry = {"url": url, "status": status, "title": title or url, "error": error}
        if extra:
            entry.update({k: v for k, v in extra.items() if v is not None})
        with self.queue._lock:
            self.queue.history.append(entry)
        self.queue._save_history()
        self._refresh_queue()

    def _title_for(self, url: str, fallback: str = "") -> str:
        if self.current_info and getattr(self.current_info, "title", None):
            return self.current_info.title
        return fallback or url

    def _on_download(self, e):
        url = (self.url_field.value or "").strip()
        if not url:
            return
        def proceed(preset, audio_only):
            if preset.id == "script":
                self._on_download_subs()
                return
            category = self._suggest_category_for_url(url)
            if category not in [o.key for o in self.category_dropdown.options]:
                self.organizer.add_category(category)
                self._refresh_categories()
            self.category_dropdown.value = category
            is_playlist = bool(self.playlist_switch.value)
            vid_title = self._title_for(url)
            self.progress_bar.visible = True
            self.progress_bar.value = 0
            self.status_text.value = f"開始下載 ({preset.label}) · {vid_title[:40]}"
            self.home_dl_status.value = f"開始下載 · {preset.label} · {vid_title[:50]}"
            self.home_dl_status.visible = True
            self.home_dl_bar.value = 0
            self.home_dl_bar.visible = True
            _show_snack(self.page, f"已開始下載 {vid_title[:40]}")
            self.page.update()

            def task():
                info = self.current_info
                if not info or not getattr(info, "title", None):
                    try:
                        info = self.downloader.get_video_info(url)
                        self.current_info = info
                    except Exception:
                        info = None
                real_title = getattr(info, "title", None) or vid_title
                if real_title and real_title != url:
                    self.home_dl_status.value = f"下載中 · {preset.label} · {real_title[:50]}"
                    self.page.update()
                try:
                    result_path = self.downloader.download(
                        url,
                        category=category,
                        quality=preset.format_selector,
                        audio_only=audio_only,
                        is_playlist=is_playlist,
                        format_id=preset.id,
                    )
                    done_title = getattr(info, "title", None) or result_path.stem
                    if "[" in done_title and done_title == result_path.stem:
                        done_title = done_title[:done_title.rfind("[")].strip() or done_title
                    extra = {
                        "duration": getattr(info, "duration", None) if info else None,
                        "uploader": (getattr(info, "uploader", None) or getattr(info, "channel", None)) if info else None,
                    }
                    self.status_text.value = f"下載完成: {done_title}"
                    self.home_dl_status.value = f"下載完成 · {done_title[:50]}"
                    self.home_dl_status.visible = True
                    self._remember_url(url, done_title)
                    self._record_download(url, "success", done_title, extra=extra)
                    self._refresh_library()
                except Exception as ex:
                    self.status_text.value = f"下載失敗: {ex}"
                    self.home_dl_status.value = f"下載失敗: {ex}"
                    self.home_dl_status.visible = True
                    self._record_download(url, "failed", real_title, str(ex))
                finally:
                    self.progress_bar.visible = False
                    self.page.update()

            threading.Thread(target=task, daemon=True).start()

        self._ask_quality_then("下載", proceed)

    def _on_stream(self, e):
        url = (self.url_field.value or "").strip()
        if not url:
            self.status_text.value = "請輸入 URL"
            self.page.update()
            return
        self.play_url(url, self.current_info.title if self.current_info else "")
        return
        self.status_text.value = "正在準備串流..."
        self.page.update()

        def task():
            try:
                stream_url = self.streamer.get_stream_url(url)
                if not stream_url:
                    self.status_text.value = "無法取得串流 URL"
                    self.page.update()
                    return
                self._show_player(stream_url, self.current_info.title if self.current_info else "Streaming")
                self.status_text.value = "串流已開始"
            except Exception as ex:
                self.status_text.value = f"串流失敗: {ex}"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _show_player(self, stream_url: str, title: str):
        try:
            from flet_video import Video, VideoMedia
            video = Video(
                playlist=[VideoMedia(stream_url)],
                expand=True,
                autoplay=True,
            )
            def _build_video(sub_path: Path | None = None):
                from flet_video import Video, VideoMedia
                kwargs = {}
                try:
                    from flet_video.types import VideoSubtitleConfiguration, VideoSubtitleTrack
                    if sub_path and sub_path.exists():
                        track = VideoSubtitleTrack(src=str(sub_path), title=sub_path.stem, language="und")
                        kwargs["subtitle_track"] = track
                except Exception:
                    pass
                media = VideoMedia(stream_url)
                return Video(playlist=[media], expand=True, autoplay=True, **kwargs)

            video = _build_video()

            def _lang_menu(ev):
                base = Path(self.downloader.base_download_path) if self.downloader else Path(".")
                srts = list(base.rglob("*.srt"))[:15]
                if not srts:
                    _show_snack(self.page, "未找到已翻譯字幕檔")
                    return
                def pick(path: Path):
                    def _do(e):
                        nonlocal video
                        video = _build_video(path)
                        dlg.content = ft.Container(video, width=640, height=360)
                        self.page.update()
                        _close_dialog(self.page, lang_dlg)
                        _show_snack(self.page, f"已載入字幕: {path.name}")
                    return _do
                items = [ft.TextButton(s.name, on_click=pick(s)) for s in srts]
                lang_dlg = ft.AlertDialog(
                    title=ft.Text("選擇字幕語言"),
                    content=ft.Column(items, tight=True, scroll=ft.ScrollMode.AUTO),
                )
                _open_dialog(self.page, lang_dlg)

            dlg = ft.AlertDialog(
                title=ft.Row([
                    ft.Text(title, expand=True),
                    ft.IconButton(ICONS.TRANSLATE, tooltip="切換字幕語言", on_click=_lang_menu),
                ]),
                content=ft.Container(video, width=640, height=360),
                actions=[ft.TextButton("關閉", on_click=lambda e: _close_dialog(self.page, dlg))],
            )
            _open_dialog(self.page, dlg)
        except ImportError:
            self.status_text.value = "請安裝 flet-video 以支援串流播放: pip install flet-video"
            _show_snack(self.page, f"串流 URL: {stream_url[:80]}...")
        self.page.update()

    def _play_local(self, path: Path):
        """Play a downloaded file in the same in-app player, not an external app."""
        self._play_local_in_player(path, title=path.stem)

    def _on_progress(self, progress):
        if progress.percent:
            self.progress_bar.value = progress.percent / 100
            self.home_dl_bar.value = progress.percent / 100
        if progress.status == "downloading":
            speed = f"{progress.speed/1024/1024:.1f} MB/s" if progress.speed else ""
            msg = f"下載中 {progress.percent:.1f}% {speed}"
            self.status_text.value = msg
            self.home_dl_status.value = msg
            self.home_dl_status.visible = True
            self.home_dl_bar.visible = True
        elif progress.status == "finished":
            self.status_text.value = "完成"
            self.home_dl_status.value = "下載完成"
            self.home_dl_bar.value = 1
            self.home_dl_status.visible = True
            self.home_dl_bar.visible = True
        self.page.update()

    def _add_category_dialog(self, e):
        name_field = ft.TextField(label="分類名稱")

        def save(e):
            name = (name_field.value or "").strip()
            if name:
                self.organizer.add_category(name)
                self._refresh_categories()
                self.poster_browser.refresh_sources()
                self.page.update()
            _close_dialog(self.page, dlg)

        dlg = ft.AlertDialog(
            title=ft.Text("新增分類"),
            content=name_field,
            actions=[
                ft.TextButton("取消", on_click=lambda e: _close_dialog(self.page, dlg)),
                ft.TextButton("儲存", on_click=save),
            ],
        )
        _open_dialog(self.page, dlg)

    # ------------------------------------------------------- queue
    def _on_add_queue(self, e):
        url = (self.url_field.value or "").strip()
        if not url:
            self.status_text.value = "請輸入 URL"
            self.page.update()
            return

        def proceed(preset, audio_only):
            if preset.id == "script":
                self._on_download_subs()
                return
            meta = {"quality": preset.id, "quality_label": preset.label, "audio_only": audio_only}
            self.queue.add(url, meta)
            self._remember_url(url)
            self.status_text.value = f"已加入佇列 ({preset.label}): {url[:50]}"
            self._refresh_queue()
            def _fetch():
                try:
                    info = self.downloader.get_video_info(url)
                    if info:
                        meta_update = {
                            "title": getattr(info, "title", None) or url,
                            "duration": getattr(info, "duration", None),
                            "uploader": getattr(info, "uploader", None) or getattr(info, "channel", None),
                        }
                        if self.queue.update_meta(url, meta_update):
                            self._refresh_queue()
                except Exception:
                    logger.debug("background info fetch failed", exc_info=True)
            threading.Thread(target=_fetch, daemon=True).start()

        self._ask_quality_then("加入佇列", proceed)

    def _queue_category(self) -> str:
        return self.category_dropdown.value or "Uncategorized"

    def _on_queue_progress(self, message: str, percent: float):
        """Callback from DownloadQueue for progress updates."""
        self.status_text.value = message
        self.queue_status.value = message
        self._queue_percent = percent
        # Also update home-page bar when relevant
        if percent is not None:
            self.home_dl_bar.value = percent / 100.0
            self.home_dl_status.value = message
            self.home_dl_status.visible = True
            self.home_dl_bar.visible = True
        try:
            self._refresh_queue()
        except Exception:
            pass
        self.page.update()

    def _on_queue_start(self, e):
        self.queue_status.value = "佇列開始下載" if self.queue.queue else "佇列係空，冇嘢可以開始"
        preset, audio_only = self._selected_format()
        self.queue.start(category=self._queue_category(), quality=preset.format_selector,
                         audio_only=audio_only, is_playlist=bool(self.playlist_switch.value),
                         format_id=preset.id)
        self._refresh_queue()

    def _on_queue_stop(self, e):
        self.queue.stop()
        self.queue_status.value = "已要求停止（會喺下一個項目前停下）"
        self._refresh_queue()

    def _on_queue_retry(self, e):
        preset, audio_only = self._selected_format()
        self.queue.retry_failed(category=self._queue_category(), quality=preset.format_selector,
                                audio_only=audio_only, is_playlist=bool(self.playlist_switch.value),
                                format_id=preset.id)
        self.queue_status.value = "已重新加入失敗項目（如有）"
        self._refresh_queue()

    def _on_queue_remove(self, index: int):
        self.queue.remove(index)
        self.queue_status.value = "已從佇列移除"
        self._refresh_queue()

    def _on_backfill_history(self, e=None):
        """Background backfill of missing titles in history."""
        self.queue_status.value = "正在重新載入標題…"
        self.page.update()

        def _work():
            def _prog(done, total, title):
                self.queue_status.value = f"載入標題 {done}/{total}: {title[:40]}"
                self.page.update()
            try:
                n = self.queue.backfill_history_titles(progress_cb=_prog)
                self.queue_status.value = f"已更新 {n} 個標題"
                self._refresh_queue()
            except Exception as ex:
                self.queue_status.value = f"載入失敗: {ex}"
                self.page.update()

        threading.Thread(target=_work, daemon=True).start()

    def _refresh_queue(self):
        try:
            self.queue_list.controls.clear()
            with self.queue._lock:
                pending = list(self.queue.queue)
                history = list(self.queue.history[-50:])
            current = self.queue.current
            active = list(getattr(self.queue, "active", []) or [])
            if active or current:
                shown = active or [current]
                for url in shown:
                    title = url
                    with self.queue._lock:
                        for item in self.queue.queue:
                            item_url = item if isinstance(item, str) else item.get("url")
                            if item_url == url and isinstance(item, dict) and item.get("title"):
                                title = item["title"]
                                break
                    self.queue_list.controls.append(
                        ft.ListTile(
                            leading=ft.Icon(ICONS.DOWNLOAD),
                            title=ft.Text(f"下載中: {title}", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            subtitle=ft.ProgressBar(value=pct / 100.0 if pct else None, color="#4CAF50"),
                        )
                    )
            for i, item in enumerate(pending):
                if isinstance(item, str):
                    display = item
                    tooltip = item
                else:
                    display = item.get("title") or item.get("url") or ""
                    tooltip = item.get("url") or display
                    qlabel = item.get("quality_label")
                    if qlabel:
                        display = f"{display}  ·  {qlabel}"
                    dur = item.get("duration")
                    if dur:
                        m, s = divmod(int(dur), 60)
                        h, m = divmod(m, 60)
                        dur_str = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
                        display = f"{display}  ({dur_str})"
                self.queue_list.controls.append(
                    ft.ListTile(
                        title=ft.Text(display, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        tooltip=tooltip,
                        trailing=ft.IconButton(ICONS.DELETE, on_click=lambda e, idx=i: self._on_queue_remove(idx)),
                    )
                )
            self.history_list.controls.clear()
            def _fmt_duration(sec):
                if not sec:
                    return ""
                try:
                    sec = int(sec)
                    m, s = divmod(sec, 60)
                    h, m = divmod(m, 60)
                    if h:
                        return f"{h}:{m:02d}:{s:02d}"
                    return f"{m}:{s:02d}"
                except Exception:
                    return ""

            for h in reversed(history):
                ok = h.get("status") == "success"
                title = h.get("title") or h.get("url") or ""
                dur = _fmt_duration(h.get("duration"))
                if h.get("status") == "skipped":
                    status_txt = "已跳過（已下載）"
                    ok = True
                else:
                    status_txt = "成功" if ok else f"失敗: {h.get('error') or ''}"
                sub_parts = [status_txt]
                if dur:
                    sub_parts.append(dur)
                if h.get("uploader"):
                    sub_parts.append(h["uploader"])
                self.history_list.controls.append(
                    ft.ListTile(
                        leading=ft.Icon(ICONS.CHECK_CIRCLE if ok else ICONS.ERROR, color=COLORS.GREEN if ok else COLORS.RED),
                        title=ft.Text(title, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        subtitle=ft.Text(" · ".join(sub_parts), max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        tooltip=h.get("url") or title,
                    )
                )
            self.page.update()
        except Exception:
            logger.debug("queue refresh failed", exc_info=True)

    # ------------------------------------------------------- subscriptions
    def _build_subscriptions_view(self) -> ft.Column:
        self.sub_url_field = ft.TextField(label="頻道 URL", hint_text="https://www.youtube.com/@channel", expand=True)
        self.sub_name_field = ft.TextField(label="名稱 (可選)", width=200)
        self.subs_list = ft.ListView(expand=True, spacing=2)
        self.subs_status = ft.Text("")
        self.new_videos_list = ft.ListView(height=160, spacing=2)
        return ft.Column([
            ft.Text("頻道訂閱", size=18, weight=ft.FontWeight.BOLD),
            ft.Row([
                self.sub_url_field,
                self.sub_name_field,
                ELEVATED_BUTTON("訂閱", icon=ICONS.ADD, on_click=self._on_sub_add),
            ], wrap=True),
            ft.Row([
                ELEVATED_BUTTON("檢查新影片", icon=ICONS.REFRESH, on_click=self._on_check_subs),
                self.subs_status,
            ]),
            self.subs_list,
            ft.Divider(),
            ft.Text("新影片", weight=ft.FontWeight.BOLD),
            self.new_videos_list,
        ], scroll=ft.ScrollMode.AUTO, expand=True)

    def _refresh_subscriptions(self):
        self.subs_list.controls.clear()
        for sub in self.subscriptions.list_all():
            url = sub["url"]
            self.subs_list.controls.append(
                ft.ListTile(
                    title=ft.Text(sub.get("name") or url),
                    subtitle=ft.Text(url),
                    trailing=ft.Row([
                        ft.Switch(
                            label="自動下載",
                            value=bool(sub.get("auto_download")),
                            on_change=lambda e, u=url: self._on_sub_auto(u, e.control.value),
                        ),
                        ft.IconButton(ICONS.DELETE, tooltip="取消訂閱", on_click=lambda e, u=url: self._on_sub_remove(u)),
                    ], tight=True),
                )
            )
        self.page.update()

    def _on_sub_add(self, e):
        url = (self.sub_url_field.value or "").strip()
        if not url:
            return
        added = self.subscriptions.add(url, (self.sub_name_field.value or "").strip())
        self.subs_status.value = "已訂閱" if added else "已經訂閱過"
        self.sub_url_field.value = ""
        self.sub_name_field.value = ""
        self._refresh_subscriptions()

    def _on_sub_remove(self, url: str):
        self.subscriptions.remove(url)
        self._refresh_subscriptions()

    def _on_sub_auto(self, url: str, enabled: bool):
        self.subscriptions.set_auto_download(url, bool(enabled))

    def _on_check_subs(self, e):
        self.subs_status.value = "檢查中..."
        self.page.update()

        def task():
            try:
                items = self.subscriptions.check_new_videos(self.downloader, self.notifier)
                self.new_videos_list.controls.clear()
                for it in items:
                    self.new_videos_list.controls.append(
                        ft.ListTile(
                            title=ft.Text(it.get("title", "")),
                            subtitle=ft.Text(it.get("channel", "")),
                            trailing=ft.IconButton(
                                ICONS.DOWNLOAD,
                                on_click=lambda e, u=it.get("url"): self._queue_from_sub(u),
                            ),
                        )
                    )
                self.subs_status.value = f"找到 {len(items)} 條新影片" if items else "沒有新影片（只檢查開啟「自動下載」的頻道）"
                if items:
                    self.notifier.notify("訂閱更新", f"{len(items)} 條新影片")
            except Exception as ex:
                self.subs_status.value = f"檢查失敗: {ex}"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _queue_from_sub(self, url: str):
        if url:
            self.queue.add(url)
            self.subs_status.value = f"已加入佇列: {url}"
            self._refresh_queue()

    # ------------------------------------------------------- settings
    def _build_settings_view(self) -> ft.Column:
        from ytvault.core.platform import CAPABILITIES
        s = self.settings
        self.set_path = ft.TextField(
            label="下載資料夾" + ("（手機固定用 App 資料夾）" if CAPABILITIES.is_mobile else ""),
            value=str(self.downloader.base_download_path),
            expand=True,
            read_only=CAPABILITIES.is_mobile,
            on_change=self._on_path_changed,
        )
        self.set_cookie = ft.TextField(label="Cookies 檔案路徑", value=s.cookiefile or "", expand=True)
        self.login_status = ft.Text("")
        cookie_row = [self.set_cookie]
        if CAPABILITIES.can_read_browser_cookies:
            cookie_row.append(ELEVATED_BUTTON("從瀏覽器讀取登入", on_click=self._on_import_browser_cookies))
        else:
            self.login_status.value = "手機讀唔到瀏覽器 cookie，請貼 cookie 檔路徑"
        tts_options = [ft.dropdown.Option("edge", "Edge-TTS")]
        if CAPABILITIES.can_run_local_models:
            tts_options.append(ft.dropdown.Option("qwen3", "Qwen3-TTS"))
        self.set_template = ft.TextField(label="輸出檔名模板", value=s.output_template, expand=True)
        self.set_sponsor = ft.TextField(label="SponsorBlock 移除", hint_text="例如 sponsor,intro,outro", value=s.sponsorblock)
        self.set_rate = ft.TextField(label="速度限制", hint_text="例如 2M", value=s.rate_limit, width=160)
        self.set_fragments = ft.TextField(label="同時片段數", value=str(s.concurrent_fragments), width=140)
        self.set_speed = ft.Dropdown(
            label="速度設定",
            options=[ft.dropdown.Option("fast", "快速"), ft.dropdown.Option("balanced", "平衡"), ft.dropdown.Option("safe", "安全")],
            value=s.speed_profile,
            width=160,
        )
        self.set_aria2c = ft.Switch(label="使用 aria2c", value=s.use_aria2c)
        self.set_playlist = ft.Switch(label="允許播放清單", value=s.allow_playlist)
        self.set_skip_dup = ft.Switch(label="跳過已下載", value=s.skip_duplicates)
        self.set_dark = ft.Switch(label="深色模式", value=s.dark_mode)
        self.set_quick = ft.Dropdown(
            label="預設格式",
            options=[ft.dropdown.Option(p.id, p.label) for p in PRESETS],
            value=s.quick_format if get_format(s.quick_format).id == s.quick_format else "best",
            width=220,
        )
        self.set_tts = ft.Dropdown(
            label="TTS 引擎",
            options=tts_options,
            value=s.tts_engine if any(o.key == s.tts_engine for o in tts_options) else "edge",
            width=200,
        )
        self.set_interests = ft.TextField(
            label="主頁興趣 / 主題（用逗號分隔）",
            hint_text="例如：廣東歌, Healthy diet, Python 教學",
            value=", ".join(getattr(s, "interests", []) or []),
            expand=True,
        )
        self.settings_status = ft.Text("")
        from ytvault.core.platform import CAPABILITIES
        cap_line = (
            f"平台: {CAPABILITIES.name}"
            f"  ·  ffmpeg: {'有' if CAPABILITIES.has_ffmpeg else '冇'}"
            f"  ·  瀏覽器登入: {'有' if CAPABILITIES.can_read_browser_cookies else '冇'}"
            f"  ·  本機模型: {'有' if CAPABILITIES.can_run_local_models else '冇'}"
        )
        return ft.Column([
            ft.Text("設定", size=18, weight=ft.FontWeight.BOLD),
            ft.Text(cap_line, size=12, color=COLORS.GREY),
            ft.Row([self.set_path]),
            ft.Row(cookie_row),
            self.login_status,
            ft.Row([self.set_template]),
            ft.Row([self.set_sponsor, self.set_rate, self.set_fragments], wrap=True),
            ft.Row([self.set_speed, self.set_quick, self.set_tts], wrap=True),
            ft.Row([self.set_aria2c, self.set_playlist, self.set_skip_dup, self.set_dark], wrap=True),
            ft.Row([self.set_interests]),
            ft.Row([ELEVATED_BUTTON("儲存設定", icon=ICONS.SAVE if hasattr(ICONS, "SAVE") else None, on_click=self._on_save_settings), self.settings_status]),
        ], scroll=ft.ScrollMode.AUTO, expand=True)


    def _on_import_browser_cookies(self, e):
        """Read Bilibili/YouTube login from the browser the user is already signed in to."""
        self.login_status.value = "讀取中..."
        self.login_status.color = None
        self.page.update()

        def work():
            out = Path.home() / ".ytvault" / "browser_cookies.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            last = None
            for browser in ("chrome", "edge", "firefox"):
                try:
                    from yt_dlp import YoutubeDL
                    with YoutubeDL({
                        "quiet": True,
                        "no_warnings": True,
                        "skip_download": True,
                        "cookiesfrombrowser": (browser,),
                        "cookiefile": str(out),
                    }) as ydl:
                        ydl.extract_info("https://www.bilibili.com/", download=False)
                    if out.exists() and out.stat().st_size > 50:
                        self.set_cookie.value = str(out)
                        self.settings.cookiefile = str(out)
                        self.config.user_settings = self.settings
                        self.config.save()
                        self.downloader.cookiefile = out
                        self.login_status.value = f"已從 {browser} 讀取登入"
                        self.login_status.color = "green"
                        self.page.update()
                        return
                except Exception as ex:
                    last = ex
                    continue
            self.login_status.value = f"讀取失敗：請先在 Chrome 或 Edge 登入 Bilibili。{last or ''}"
            self.login_status.color = "red"
            self.page.update()

        threading.Thread(target=work, daemon=True).start()

    def _on_path_changed(self, e):
        """Auto-apply download path as the user types (debounced lightly by Flet)."""
        raw = (e.control.value or "").strip()
        if not raw:
            return
        new_base = Path(raw)
        try:
            new_base.mkdir(parents=True, exist_ok=True)
        except Exception:
            return
        self.settings.base_download_path = str(new_base)
        # Persist via Config (user_settings setter writes into config.data)
        self.config.user_settings = self.settings
        self.config.base_download_path = new_base
        self.config.save()
        self.downloader.base_download_path = new_base
        # Refresh library so it reflects the new root immediately
        self._rebuild_library_view()
        self.page.update()

    def _on_save_settings(self, e):
        s = self.settings
        s.base_download_path = (self.set_path.value or "").strip()
        s.cookiefile = (self.set_cookie.value or "").strip()
        s.output_template = (self.set_template.value or "").strip() or "%(title)s [%(id)s].%(ext)s"
        s.sponsorblock = (self.set_sponsor.value or "").strip()
        s.rate_limit = (self.set_rate.value or "").strip()
        try:
            s.concurrent_fragments = max(1, int(self.set_fragments.value or 8))
        except ValueError:
            s.concurrent_fragments = 8
        s.speed_profile = self.set_speed.value or "balanced"
        s.use_aria2c = bool(self.set_aria2c.value)
        s.allow_playlist = bool(self.set_playlist.value)
        s.skip_duplicates = bool(self.set_skip_dup.value)
        s.dark_mode = bool(self.set_dark.value)
        s.quick_format = self.set_quick.value or "best"
        s.tts_engine = self.set_tts.value or "edge"
        from ytvault.core.discover import parse_interests
        s.interests = parse_interests(self.set_interests.value or "")
        try:
            self.config.user_settings = s
            if s.base_download_path:
                new_base = Path(s.base_download_path)
                new_base.mkdir(parents=True, exist_ok=True)
                self.config.base_download_path = new_base
                # Apply immediately so library / downloads use the new folder without restart
                self.downloader.base_download_path = new_base
                self.library.base_path = new_base
                self.organizer.base_path = new_base
                self.organizer.categories_file = new_base / "categories.json"
                self.organizer.categories = self.organizer._load_categories()
            self.downloader.settings = s
            self.downloader.cookiefile = Path(s.cookiefile) if s.cookiefile else None
            self.playlist_switch.value = s.allow_playlist
            self.poster_browser.reload(force=True)
            self.quality_dropdown.value = s.quick_format
            self.page.theme_mode = ft.ThemeMode.DARK if s.dark_mode else ft.ThemeMode.LIGHT
            self._refresh_categories()
            self._refresh_library()
            self.settings_status.value = "已儲存（下載資料夾已即時生效）"
        except Exception as ex:
            self.settings_status.value = f"儲存失敗: {ex}"
        self.page.update()


def main(page: ft.Page):
    """Flet entry point."""
    # Suppress noisy unhandled task exceptions from flet-video pause timeouts.
    try:
        import asyncio
        loop = asyncio.get_event_loop()
        def _handler(loop, context):
            exc = context.get("exception")
            msg = str(exc or context.get("message", ""))
            if "pause" in msg.lower() or "TimeoutException" in msg:
                return
            loop.default_exception_handler(context)
        loop.set_exception_handler(_handler)
    except Exception:
        pass
    YTVaultApp(page)


if __name__ == "__main__":
    run = getattr(ft, "run", None) or getattr(ft, "app")
    run(main)
