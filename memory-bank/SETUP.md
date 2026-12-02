# YouTube Smart Viewer - Setup Guide

Cross-platform (PC + Android) YouTube downloader, streamer, and AI dubbing tool.

Built with Python + Flet + yt-dlp + faster-whisper + Edge-TTS / Qwen3-TTS.

## 前置要求

- Python 3.10 或以上
- pip
- ffmpeg（系統安裝，用於音頻轉換、影片合併、字幕燒錄）
- (可選) NVIDIA GPU + CUDA — 加速 Whisper / Qwen3-TTS
- (Android) Flet 會自動處理 SDK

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
pip install flet-video

# 可選進階功能
# pip install demucs          # BGM 分離
# pip install qwen-tts        # Voice cloning (Apache-2.0)
# pip install torch           # 根據 CUDA 版本安裝
```

### 4. 執行 (Desktop)

```bash
python main.py
```

### 5. Build Android APK

```bash
pip install 'flet[all]'
flet build apk
```

APK 會喺 `build/apk/`。

### Android 注意
- Whisper / Demucs / Qwen3-TTS 喺手機上會好慢，建議只用 Edge-TTS
- 需要儲存權限（Flet 會自動處理）
- Cookies 檔案需要放喺可讀取位置

## 主要功能

- YouTube 下載（影片 / 音頻 / Playlist）
- 即時串流
- 分類管理（按頻道自動分類）
- **AI 配音 Pipeline**：STT (Whisper) → LLM 翻譯 → TTS (Edge-TTS / Qwen3-TTS Voice Clone)
- 字幕燒錄（可調字體大小）
- Cookies 支援（私人影片）
- 下載佇列（多個 URL 順序處理，支援停止 / 重試失敗）
- Config 持久化（LLM URL、TTS 引擎、cookies 路徑會記住）

## 注意

- 只下載你有權限嘅內容
- Android 上 Whisper / Demucs / Qwen3-TTS 會比較慢，建議只用 Edge-TTS
- 詳見 README.md 同 docs/architecture.md
