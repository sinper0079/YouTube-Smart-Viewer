# YouTube Smart Viewer - Setup Guide

Cross-platform (PC + Android) YouTube downloader, streamer, and categorized folder manager.

Built with Python + Flet + yt-dlp.

## 前置要求

- Python 3.10 或以上
- pip
- (可選) ffmpeg（用於音頻轉換同影片合併）
- (Android build) Android SDK 或用 Flet 自動處理

## 安裝步驟

### 1. Clone 專案

```bash
git clone https://github.com/sinper0079/YouTube-Smart-Viewer.git
cd YouTube-Smart-Viewer
```

### 2. 建立虛擬環境

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### 3. 安裝依賴

```bash
pip install -r requirements.txt
pip install flet-video   # 推薦，用於內建播放器
```

### 4. 執行 (Desktop)

```bash
python main.py
# 或
flet run main.py
```

### 5. Build Android APK

```bash
pip install 'flet[all]'
flet build apk
```

APK 會喺 `build/apk/` 出嚛。

## 主要功能

- 貼 YouTube URL 取得資訊
- 下載影片 / 音頻到分類資料夾
- 即時串流播放
- 自訂分類 / 按頻道自動分類

## 注意

- 只下載你有權限嘅內容
- 私人片可能需要 cookies 支援（之後可擴展）
- 詳見 README.md 同 docs/architecture.md
