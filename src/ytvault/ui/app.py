"""
Flet-based UI for YouTube Smart Viewer.
Cross-platform: Desktop (Windows/macOS/Linux) and Android.
"""

import flet as ft
from pathlib import Path
import logging
import threading
from typing import Optional

from ytvault.config import Config
from ytvault.core import YTDownloader, YTStreamer, Organizer, VideoInfo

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

        self.page.title = "YouTube Smart Viewer"
        self.page.theme_mode = ft.ThemeMode.SYSTEM
        self.page.padding = 20
        self.page.window.width = 900
        self.page.window.height = 700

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

        self._build_ui()
        self._refresh_categories()

    def _build_ui(self):
        self.page.add(
            ft.Text("YouTube Smart Viewer", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("下載 + 即時串流 YouTube 影片，分類儲存到指定資料夾", size=14, color=ft.colors.GREY),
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
            ft.Text("已儲存的影片", size=18, weight=ft.FontWeight.BOLD),
            self._build_library_view(),
        )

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
        for path in self.organizer.list_videos_in_category(cat)[:20]:  # limit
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
                # Suggest category by channel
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
                # Open a dialog or new view with video player
                self._show_player(stream_url, self.current_info.title if self.current_info else "Streaming")
                self.status_text.value = "串流已開始"
            except Exception as ex:
                self.status_text.value = f"串流失敗: {ex}"
            self.page.update()

        threading.Thread(target=task, daemon=True).start()

    def _show_player(self, stream_url: str, title: str):
        # Use flet-video if available; fallback message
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
            # Fallback: show the URL
            self.page.snack_bar = ft.SnackBar(ft.Text(f"串流 URL: {stream_url[:80]}..."))
            self.page.snack_bar.open = True
        self.page.update()

    def _play_local(self, path: Path):
        # For local files, can use file:// or system player; simple open for now
        self.status_text.value = f"本地檔案: {path}"
        # On desktop, could use webbrowser or subprocess to open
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
    logging.basicConfig(level=logging.INFO)
    app = YTVaultApp(page)


if __name__ == "__main__":
    ft.app(target=main)
