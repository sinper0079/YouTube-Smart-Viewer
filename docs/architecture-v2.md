# Architecture v2 — YouTube Smart Viewer + TubeMate Features

目標：合併 `smart-tubemate` 的進階下載功能與現有 AI 配音 pipeline，保持清潔、可測試、跨平台。

## 從 smart-tubemate 代碼總結

### SettingsStore.kt
- DataStore Preferences 持久化大量設定
- 關鍵：`speed_profile`、`sponsorBlockRemove`、`rateLimit`、`outputTemplate`、`extraArgs`、`quickFormatId`、`skipDuplicates`、`useAria2c`、`concurrentSlots`、`darkMode`、`customSites`
- 原子更新模式 `update(transform)`

### YtDlpEngine.kt
- 薄包裝：`probe()` → `ProbedMedia`（title, isPlaylist, formats, entries）
- `download()` 接受 `VideoFormatOption` + `UserSettings`
- 支援 cancel by processId、updateBinary()

### TubeMateViewModel.kt
- 分層：HomeUi / items / library / settings
- recentUrls、probe、quickDownload、retry、pause/resume
- Settings export/import（簡單 key=value）
- 低空間檢查、skip duplicates

## 建議目錄結構

```
src/ytvault/
├── config.py
├── core/
│   ├── models.py
│   ├── settings.py          # UserSettings（對應 smart-tubemate）
│   ├── format_catalog.py    # 4K / 1080 / MP3 / FLAC / Script
│   ├── downloader.py        # 強化 yt-dlp 選項
│   ├── queue_manager.py     # + history + stop + retry
│   ├── library.py           # 搜尋、大小、多選刪除
│   ├── dubber.py
│   ├── dub_models.py
│   ├── organizer.py
│   └── streamer.py
├── ui/
│   ├── app.py
│   ├── home_view.py
│   ├── queue_view.py
│   ├── library_view.py
│   ├── dubbing_view.py
│   └── settings_view.py
```

## 對應映射

| smart-tubemate | Python 實作 |
|----------------|-------------|
| `UserSettings` | `core/settings.py` |
| `FormatCatalog` | `core/format_catalog.py` |
| `YtDlpOptions` | `downloader.py` 的 `_build_ydl_opts()` |
| `SettingsStore` | 強化 `config.py` |
| `DownloadService` + Room | `queue_manager.py` + JSON history |
| Library | `core/library.py` |
| ViewModel 分層 | UI 拆成多個 views |

## 實作優先順序

### Phase 1 — 基礎強化
- [x] `settings.py` + `format_catalog.py`
- [x] `downloader.py` 支援 SponsorBlock / rate / template / aria2
- [ ] `queue_manager.py` 持久化 history
- [x] `config.py` 整合 UserSettings

### Phase 2 — UI 分離
- [x] `library.py` + `settings_view.py`
- [ ] 拆分 views（home / queue / library / settings / dubbing）
- [ ] Library 搜尋 + 多選刪除

### Phase 3 — 進階
- [ ] 下載歷史持久化
- [ ] Android 注意事項完善
- [ ] Voice Design 實際接入

## 設計原則
1. Core 無 UI 依賴
2. 可選功能背後開關
3. 設定單一來源
4. 現有 dubber.py 保持穩定，只透過 Config 接入

確認後可按 Phase 1 開始。
