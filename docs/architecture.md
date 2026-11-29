# Architecture Overview

## Layers

1. **UI Layer** (`ui/app.py`)
   - Flet controls
   - User interactions
   - Calls core services via threading for non-blocking

2. **Core Domain** (`core/`)
   - Pure business logic
   - No Flet dependency
   - Easy to unit test

3. **Infrastructure**
   - yt-dlp for extraction/download
   - Filesystem for storage
   - JSON for config & categories

## Data Flow

```
User pastes URL
    ↓
UI → YTDownloader.get_video_info() → VideoInfo
    ↓
UI shows title / channel, suggests category
    ↓
User chooses Download or Stream
    ↓
Download: YTDownloader.download() → Organizer folders
Stream: YTStreamer.get_stream_url() → flet-video player
```

## Best Practices Followed

- src layout
- Dataclasses for models
- Dependency injection style (pass base_path, callbacks)
- Logging
- Separation of concerns
- Cross-platform path handling with pathlib
- Progress callbacks for UI updates
