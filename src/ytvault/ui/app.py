"""
Flet-based UI for YTVault.
Cross-platform: Desktop (Windows/macOS/Linux) and Android.
"""

import flet as ft
from pathlib import Path
import logging
import threading
from typing import Optional

from ytvault.config import Config
from ytvault.core import YTDownloader, YTStreamer, Organizer, VideoInfo, Dubber, DubbingConfig

logger = logging.getLogger(__name__)


class YTVaultApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.config = Config()
        self.downloader = YTDownloader(
            self.config.base_download_path,
            progress_callback=self._on_progress,
        )
        self.streamer = YTStreamer()
        self.organizer = Organizer(self.config.base_download_path)
        self.dubber = Dubber(self.downloader, progress_callback=self._on_dub_progress)

        self.page.title = "YTVault - YouTube Downloader & Streamer"
        self.page.theme_mode = ft.ThemeMode.SYSTEM
        self.page.padding = 20
        self.page.window.width = 960
        self.page.window.height = 800

        self.url_field = ft.TextField(
            label="YouTube URL",
            hint_text="貼上 YouTube 連結...",
            expand=True,
            on_submit=self._on_fetch_info,
        )
        self.info_text = ft.Text("請輸入連結後按「取得資訊」", selectable=True)
        self.category_dropdown = ft.Dropdown(
            label="分類 / 資料夾",
            options=[],
            expand=True,
        )
        self.quality_dropdown = ft.Dropdown(
            label="畫質",
            options=[
                ft.dropdown.Option("best", "最佳 (自動合併)"),
                ft.dropdown.Option("bestvideo+bestaudio/best", "最佳影片+音頻"),
                ft.dropdown.Option("bestaudio/best", "僅音頻 (最高)"),
            ],
            value="best",
            expand=True,
        )
        self.audio_only_switch = ft.Switch(label="僅下載音頻 (MP3)", value=False)
        self.progress_bar = ft.ProgressBar(value=0, visible=False)
        self.status_text = ft.Text("")
        self.video_player: Optional[ft.Video] = None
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
            value="en-US-AriaNeural",
            width=200,
        )
        self.llm_url_field = ft.TextField(
            label="LLM Base URL",
            value="http://localhost:1234/v1",
            expand=True,
        )
        self.llm_model_field = ft.TextField(
            label="LLM Model",
            value="qwen2.5-7b-instruct",
            width=220,
        )
        self.dub_progress_bar = ft.ProgressBar(value=0, visible=False)
        self.dub_status_text = ft.Text("")

        self._build_ui()
        self._refresh_categories()

    def _build_ui(self):
        self.page.add(
            ft.Text("YTVault", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("下載 + 即時串流 + 配音 YouTube 影片", size=14, color=ft.colors.GREY),
            ft.Divider(),
            ft.Row([self.url_field, ft.ElevatedButton("取得資訊", on_click=self._on_fetch_info)]),
            self.info_text,
            ft.Row([
                self.category_dropdown,
                ft.IconButton(ft.icons.ADD, tooltip="新增分類", on_click=self._add_category_dialog),
            ]),
            ft.Row([self.quality_dropdown, self.audio_only_switch]),
            ft.Row([
                ft.ElevatedButton("下載", icon=ft.icons.DOWNLOAD, on_click=self._on_download),
                ft.ElevatedButton("即時串流", icon=ft.icons.PLAY_CIRCLE, on_click=self._on_stream),
            ]),
            self.progress_bar,
            self.status_text,
            ft.Divider(),
            ft.Text("配音 (Dubbing)", size=18, weight=ft.FontWeight.BOLD),
            ft.Row([
                self.target_lang_dropdown,
                self.tts_voice_field,
            ]),
            ft.Row([
                self.llm_url_field,
                self.llm_model_field,
            ]),
            ft.ElevatedButton("開始配音", icon=ft.icons.RECORD_VOICE_OVER, on_click=self._on_dub),
            self.dub_progress_bar,
            self.dub_status_text,
            ft.Divider(),
            ft.Text("已儲存的影片", size=18, weight=ft.FontWeight.BOLD),
            self._build_library_view(),
        )

    def _on_dub_progress(self, message: str, percent: float):
        self.dub_status_text.value = message
        self.dub_progress_bar.value = percent / 100.0
        self.page.update()

    def _on_dub(self, e):
        url = self.url_field.value.strip()
        if not url:
            self.dub_status_text.value = "請先輸入 URL"
            self.page.update()
            return

        config = DubbingConfig(
            source_language="auto",
            target_language=self.target_lang_dropdown.value or "en",
            llm_base_url=self.llm_url_field.value.strip() or "http://localhost:1234/v1",
            llm_model=self.llm_model_field.value.strip() or "qwen2.5-7b-instruct",
            tts_voice=self.tts_voice_field.value.strip() or "en-US-AriaNeural",
            whisper_model="base",
            output_dir=self.config.base_download_path / "Dubbing",
        )

        self.dub_progress_bar.visible = True
        self.dub_progress_bar.value = 0
        self.dub_status_text.value = "開始配音流程..."
        self.page.update()

        def task():
            try:
                result = self.dubber.run_full_dub(url, config)
                if result.status == "audio_ready":
                    self.dub_status_text.value = f"配音完成！音軌同 SRT 已儲存到: {config.output_dir}"
                else:
                    self.dub_status_text.value = f"配音失敗: {result.error or result.status}"
            except Exception as ex:
                self.dub_status_text.value = f"配音錯誤: {ex}"
            finally:
                self.dub_progress_bar.visible = False
                self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _build_library_view(self) -> ft.Column:
        self.library_list = ft.ListView(expand=True, spacing=5)
        return ft.Column([self.library_list], expand=True)

    def _refresh_categories(self):
        cats = self.organizer.list_categories()
        self.category_dropdown.options = [ft.dropdown.Option(c) for c in cats] or [ft.dropdown.Option("Uncategorized")]
        if cats:
            self.category_dropdown.value = cats[0]
        self.page.update()
        self._refresh_library()

    def _refresh_library(self):
        self.library_list.controls.clear()
        cat = self.category_dropdown.value or "Uncategorized"
        for path in self.organizer.list_videos_in_category(cat)[:20]:
            self.library_list.controls.append(
                ft.ListTile(
                    title=ft.Text(path.name, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ft.Text(str(path.parent.name)),
                    trailing=ft.IconButton(ft.icons.PLAY_ARROW, on_click=lambda e, p=path: self._play_local(p)),
                )
            )
        self.page.update()

    def _on_fetch_info(self, e=None):
        url = self.url_field.value.strip()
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
                if suggested not in [o.key for o in self.category_dropdown.options]:
                    self.organizer.add_category(suggested)
                    self._refresh_categories()
                self.category_dropdown.value = suggested
                self.status_text.value = "資訊已載入"
            except Exception as ex:
                self.info_text.value = f"錯誤: {ex}"
                self.status_text.value = "取得資訊失敗"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _on_download(self, e):
        url = self.url_field.value.strip()
        if not url:
            return
        category = self.category_dropdown.value
        quality = self.quality_dropdown.value or "best"
        audio_only = self.audio_only_switch.value
        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.status_text.value = "開始下載..."
        self.page.update()

        def task():
            try:
                result_path = self.downloader.download(url, category=category, quality=quality, audio_only=audio_only)
                self.status_text.value = f"下載完成: {result_path.name}"
                self._refresh_library()
            except Exception as ex:
                self.status_text.value = f"下載失敗: {ex}"
            finally:
                self.progress_bar.visible = False
                self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _on_stream(self, e):
        url = self.url_field.value.strip()
        if not url:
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
            dlg = ft.AlertDialog(
                title=ft.Text(title),
                content=ft.Container(video, width=640, height=360),
                actions=[ft.TextButton("關閉", on_click=lambda e: self.page.close(dlg))],
            )
            self.page.open(dlg)
        except ImportError:
            self.status_text.value = "請安裝 flet-video 以支援串流播放: pip install flet-video"
            self.page.snack_bar = ft.SnackBar(ft.Text(f"串流 URL: {stream_url[:80]}..."))
            self.page.snack_bar.open = True
        self.page.update()

    def _play_local(self, path: Path):
        self.status_text.value = f"本地檔案: {path}"
        import webbrowser
        try:
            webbrowser.open(path.as_uri())
        except Exception:
            pass
        self.page.update()

    def _on_progress(self, progress):
        if progress.percent:
            self.progress_bar.value = progress.percent / 100
        if progress.status == "downloading":
            speed = f"{progress.speed/1024/1024:.1f} MB/s" if progress.speed else ""
            self.status_text.value = f"下載中 {progress.percent:.1f}% {speed}"
        elif progress.status == "finished":
            self.status_text.value = "完成"
        self.page.update()

    def _add_category_dialog(self, e):
        name_field = ft.TextField(label="分類名稱")
        def save(e):
            name = name_field.value.strip()
            if name:
                self.organizer.add_category(name)
                self._refresh_categories()
            self.page.close(dlg)

        dlg = ft.AlertDialog(
            title=ft.Text("新增分類"),
            content=name_field,
            actions=[
                ft.TextButton("取消", on_click=lambda e: self.page.close(dlg)),
                ft.TextButton("儲存", on_click=save),
            ],
        )
        self.page.open(dlg)


def main(page: ft.Page):
    """Flet entry point."""
    YTVaultApp(page)


if __name__ == "__main__":
    ft.app(target=main)
