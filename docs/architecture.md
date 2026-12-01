# Architecture

## Overview

YTVault follows a clean modular structure:

- **Core** (`src/ytvault/core/`): Business logic, independent of UI
- **UI** (`src/ytvault/ui/`): Flet presentation layer
- **Config**: Persistent settings

## Data Flow

1. User pastes URL in UI
2. Downloader/Streamer extracts info via yt-dlp
3. Organizer determines target folder
4. Progress updates flow back to UI via callbacks

## Extensibility

- Add new services under `core/`
- Swap UI without touching core
- Categories stored as folders + JSON metadata
