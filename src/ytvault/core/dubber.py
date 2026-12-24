"""
Dubbing pipeline: STT (faster-whisper) -> LLM translation (OpenAI-compatible)
-> TTS (Edge-TTS, optional Qwen3-TTS) -> FFmpeg alignment -> optional mux / BGM mix / subtitle burn-in.

All heavy / optional dependencies are imported lazily so that importing this
module never fails when they are not installed; missing pieces are reported
through DubbingResult.error instead.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, List, Optional

from yt_dlp import YoutubeDL

from .dub_models import DubbingConfig, DubbingResult, TranscriptSegment

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, float], None]


def _safe_name(name: str) -> str:
    safe = "".join(c for c in name if c.isalnum() or c in " -_").strip()
    return safe[:80] or "dub"


def _parse_rate(value: str) -> str:
    return value or "+0%"


class Dubber:
    """Runs the full dubbing pipeline for a video URL."""

    def __init__(self, downloader=None, progress_callback: Optional[ProgressCallback] = None):
        self.downloader = downloader
        self.progress_callback = progress_callback

    # ------------------------------------------------------------------ utils
    def _progress(self, message: str, percent: float) -> None:
        logger.info("dub %.0f%% %s", percent, message)
        if self.progress_callback:
            try:
                self.progress_callback(message, percent)
            except Exception:  # UI callback must never break the pipeline
                logger.debug("progress callback failed", exc_info=True)

    @staticmethod
    def _ffmpeg() -> Optional[str]:
        return shutil.which("ffmpeg")

    @staticmethod
    def _run(cmd: List[str], timeout: int = 3600) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    def _probe_duration(self, path: Path) -> Optional[float]:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            return None
        try:
            cp = self._run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", str(path)], timeout=60)
            return float(cp.stdout.strip())
        except Exception:
            return None

    def _output_dir(self, config: DubbingConfig) -> Path:
        if config.output_dir:
            out = Path(config.output_dir)
        elif self.downloader is not None and getattr(self.downloader, "base_download_path", None):
            out = Path(self.downloader.base_download_path) / "Dubbing"
        else:
            out = Path.home() / "YTVault" / "Dubbing"
        out.mkdir(parents=True, exist_ok=True)
        return out

    # ------------------------------------------------------------- pipeline
    def _load_subtitles_as_segments(self, url: str, work_dir: Path, preferred_langs=None):
        """Try to download and parse YouTube subtitles into timed segments.

        Prefers creator-uploaded, falls back to auto-generated. Returns empty list on failure
        so caller can fall back to Whisper.
        """
        if self.downloader is None:
            return []
        try:
            files = self.downloader.download_subtitles(
                url,
                langs=preferred_langs or ["en.*", "zh.*", ".*-orig"],
                out_dir=work_dir,
            )
        except Exception:
            return []
        if not files:
            return []
        srt_files = [f for f in files if f.suffix.lower() == ".srt"]
        target = srt_files[0] if srt_files else files[0]
        return self._parse_subtitle_file(target)

    def _parse_subtitle_file(self, path: Path):
        """Very simple SRT/VTT parser to TranscriptSegment list."""
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []
        segments = []
        raw = raw.replace(",", ".")
        blocks = [b.strip() for b in raw.split("\n\n") if "-->" in b]
        for block in blocks:
            lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.strip().isdigit()]
            time_line = next((ln for ln in lines if "-->" in ln), None)
            if not time_line:
                continue
            try:
                start_s, end_s = time_line.split("-->")
                def to_sec(ts: str) -> float:
                    ts = ts.strip().split()[0]
                    parts = ts.split(":")
                    if len(parts) == 3:
                        h, m, s = parts
                        return int(h) * 3600 + int(m) * 60 + float(s)
                    if len(parts) == 2:
                        m, s = parts
                        return int(m) * 60 + float(s)
                    return float(parts[0])
                start = to_sec(start_s)
                end = to_sec(end_s)
                text = " ".join(ln for ln in lines if "-->" not in ln).strip()
                if text and end > start:
                    segments.append(TranscriptSegment(start=start, end=end, text=text))
            except Exception:
                continue
        return segments

    def extract_audio(self, url: str, work_dir: Path, want_video: bool = False) -> tuple[Path, Optional[Path], str]:
        """Download best audio (and optionally the video) and return (audio, video, title)."""
        work_dir.mkdir(parents=True, exist_ok=True)
        cookiefile = getattr(self.downloader, "cookiefile", None)
        base_opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
        if cookiefile and Path(cookiefile).exists():
            base_opts["cookiefile"] = str(cookiefile)

        audio_opts = dict(base_opts)
        audio_opts.update({
            "format": "bestaudio/best",
            "outtmpl": str(work_dir / "source_audio.%(ext)s"),
        })
        with YoutubeDL(audio_opts) as ydl:
            info = ydl.extract_info(url, download=True)
        title = (info or {}).get("title") or "dub"
        audio_files = sorted(work_dir.glob("source_audio.*"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not audio_files:
            raise RuntimeError("音頻下載失敗：找不到下載的音頻檔")
        audio = audio_files[0]

        video: Optional[Path] = None
        if want_video:
            video_opts = dict(base_opts)
            video_opts.update({
                "format": "bestvideo+bestaudio/best",
                "merge_output_format": "mp4",
                "outtmpl": str(work_dir / "source_video.%(ext)s"),
            })
            with YoutubeDL(video_opts) as ydl:
                ydl.download([url])
            vids = [p for p in work_dir.glob("source_video.*") if p.suffix.lower() in (".mp4", ".mkv", ".webm")]
            video = vids[0] if vids else None
        return audio, video, title

    def transcribe(self, audio_path: Path, config: DubbingConfig) -> List[TranscriptSegment]:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError("缺少 faster-whisper，請先安裝: pip install faster-whisper") from e
        model = WhisperModel(config.whisper_model or "base", device="auto", compute_type="int8")
        language = None if (config.source_language or "auto") == "auto" else config.source_language
        segments, info = model.transcribe(str(audio_path), language=language)
        detected = getattr(info, "language", None)
        result = []
        for seg in segments:
            text = (seg.text or "").strip()
            if text:
                result.append(TranscriptSegment(start=float(seg.start), end=float(seg.end), text=text, language=detected))
        return result

    def translate(self, segments: List[TranscriptSegment], config: DubbingConfig) -> List[TranscriptSegment]:
        if not segments:
            return segments
        try:
            from openai import OpenAI
        except ImportError as e:
            raise RuntimeError("缺少 openai 套件，請先安裝: pip install openai") from e
        client = OpenAI(base_url=config.llm_base_url, api_key=config.llm_api_key or "lm-studio")
        lang_names = {"en": "English", "zh-HK": "Cantonese (Traditional Chinese)", "zh-CN": "Mandarin (Simplified Chinese)",
                      "zh": "Chinese", "ja": "Japanese", "ko": "Korean"}
        target = lang_names.get(config.target_language, config.target_language)
        batch_size = 20
        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            numbered = "\n".join(f"{n + 1}. {s.text}" for n, s in enumerate(batch))
            prompt = (
                f"Translate each numbered line into {target}. Keep the numbering, one translation per line, "
                f"and output nothing else.\n\n{numbered}"
            )
            resp = client.chat.completions.create(
                model=config.llm_model,
                messages=[
                    {"role": "system", "content": "You are a professional subtitle translator."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            content = (resp.choices[0].message.content or "").strip()
            translated: dict[int, str] = {}
            for line in content.splitlines():
                m = re.match(r"\s*(\d+)[.):、]\s*(.*)", line)
                if m:
                    translated[int(m.group(1))] = m.group(2).strip()
            for n, seg in enumerate(batch):
                seg.translated_text = translated.get(n + 1) or seg.text
            self._progress(f"翻譯中 {min(i + batch_size, len(segments))}/{len(segments)}", 40 + 20 * min(i + batch_size, len(segments)) / len(segments))
        return segments

    def synthesize_tts(self, segments: List[TranscriptSegment], config: DubbingConfig, out_dir: Path) -> List[Optional[Path]]:
        out_dir.mkdir(parents=True, exist_ok=True)
        engine = (config.tts_engine or "edge").lower()
        if engine == "qwen3":
            return self._synthesize_qwen3(segments, config, out_dir)
        try:
            import edge_tts
        except ImportError as e:
            raise RuntimeError("缺少 edge-tts，請先安裝: pip install edge-tts") from e

        voice = config.tts_voice or "en-US-AriaNeural"

        async def _one(text: str, path: Path) -> None:
            await edge_tts.Communicate(text, voice).save(str(path))

        paths: List[Optional[Path]] = []
        for idx, seg in enumerate(segments):
            text = (seg.translated_text or seg.text or "").strip()
            if not text:
                paths.append(None)
                continue
            path = out_dir / f"tts_{idx:04d}.mp3"
            try:
                asyncio.run(_one(text, path))
                paths.append(path)
            except Exception as e:
                logger.warning("TTS failed for segment %d: %s", idx, e)
                paths.append(None)
            self._progress(f"語音合成 {idx + 1}/{len(segments)}", 60 + 20 * (idx + 1) / max(len(segments), 1))
        if segments and not any(paths):
            raise RuntimeError("語音合成全部失敗（請檢查網絡或 TTS voice 名稱）")
        return paths

    def _synthesize_qwen3(self, segments: List[TranscriptSegment], config: DubbingConfig, out_dir: Path) -> List[Optional[Path]]:
        try:
            import soundfile as sf  # type: ignore
            from qwen_tts import Qwen3TTSModel  # type: ignore
        except ImportError as e:
            raise RuntimeError("Qwen3-TTS 未安裝（pip install qwen-tts torch soundfile），或改用 Edge-TTS") from e
        model = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS")
        paths: List[Optional[Path]] = []
        for idx, seg in enumerate(segments):
            text = (seg.translated_text or seg.text or "").strip()
            if not text:
                paths.append(None)
                continue
            path = out_dir / f"tts_{idx:04d}.wav"
            kwargs = {}
            if config.voice_clone_ref_audio:
                kwargs["ref_audio"] = str(config.voice_clone_ref_audio)
                if config.voice_clone_ref_text:
                    kwargs["ref_text"] = config.voice_clone_ref_text
            wavs, sr = model.generate(text=text, **kwargs)
            sf.write(str(path), wavs[0], sr)
            paths.append(path)
        return paths

    def build_aligned_audio(self, segments: List[TranscriptSegment], tts_paths: List[Optional[Path]],
                            out_path: Path, total_duration: Optional[float] = None) -> Path:
        """Place each TTS clip at its segment start using adelay + amix."""
        ffmpeg = self._ffmpeg()
        if not ffmpeg:
            raise RuntimeError("找不到 ffmpeg，請安裝 ffmpeg 並加入 PATH")
        inputs: List[str] = []
        filters: List[str] = []
        labels: List[str] = []
        n = 0
        for seg, pth in zip(segments, tts_paths):
            if not pth or not Path(pth).exists():
                continue
            inputs += ["-i", str(pth)]
            delay_ms = max(int(seg.start * 1000), 0)
            target = max(seg.end - seg.start, 0.25)

            # Probe actual TTS duration. Prefer leaving short clips natural (silence after).
            actual = self._probe_duration(Path(pth)) or target
            actual = max(actual, 0.1)

            # Only speed up when TTS is longer than the slot. Never slow speech.
            # Clamp to a natural range (industry guidance ~0.85–1.15).
            ratio = actual / target
            if ratio > 1.03:
                ratio = min(1.15, ratio)
                tempo = f"atempo={ratio:.3f},"
            else:
                tempo = ""

            # Resample + optional stretch + place at original start.
            # Short clips simply end early; the next adelay keeps later segments anchored.
            filters.append(
                f"[{n}:a]aresample=44100,{tempo}adelay={delay_ms}|{delay_ms}[a{n}]"
            )
            labels.append(f"[a{n}]")
            n += 1
        if n == 0:
            raise RuntimeError("沒有可用的 TTS 音頻片段")
        if n == 1:
            chain = filters[0].replace("[a0]", "[out]")
        else:
            chain = ";".join(filters) + ";" + "".join(labels) + f"amix=inputs={n}:normalize=0:dropout_transition=0[out]"
        cmd = [ffmpeg, "-y", *inputs, "-filter_complex", chain, "-map", "[out]"]
        if total_duration:
            cmd += ["-t", f"{total_duration:.3f}", "-af", "apad"]
        cmd += ["-c:a", "pcm_s16le" if out_path.suffix == ".wav" else "libmp3lame", str(out_path)]
        cp = self._run(cmd)
        if cp.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"FFmpeg 對齊失敗: {cp.stderr[-400:]}")
        return out_path

    def separate_bgm(self, audio_path: Path, work_dir: Path) -> Optional[Path]:
        """Optional Demucs separation; returns the no-vocals stem or None."""
        if not shutil.which("demucs"):
            logger.info("Demucs not installed; skipping BGM separation")
            return None
        cp = self._run(["demucs", "--two-stems", "vocals", "-o", str(work_dir), str(audio_path)])
        stems = list(work_dir.rglob("no_vocals.*"))
        return stems[0] if cp.returncode == 0 and stems else None

    def mix_with_bgm(self, dubbed: Path, bgm: Path, out_path: Path) -> Path:
        ffmpeg = self._ffmpeg()
        cp = self._run([ffmpeg, "-y", "-i", str(dubbed), "-i", str(bgm), "-filter_complex",
                        "[1:a]volume=0.6[b];[0:a][b]amix=inputs=2:normalize=0[out]", "-map", "[out]", str(out_path)])
        return out_path if cp.returncode == 0 and out_path.exists() else dubbed

    def mux_video_with_audio(self, video: Path, audio: Path, out_path: Path) -> Optional[Path]:
        ffmpeg = self._ffmpeg()
        if not ffmpeg:
            return None
        cp = self._run([ffmpeg, "-y", "-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "copy", "-c:a", "aac", "-shortest", str(out_path)])
        return out_path if cp.returncode == 0 and out_path.exists() else None

    @staticmethod
    def _srt_time(t: float) -> str:
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    def export_srt(self, segments: List[TranscriptSegment], path: Path) -> Path:
        lines = []
        for i, seg in enumerate(segments, 1):
            text = seg.translated_text or seg.text
            lines.append(f"{i}\n{self._srt_time(seg.start)} --> {self._srt_time(seg.end)}\n{text}\n")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def burn_subtitles(self, video: Path, srt: Path, out_path: Path, font_size: int = 24) -> Optional[Path]:
        ffmpeg = self._ffmpeg()
        if not ffmpeg:
            return None
        srt_arg = str(srt).replace("\\", "/").replace(":", "\\:")
        cp = self._run([ffmpeg, "-y", "-i", str(video), "-vf",
                        f"subtitles='{srt_arg}':force_style='FontSize={font_size}'", "-c:a", "copy", str(out_path)])
        return out_path if cp.returncode == 0 and out_path.exists() else None

    # ----------------------------------------------------------------- entry
    def translate_subtitles_only(self, url: str, config: Optional[DubbingConfig] = None) -> DubbingResult:
        """Translate subtitles only (no TTS / no audio synthesis).

        Prefer existing YouTube captions, fall back to Whisper, then LLM-translate and export SRT.
        Much faster than full dubbing. Industry pattern: subtitles vs full dub as separate outputs.
        """
        config = config or DubbingConfig()
        result = DubbingResult(video_path=Path(""), status="running")
        try:
            out_dir = self._output_dir(config)
            job_dir = out_dir / "_sub_only"
            job_dir.mkdir(parents=True, exist_ok=True)

            self._progress("載入字幕 / 語音...", 10)
            segments = self._load_subtitles_as_segments(url, job_dir)
            if not segments:
                # Need audio for Whisper fallback
                audio, _, title = self.extract_audio(url, job_dir, want_video=False)
                result.video_path = audio
                self._progress("語音辨識中 (Whisper)...", 30)
                segments = self.transcribe(audio, config)
            else:
                result.video_path = Path("")
                title = "subtitles"

            if not segments:
                raise RuntimeError("冇可用字幕或語音內容")

            result.transcript = segments
            self._progress("翻譯字幕中 (LLM)...", 55)
            self.translate(segments, config)

            stem = _safe_name(title) or "subtitles"
            srt_path = job_dir / f"{stem}.{config.target_language}.srt"
            result.srt_path = self.export_srt(segments, srt_path)
            self._progress("字幕翻譯完成", 100)
            result.status = "done"
        except Exception as ex:
            result.status = "error"
            result.error = str(ex)
            self._progress(f"失敗: {ex}", 0)
        return result

    def run_full_dub(self, url: str, config: Optional[DubbingConfig] = None) -> DubbingResult:
        """Run the pipeline. Never raises: failures are returned in result.error."""
        config = config or DubbingConfig()
        result = DubbingResult(video_path=Path(""), status="running")
        try:
            out_dir = self._output_dir(config)
            want_video = bool(getattr(config, "mux_video", False) or getattr(config, "burn_subtitles", False))

            self._progress("下載音頻中...", 5)
            audio, video, title = self.extract_audio(url, out_dir / "_work", want_video=want_video)
            result.video_path = video or audio
            stem = _safe_name(title)
            job_dir = out_dir / stem
            job_dir.mkdir(parents=True, exist_ok=True)

            # Prefer existing YouTube subtitles (manual > auto), fall back to Whisper
            self._progress("嘗試載入字幕...", 12)
            segments = self._load_subtitles_as_segments(url, job_dir)
            if segments:
                self._progress(f"已使用字幕 ({len(segments)} 段)", 20)
            else:
                self._progress("語音辨識中 (Whisper)...", 15)
                segments = self.transcribe(audio, config)
            if not segments:
                raise RuntimeError("語音辨識沒有產生任何文字")
            # Long videos: keep only the requested window so a 2-hour file
            # does not run STT/TTS on the whole thing at once.
            limit = getattr(config, "max_seconds", None)
            if limit:
                segments = [s for s in segments if s.start < limit]
                for s in segments:
                    if s.end > limit:
                        s.end = float(limit)
                if not segments:
                    raise RuntimeError("頭幾分鐘沒有可配音的內容")
                self._progress(f"只處理頭 {limit // 60} 分鐘 ({len(segments)} 段)", 22)
            result.transcript = segments

            self._progress("翻譯中 (LLM)...", 40)
            self.translate(segments, config)

            self._progress("語音合成中 (TTS)...", 60)
            tts_paths = self.synthesize_tts(segments, config, job_dir / "tts")

            self._progress("對齊音軌中 (FFmpeg)...", 82)
            duration = self._probe_duration(audio)
            dubbed = self.build_aligned_audio(segments, tts_paths, job_dir / f"{stem}_dubbed.wav", duration)

            if config.keep_original_bgm:
                self._progress("分離背景音樂 (Demucs)...", 88)
                bgm = self.separate_bgm(audio, job_dir / "demucs")
                if bgm:
                    dubbed = self.mix_with_bgm(dubbed, bgm, job_dir / f"{stem}_dubbed_bgm.wav")
            result.audio_path = dubbed

            self._progress("輸出字幕 SRT...", 92)
            result.srt_path = self.export_srt(segments, job_dir / f"{stem}.{config.target_language}.srt")

            if video and want_video:
                self._progress("合併影片...", 95)
                muxed = self.mux_video_with_audio(video, dubbed, job_dir / f"{stem}_dubbed.mp4")
                if muxed:
                    result.dubbed_video_path = muxed
                    if getattr(config, "burn_subtitles", False):
                        burned = self.burn_subtitles(muxed, result.srt_path, job_dir / f"{stem}_dubbed_sub.mp4",
                                                     getattr(config, "subtitle_font_size", 24))
                        if burned:
                            result.dubbed_video_path = burned

            result.status = "audio_ready"
            self._progress("配音完成", 100)
        except Exception as e:
            logger.error("Dubbing failed: %s", e)
            result.status = "failed"
            result.error = str(e)
            self._progress(f"配音失敗: {e}", 0)
        return result
