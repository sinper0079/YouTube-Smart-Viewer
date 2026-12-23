# YTVault - YouTube Downloader & Streamer

Cross-platform application (PC + Android) to download YouTube videos, stream them in real-time, and organize into categorized folders.

Built with **Python + Flet** (one codebase for Windows/macOS/Linux/Android) and **yt-dlp**.

## Features

- 下載 YouTube 影片 / 音頻（使用 yt-dlp）
- 即時串流播放（取得直接 stream URL，用 flet-video 播放）
- 分門別類儲存到指定資料夾（預設按頻道，或自訂分類）
- 跨平台：同一套 code 可跑 Desktop 同 Android
- 進度顯示、基本 library 瀏覽

## Architecture

```
ytvault/
├── main.py                 # Entry point
├── src/ytvault/
│   ├── config.py           # Settings (base path, etc.)
│   ├── core/
│   │   ├── models.py       # VideoInfo, DownloadProgress
│   │   ├── downloader.py   # YTDownloader (yt-dlp wrapper)
│   │   ├── streamer.py     # Get stream URLs
│   │   └── organizer.py    # Folder & category management
│   └── ui/
│       └── app.py          # Flet UI
├── tests/
├── docs/
└── requirements.txt
```

**Design principles:**
- Core logic independent of UI (easy to swap UI or add CLI)
- Modular, type-hinted, logging
- Platform-agnostic download/stream logic
- Categories persist via JSON + filesystem folders

## Setup

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install
pip install -r requirements.txt

# Optional for better video playback
pip install flet-video
```

## Run

```bash
# Desktop
python main.py
# or
flet run main.py

# For web preview
flet run --web main.py
```

## Build for Android

1. Install Flet CLI fully: `pip install 'flet[all]'`
2. Ensure Android SDK/NDK or use Flet's build tools
3. Run:
   ```bash
   flet build apk
   ```
4. APK will be in `build/apk/`

**Notes for Android:**
- yt-dlp works (pure Python)
- For full video+audio merge, ffmpeg is recommended (Flet/media_kit handles some playback)
- Private/age-restricted videos may need cookies (extend with `--cookies-from-browser` logic)
- Storage permissions handled by Flet packaging

## Dependencies

- flet >= 0.25
- yt-dlp
- flet-video (recommended for in-app player)

## Extending

- Add playlist support in `downloader.py`
- Implement cookies / login for restricted content
- Add search or subscription features
- Integrate Whisper for auto-transcripts (from previous discussion)
- Custom quality selector based on available formats

## License

MIT (you can change)

---

**免責聲明**: 只下載你有權限的內容。尊重 YouTube 服務條款。

## MCP Server (for other LLMs)

Other LLMs such as nanobot can control downloads via the MCP server.

Install:
```
pip install mcp
```

Run:
```
python -m ytvault.mcp.server
```

Or set a default save path:
```
set YTVAULT_DOWNLOAD_PATH=E:\YT_Downloader
python -m ytvault.mcp.server
```

### Tools

| Tool | Description |
|------|-------------|
| `get_video_info` | Title, duration, uploader |
| `list_formats` | Available resolutions / codecs |
| `download_video` | Download with quality + save_path + category |
| `download_subtitles` | Subtitles only, language selectable |
| `set_default_save_path` | Change where files are saved |
| `list_downloaded` | List files in the download folder |

### Example nanobot / Claude Desktop config

```json
{
  "mcpServers": {
    "ytvault": {
      "command": "python",
      "args": ["-m", "ytvault.mcp.server"],
      "env": {
        "YTVAULT_DOWNLOAD_PATH": "E:\\YT_Downloader"
      }
    }
  }
}
```
