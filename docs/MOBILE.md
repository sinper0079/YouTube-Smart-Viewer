# 手機版

YTVault 用 Flet，可以出 Android APK。手機搵唔到 desktop 個程式，要安裝 APK 或者用瀏覽器開 web 版。

## 出 APK

喺專案目錄：

```powershell
pip install flet
flet build apk --split-per-abi
```

第一次會自動裝 Android SDK 同 JDK 17，要幾分鐘。完成後 APK 喺 `build/apk/`。

只出常用 64-bit 手機：

```powershell
flet build apk --arch arm64-v8a
```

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
