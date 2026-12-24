# 手機版

YTVault 用 Flet，可以出 Android APK。手機搵唔到 desktop 個程式，要安裝 APK 或者用瀏覽器開 web 版。

## 出 APK

喺專案目錄：

```powershell
git pull
python tools/fetch_android_ffmpeg.py
pip install flet
flet build apk --arch arm64-v8a
```

`fetch_android_ffmpeg.py` 從 Tyrrrz/FFmpegBin 下載 Android arm64 嘅 ffmpeg，放到 `assets/bin/ffmpeg`。呢個檔唔入 git。Linux 嘅 arm64 ffmpeg 喺手機跑唔到。

第一次 `flet build` 會自動裝 Android SDK 同 JDK 17。APK 喺 `build/apk/`。

冇放 ffmpeg 都可以出包。下載會落單檔，唔合併。

## iOS

同一套 code。`is_mobile` 已包括 iOS，版面同 Android 一樣。

| 項目 | iOS |
|------|-----|
| 出包 | `flet build ipa`，**只可以喺 Mac + Xcode** 跑 |
| 播放 | `flet-video` 支援 |
| 下載 | `yt-dlp` 得，落單檔（冇合併） |
| ffmpeg | 唔用。App 沙盒唔准跑額外命令 |
| Cookie／本機模型 | 同 Android，冇 |
| 下載路徑 | App 自己嘅資料夾 |

冇 Mac 可以出 web 版，iPhone 用瀏覽器開。

## 點樣裝

1. 將 APK 傳到手機（USB、雲端、或者 Flet Studio 嘅下載頁）
2. 手機開啟「允許安裝未知來源」
3. 打開 APK 安裝

## Web（唔使裝）

```powershell
flet run --web main.py
```

同一網絡嘅手機會用電腦 IP 開到，例如 `http://192.168.1.10:8550`。

## UI

App 會偵測 Android／iOS，或者視窗闊度少過 700，用較細邊距同較細播放器。完整手機版面之後再調。
