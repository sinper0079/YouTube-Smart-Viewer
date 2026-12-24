# 跨平台架構

同一套 code，桌面同手機都用。平台分別集中喺 `src/ytvault/core/platform.py`。
其他模組問能力，唔好自己寫 `if android`。

## 行業做法

睇過 Vidsaver、video-dl、ElePlay、Seal、KDownloader：

- 唔分叉兩份 App。一個 codebase，`flet build` 出 desktop 同 APK。
- 能力偵測：有 ffmpeg 先合併 `bv*+ba`；冇就落單檔 `b[ext=mp4]/b/best`。
- ffmpeg 要 Android 專用二進位，Linux 嗰份喺手機跑唔到。
- 本機模型（CUDA／Vulkan）留喺電腦。手機走雲端 API。
- Cookie：桌面讀瀏覽器；手機用使用者匯入嘅檔。

## 能力表

| 能力 | 桌面 | 手機 |
|------|------|------|
| yt-dlp 下載／串流 | 有 | 有 |
| 合併影片＋音軌 | 有 ffmpeg 先有 | 要另外打包 ffmpeg |
| 讀瀏覽器 cookie | 有 | 無，用 cookie 檔 |
| 本機 STT／TTS | 有 | 無，用 MiniMax 等雲端 |
| 下載路徑 | 使用者揀 | App 自己嘅資料夾 |

## 點更新

改 `platform.py` 一個位，下載、播放、設定都會跟。
唔使每個畫面各自判斷平台。
