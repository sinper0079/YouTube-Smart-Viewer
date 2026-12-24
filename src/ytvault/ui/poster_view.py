"""
Netflix-style poster browser for the YTVault home page.

Shows a source picker (For You / YouTube / Bilibili / category folders /
subscribed channels), an interests editor, a featured hero item and
horizontally scrolling rows of thumbnail cards. All network work runs in
background threads; the UI shows loading placeholders meanwhile.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable, List, Optional

import flet as ft

from ytvault.core import discover as dc

logger = logging.getLogger(__name__)

ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

BG = "#141414"
CARD_BG = "#1f1f1f"
CARD_HOVER = "#2a2a2a"
ACCENT = "#E50914"
MUTED = "#b3b3b3"
POSTER_SIZES = {
    "small": (160, 90),
    "medium": (220, 124),
    "large": (320, 180),
}


def _image(src: str, width: int, height: int) -> ft.Control:
    fallback = ft.Container(
        width=width,
        height=height,
        bgcolor="#333333",
        alignment=ft.Alignment.CENTER,
        content=ft.Icon(ICONS.MOVIE, color="#777777", size=36),
    )
    if not src:
        return fallback
    return ft.Image(
        src=src,
        width=width,
        height=height,
        fit=ft.BoxFit.COVER,
        error_content=fallback,
        gapless_playback=True,
    )


class PosterBrowser:
    """Controller + controls for the poster home section."""

    def __init__(
        self,
        page: ft.Page,
        get_interests: Callable[[], List[str]],
        save_interests: Callable[[List[str]], None],
        get_subscriptions: Callable[[], list],
        get_recent: Callable[[], list],
        get_categories: Callable[[], list],
        on_open: Callable[[dc.PosterItem], None],
        on_download: Callable[[dc.PosterItem], None],
        on_queue: Callable[[dc.PosterItem], None],
        on_stream: Callable[[dc.PosterItem], None],
        discoverer: Optional[dc.Discoverer] = None,
        header_actions: Optional[list] = None,
    ):
        self.page = page
        self.get_interests = get_interests
        self.save_interests = save_interests
        self.get_subscriptions = get_subscriptions
        self.get_recent = get_recent
        self.get_categories = get_categories
        self.on_open = on_open
        self.on_download = on_download
        self.on_queue = on_queue
        self.on_stream = on_stream
        self.discoverer = discoverer or dc.Discoverer()
        self.header_actions = list(header_actions or [])

        self.poster_size = "medium"
        self.sources: List[dc.Source] = []
        self.current_key = "foryou"
        self._generation = 0
        self._lock = threading.Lock()

        self.source_row = ft.Row([], scroll=ft.ScrollMode.AUTO, spacing=8)
        self.interest_text = ft.Text("", size=12, color=MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.status_text = ft.Text("", size=12, color=MUTED)
        self.loading_ring = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
        self.hero = ft.Container(visible=False)
        self.rows_column = ft.Column([], spacing=18)
        self.fallback = ft.Container(visible=False)
        self.search_results_holder = ft.Container(visible=False)

        self.root = ft.Container(
            bgcolor=BG,
            border_radius=10,
            padding=ft.Padding.symmetric(horizontal=16, vertical=12) if hasattr(ft, "Padding") else 12,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("探索", size=22, weight=ft.FontWeight.BOLD, color="white"),
                            ft.Container(expand=True),
                            self.loading_ring,
                            self.status_text,
                            *self.header_actions,
                            ft.TextButton("中", tooltip="切換大 / 中 / 細", on_click=self._cycle_size),
                            ft.IconButton(ICONS.REFRESH, tooltip="重新載入", icon_color="white",
                                          on_click=lambda e: self.reload(force=True)),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.source_row,
                    ft.Row(
                        [
                            ft.Icon(ICONS.FAVORITE if hasattr(ICONS, "FAVORITE") else None, size=16, color=ACCENT),
                            self.interest_text,
                            ft.TextButton("編輯興趣", icon=ICONS.EDIT, on_click=self._edit_interests),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.hero,
                    self.search_results_holder,
                    self.fallback,
                    self.rows_column,
                ],
                spacing=10,
            ),
        )

    # ------------------------------------------------------------ helpers
    def _safe_update(self) -> None:
        try:
            self.page.update()
        except Exception:
            logger.debug("poster update failed", exc_info=True)

    def _interests(self) -> List[tuple]:
        try:
            stated = list(self.get_interests() or [])
        except Exception:
            stated = []
        try:
            subs = list(self.get_subscriptions() or [])
        except Exception:
            subs = []
        try:
            recent = list(self.get_recent() or [])
        except Exception:
            recent = []
        try:
            cats = list(self.get_categories() or [])
        except Exception:
            cats = []
        return dc.derive_interests(stated, subs, recent, cats), stated

    def refresh_sources(self) -> None:
        try:
            cats = list(self.get_categories() or [])
        except Exception:
            cats = []
        try:
            subs = list(self.get_subscriptions() or [])
        except Exception:
            subs = []
        self.sources = dc.list_sources(cats, subs)
        if self.current_key not in [s.key for s in self.sources]:
            self.current_key = "foryou"
        chips = []
        for s in self.sources:
            selected = s.key == self.current_key
            chips.append(
                ft.Container(
                    content=ft.Text(s.label, color="white" if selected else "#dddddd",
                                    weight=ft.FontWeight.BOLD if selected else None, size=13),
                    bgcolor=ACCENT if selected else "#2b2b2b",
                    border_radius=16,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=6) if hasattr(ft, "Padding") else 8,
                    on_click=lambda e, key=s.key: self.select_source(key),
                    ink=True,
                )
            )
        self.source_row.controls = chips

    def _current_source(self) -> dc.Source:
        for s in self.sources:
            if s.key == self.current_key:
                return s
        return dc.Source("foryou", "為你推薦", "foryou", "all")

    # ------------------------------------------------------------ loading
    def select_source(self, key: str) -> None:
        self.current_key = key
        self.reload()

    def select_category(self, category: str) -> None:
        """Called when the download category dropdown changes."""
        key = f"cat:{category}"
        self.refresh_sources()
        if key in [s.key for s in self.sources]:
            self.select_source(key)

    def reload(self, force: bool = False) -> None:
        if force:
            with self.discoverer._lock:
                self.discoverer._cache.clear()
        self.refresh_sources()
        source = self._current_source()
        interests, stated = self._interests()
        try:
            recent = list(self.get_recent() or [])
        except Exception:
            recent = []

        if stated:
            self.interest_text.value = "你的興趣: " + "、".join(stated)
        elif interests:
            self.interest_text.value = "自動推斷興趣: " + "、".join(l for l, _ in interests[:5]) + "（可按「編輯興趣」自訂）"
        else:
            self.interest_text.value = "未有興趣資料，先顯示熱門主題（可按「編輯興趣」自訂）"

        rows = dc.build_rows(source, interests, recent)
        with self._lock:
            self._generation += 1
            gen = self._generation

        # Loading state: hero + row placeholders.
        self.hero.visible = False
        self.fallback.visible = False
        self.loading_ring.visible = True
        self.status_text.value = f"載入 {source.label} ..."
        placeholders = []
        for row in rows:
            if row.kind == "recent" and row.items:
                placeholders.append(self._row_control(row))
            else:
                placeholders.append(self._placeholder_row(row.title))
        self.rows_column.controls = placeholders
        self._safe_update()

        threading.Thread(target=self._load, args=(gen, source, rows), daemon=True).start()

    def _load(self, gen: int, source: dc.Source, rows: List[dc.PosterRow]) -> None:
        pending = [r for r in rows if r.kind != "recent"]
        done = 0
        lock = threading.Lock()

        def work(row: dc.PosterRow):
            nonlocal done
            self.discoverer.fill_row(row)
            with lock:
                done += 1
            if gen != self._generation:
                return
            self._render(gen, source, rows, finished=False)

        threads = [threading.Thread(target=work, args=(r,), daemon=True) for r in pending]
        # Two at a time. Six simultaneous yt-dlp searches is slower, not faster.
        running = []
        for t in threads:
            t.start()
            running.append(t)
            if len(running) >= 2:
                running[0].join()
                running.pop(0)
        for t in running:
            t.join()
        if gen != self._generation:
            return
        self._render(gen, source, rows, finished=True)

    def _render(self, gen: int, source: dc.Source, rows: List[dc.PosterRow], finished: bool) -> None:
        if gen != self._generation:
            return
        controls = []
        loaded_items: List[dc.PosterItem] = []
        errors = []
        for row in rows:
            if row.items:
                controls.append(self._row_control(row))
                if row.kind != "recent":
                    loaded_items.extend(row.items)
            elif row.error:
                errors.append(row.error)
                controls.append(self._message_row(row.title, f"載入失敗: {row.error}"))
            elif not finished:
                controls.append(self._placeholder_row(row.title))
        self.rows_column.controls = controls

        hero_item = next((i for i in loaded_items if i.thumbnail), loaded_items[0] if loaded_items else None)
        if hero_item:
            self.hero.content = self._hero_control(hero_item, source)
            self.hero.visible = True

        any_items = any(r.items for r in rows)
        if finished:
            self.loading_ring.visible = False
            if not any_items:
                self.status_text.value = "未能載入"
                self._show_fallback(source, errors)
            else:
                self.status_text.value = f"{source.label} · {sum(len(r.items) for r in rows)} 條"
                self.fallback.visible = False
        self._safe_update()

    def _show_fallback(self, source: dc.Source, errors: List[str]) -> None:
        reason = errors[0] if errors else "冇結果"
        recent_items = dc.recent_to_items(self.get_recent() or [])
        children: List[ft.Control] = [
            ft.Text(f"未能從網上載入「{source.label}」的海報", color="white", weight=ft.FontWeight.BOLD),
            ft.Text(f"原因: {reason}", color=MUTED, size=12),
            ft.Text("可以檢查網絡後按右上角重新載入，或者直接貼上連結下載。", color=MUTED, size=12),
        ]
        if recent_items:
            children.append(self._row_control(dc.PosterRow("recent", "最近連結", kind="recent", items=recent_items)))
        self.fallback.content = ft.Column(children, spacing=6)
        self.fallback.visible = True
        self.fallback.bgcolor = CARD_BG
        self.fallback.padding = 12
        self.fallback.border_radius = 8

    def _dims(self):
        return POSTER_SIZES.get(self.poster_size, POSTER_SIZES["medium"])

    def _cycle_size(self, _e=None):
        order = ["small", "medium", "large"]
        labels = {"small": "細", "medium": "中", "large": "大"}
        nxt = order[(order.index(self.poster_size) + 1) % 3] if self.poster_size in order else "medium"
        self.poster_size = nxt
        # Update the button label
        for c in self.root.content.controls[0].controls:
            if isinstance(c, ft.TextButton) and c.tooltip and "大" in (c.tooltip or ""):
                c.text = labels[nxt]
                break
        self.reload()
    def _placeholder_row(self, title: str) -> ft.Control:
        w, h = self._dims()
        cards = [
            ft.Container(width=w, height=h, bgcolor="#262626", border_radius=6)
            for _ in range(5)
        ]
        return ft.Column(
            [
                ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color="white"),
                ft.Row(cards, spacing=8),
                ft.Text("載入中...", size=11, color=MUTED),
            ],
            spacing=6,
        )

    def _message_row(self, title: str, message: str) -> ft.Control:
        return ft.Column(
            [
                ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color="white"),
                ft.Container(
                    content=ft.Text(message, color=MUTED, size=12),
                    bgcolor=CARD_BG, padding=10, border_radius=6,
                ),
            ],
            spacing=6,
        )

    def _row_control(self, row: dc.PosterRow) -> ft.Control:
        return ft.Column(
            [
                ft.Text(row.title, size=16, weight=ft.FontWeight.BOLD, color="white"),
                ft.Row([self._card(i) for i in row.items], spacing=8, scroll=ft.ScrollMode.AUTO),
            ],
            spacing=6,
        )

    def _card(self, item: dc.PosterItem) -> ft.Control:
        meta = " · ".join(x for x in (item.channel, item.duration_text) if x)
        badge = ft.Container(
            content=ft.Text("B站" if item.site == "bilibili" else "YT", size=9, color="white"),
            bgcolor="#00A1D6" if item.site == "bilibili" else ACCENT,
            padding=ft.Padding.symmetric(horizontal=5, vertical=1) if hasattr(ft, "Padding") else 2,
            border_radius=3,
            right=4,
            top=4,
        )
        w, h = self._dims()
        thumb_img = _image(item.thumbnail, w, h)
        # Higher-res variant for hover preview (same size, different frame)
        hover_src = None
        if item.thumbnail and "i.ytimg.com" in (item.thumbnail or ""):
            # Prefer maxres / sd which often show a different moment
            vid = None
            for part in item.thumbnail.split("/"):
                if len(part) == 11 and part.isalnum():
                    vid = part
                    break
            if vid:
                hover_src = f"https://i.ytimg.com/vi/{vid}/sddefault.jpg"

        def on_hover(e):
            if not hover_src:
                return
            if e.data == "true":
                thumb_img.src = hover_src
            else:
                thumb_img.src = item.thumbnail
            try:
                thumb_img.update()
            except Exception:
                pass

        thumb = ft.Stack(
            [
                ft.Container(content=thumb_img, border_radius=6,
                             clip_behavior=ft.ClipBehavior.ANTI_ALIAS),
                badge,
            ],
            width=w,
            height=h,
        )
        return ft.Container(
            width=w,
            bgcolor=CARD_BG,
            border_radius=6,
            padding=0,
            tooltip=f"{item.title}\n{item.url}\n撳一下：播放 · 滑鼠移上：預覽",
            on_click=lambda e, it=item: self.on_stream(it),
            on_hover=on_hover,
            ink=True,
            content=ft.Column(
                [
                    thumb,
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=8, vertical=6) if hasattr(ft, "Padding") else 6,
                        content=ft.Column(
                            [
                                ft.Text(item.title, size=12, color="white", max_lines=2,
                                        overflow=ft.TextOverflow.ELLIPSIS, weight=ft.FontWeight.W_500),
                                ft.Row(
                                    [
                                        ft.Text(meta, size=10, color=MUTED, max_lines=1,
                                                overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                                        ft.IconButton(ICONS.DOWNLOAD, icon_size=16, tooltip="下載",
                                                      on_click=lambda e, it=item: self.on_download(it)),
                                        ft.IconButton(ICONS.QUEUE if hasattr(ICONS, "QUEUE") else ICONS.ADD, icon_size=16,
                                                      tooltip="加入佇列",
                                                      on_click=lambda e, it=item: self.on_queue(it)),
                                        ft.IconButton(ICONS.PLAY_CIRCLE, icon_size=16, tooltip="播放",
                                                      on_click=lambda e, it=item: self.on_stream(it)),
                                    ],
                                    spacing=0,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            spacing=2,
                        ),
                    ),
                ],
                spacing=0,
            ),
        )

    def _hero_control(self, item: dc.PosterItem, source: dc.Source) -> ft.Control:
        meta = " · ".join(x for x in (item.channel, item.duration_text,
                                      f"{item.view_count:,} 次觀看" if item.view_count else "") if x)
        button = getattr(ft, "ElevatedButton", None) or ft.Button
        return ft.Container(
            height=230,
            border_radius=8,
            on_click=lambda e, it=item: self.on_stream(it),
            tooltip="撳一下：播放",
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            content=ft.Stack(
                [
                    ft.Container(left=0, right=0, top=0, bottom=0,
                                 content=ft.Image(src=item.thumbnail, fit=ft.BoxFit.COVER) if item.thumbnail else None,
                                 clip_behavior=ft.ClipBehavior.HARD_EDGE),
                    ft.Container(
                        gradient=ft.LinearGradient(
                            begin=ft.Alignment.CENTER_LEFT,
                            end=ft.Alignment.CENTER_RIGHT,
                            colors=["#F0141414", "#B0141414", "#20141414"],
                        ),
                    ),
                    ft.Container(
                        left=20, top=20, right=20, bottom=16,
                        content=ft.Column(
                            [
                                ft.Text(f"{source.label} · 精選", size=12, color=ACCENT, weight=ft.FontWeight.BOLD),
                                ft.Text(item.title, size=24, weight=ft.FontWeight.BOLD, color="white",
                                        max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text(meta, size=12, color="#dddddd"),
                                ft.Row(
                                    [
                                        button("播放", icon=ICONS.PLAY_ARROW, on_click=lambda e, it=item: self.on_stream(it)),
                                        button("下載", icon=ICONS.DOWNLOAD, on_click=lambda e, it=item: self.on_download(it)),
                                        ft.TextButton("加入佇列", icon=ICONS.QUEUE if hasattr(ICONS, "QUEUE") else ICONS.ADD, on_click=lambda e, it=item: self.on_queue(it)),
                                        ft.TextButton("詳細資訊", icon=ICONS.INFO, on_click=lambda e, it=item: self.on_open(it)),
                                    ],
                                    spacing=8,
                                ),
                            ],
                            spacing=6,
                        ),
                    ),
                ],
            ),
        )

    def show_search_results(self, query: str, items: list, error: str = "") -> None:
        """Put search results in a row above the other rows."""
        self.search_row_result = dc.PosterRow(f"search:{query}", f"搜尋結果：{query}", kind="recent", items=list(items), error=error)
        self._render_search_row()

    def _render_search_row(self) -> None:
        row = getattr(self, "search_row_result", None)
        if row is None:
            self.search_results_holder.visible = False
            return
        if row.items:
            self.search_results_holder.content = self._row_control(row)
        else:
            self.search_results_holder.content = self._message_row(row.title, row.error or "冇搵到結果")
        self.search_results_holder.visible = True
        self._safe_update()

    def clear_search_results(self) -> None:
        self.search_row_result = None
        self.search_results_holder.visible = False
        self.search_results_holder.content = None
        self._safe_update()

    # ------------------------------------------------------------ interests
    def _edit_interests(self, e=None) -> None:
        try:
            current = list(self.get_interests() or [])
        except Exception:
            current = []
        field = ft.TextField(
            label="興趣 / 主題（用逗號分隔）",
            hint_text="例如：廣東歌, Python 教學, Minecraft, 科技評測",
            value=", ".join(current),
            autofocus=True,
            width=420,
        )

        def close():
            if hasattr(self.page, "pop_dialog"):
                try:
                    self.page.pop_dialog()
                    return
                except Exception:
                    pass
            dlg.open = False
            self._safe_update()

        def save(_e):
            # Merge: always keep previously saved interests, then append any new ones.
            # Prevents the common case where the field starts empty and a save wipes everything.
            try:
                existing = list(self.get_interests() or [])
            except Exception:
                existing = []
            typed = dc.parse_interests(field.value or "")
            merged = list(existing)
            seen = {x.lower() for x in merged}
            for item in typed:
                if item.lower() not in seen:
                    merged.append(item)
                    seen.add(item.lower())
            try:
                self.save_interests(merged)
            except Exception:
                logger.exception("saving interests failed")
            close()
            self.reload(force=True)

        dlg = ft.AlertDialog(
            title=ft.Text("我的興趣"),
            content=ft.Column(
                [
                    ft.Text("主頁會根據這些興趣自動鋪出海報。新加的興趣會追加到現有列表，不會清除舊的。", size=12),
                    field,
                ],
                tight=True,
                spacing=8,
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: close()),
                ft.TextButton("儲存", on_click=save),
            ],
        )
        if hasattr(self.page, "show_dialog"):
            self.page.show_dialog(dlg)
        else:
            self.page.open(dlg)
