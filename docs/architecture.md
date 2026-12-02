# Architecture Overview

## Layers

1. **UI Layer** (`ui/app.py`)
   - Flet controls (desktop + Android)
   - Non-blocking via threading
   - Progress callbacks from core services

2. **Core Domain** (`core/`)
   - Pure business logic (no Flet dependency)
   - Easy to unit test / reuse

3. **Infrastructure**
   - yt-dlp (download / info / playlist / cookies)
   - faster-whisper (STT)
   - OpenAI-compatible LLM (translation)
   - Edge-TTS / Qwen3-TTS (TTS + voice clone)
   - FFmpeg (alignment, mux, BGM mix, subtitle burn-in)
   - Demucs (optional BGM separation)
   - JSON config persistence

## Core Modules

| Module | Responsibility |
|--------|----------------|
| `downloader.py` | yt-dlp download, playlist, cookies, progress |
| `streamer.py` | Get streamable URL |
| `organizer.py` | Category folders, auto-assign by channel |
| `dubber.py` | Full dubbing pipeline (STT → Translate → TTS → Align → Mux → Burn) |
| `queue_manager.py` | Sequential download queue |
| `dub_models.py` | Dataclasses: TranscriptSegment, DubbingConfig, DubbingResult |
| `models.py` | VideoInfo, DownloadProgress |
| `config.py` | Persistent settings (LLM URL, TTS engine, cookies path) |

## Data Flow

### Download / Stream
```
User pastes URL
    ↓
UI → YTDownloader.get_video_info() → VideoInfo
    ↓
UI suggests category (by channel)
    ↓
Download: YTDownloader.download() → Organizer folders
Stream: YTStreamer.get_stream_url() → flet-video
Queue: DownloadQueue → sequential downloads
```

### Dubbing Pipeline
```
URL
    ↓
extract_audio (yt-dlp)
    ↓
transcribe (faster-whisper)
    ↓
translate (OpenAI-compatible LLM)
    ↓
synthesize_tts (Edge-TTS or Qwen3-TTS voice clone)
    ↓
build_aligned_audio (FFmpeg adelay + amix)
    ↓
[optional] separate_bgm (Demucs) + mix
    ↓
mux_video_with_audio
    ↓
[optional] burn_subtitles (FFmpeg subtitles filter)
    ↓
export_srt
```

## Extensibility

- New TTS engines: implement behind `tts_engine` flag in `Dubber`
- New extractors: subclass or strategy in downloader
- Queue priorities / pause: extend `DownloadQueue`
- Persist history: add SQLite layer later
- Android: Flet builds APK; heavy models (Whisper/Demucs/Qwen3) recommended on desktop only

## Best Practices

- src layout
- Dataclasses + type hints
- Dependency injection (pass downloader, callbacks)
- Optional features behind flags (mux, BGM, burn, voice clone)
- Config persistence
- Logging + progress callbacks
- Cross-platform pathlib
