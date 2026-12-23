"""STT backends for voice search.

Priority (matches ESP32_Assistent style + user request):
  1. Remote MSI CUDA Qwen3-ASR (Cantonese-HK fine-tune preferred)
  2. Local llama-server Qwen3-ASR (Vulkan on Alex)
  3. Local SenseVoice via sherpa-onnx (same as ESP32)
  4. MiniMax cloud (good Chinese-English code-switching)
  5. Google free Web Speech (last resort only)

All functions take WAV bytes (or a path) and return a text string or "".
"""

from __future__ import annotations

import os
import tempfile
from typing import Optional

# Default endpoints. Override with env vars.
MSI_QWEN_URL = os.environ.get("YTV_MSI_ASR_URL", os.environ.get("QWEN3_ASR_URL", "http://192.168.1.100:8080"))  # ESP32 uses 8080; set to MSI LAN IP
LOCAL_QWEN_URL = os.environ.get("YTV_LOCAL_ASR_URL", os.environ.get("QWEN3_ASR_URL", "http://127.0.0.1:8080"))  # same as ESP32 start_qwen3_asr.cmd
MINIMAX_STT_URL = os.environ.get("MINIMAX_STT_URL", "https://api.minimaxi.com/v1/speech_to_text")  # China endpoint, same as ESP32
MINIMAX_API_KEY = os.environ.get("MINIMAX_API_KEY", "")  # loaded from .env in ESP32; set the same env var here


def _post_openai_audio(url: str, wav_bytes: bytes, timeout: float = 8.0) -> str:
    """Send WAV to a llama-server / OpenAI-compatible ASR endpoint.

    Qwen3-ASR via llama.cpp expects multimodal chat with audio.
    This is a minimal implementation; adjust payload if the server expects
    a different shape.
    """
    try:
        import urllib.request
        import json
        import base64

        b64 = base64.b64encode(wav_bytes).decode()
        payload = {
            "model": "qwen3-asr",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Transcribe this audio in Hong Kong Cantonese (keep English words in English)."},
                        {"type": "audio", "audio": {"data": b64, "format": "wav"}},
                    ],
                }
            ],
            "temperature": 0.0,
            "max_tokens": 256,
        }
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            url.rstrip("/") + "/v1/chat/completions",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode())
        text = body.get("choices", [{}])[0].get("message", {}).get("content", "")
        return (text or "").strip()
    except Exception:
        return ""


def try_qwen_remote(wav_bytes: bytes) -> str:
    return _post_openai_audio(MSI_QWEN_URL, wav_bytes)


def try_qwen_local(wav_bytes: bytes) -> str:
    return _post_openai_audio(LOCAL_QWEN_URL, wav_bytes)


def try_sensevoice(wav_bytes: bytes) -> str:
    """SenseVoice via sherpa-onnx (same engine as ESP32 voice_stt_local)."""
    try:
        import sherpa_onnx
        # Paths follow ESP32 convention; override with env if needed.
        model = os.environ.get(
            "SENSEVOICE_MODEL",
            r"D:\AIProject\model\sense-voice\model.onnx",
        )
        tokens = os.environ.get(
            "SENSEVOICE_TOKENS",
            r"D:\AIProject\model\sense-voice\tokens.txt",
        )
        if not (os.path.isfile(model) and os.path.isfile(tokens)):
            return ""

        recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=model,
            tokens=tokens,
            num_threads=2,
            sample_rate=16000,
            use_itn=True,
            provider="cpu",
        )
        # Convert WAV bytes -> float samples (simple, assumes 16-bit mono 16 kHz)
        import array
        import wave
        import io

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
        data = array.array("h")
        data.frombytes(pcm)
        samples = [v / 32768.0 for v in data]

        stream = recognizer.create_stream()
        stream.accept_waveform(16000, samples)
        recognizer.decode_stream(stream)
        text = getattr(getattr(stream, "result", None), "text", "") or ""
        # Strip SenseVoice tags
        import re
        text = re.sub(r"<\|[^|]*\|>", "", text).strip()
        return text
    except Exception:
        return ""


def try_minimax(wav_bytes: bytes) -> str:
    """MiniMax STT. Omit language header so it handles Chinese-English code-switching."""
    if not MINIMAX_API_KEY:
        return ""
    try:
        import urllib.request
        import json

        boundary = "----YTVBoundary"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="model"\r\n\r\n'
            f"asr-1.0\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode() + wav_bytes + f"\r\n--{boundary}--\r\n".encode()

        req = urllib.request.Request(
            MINIMAX_STT_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {MINIMAX_API_KEY}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                # no language header → auto / code-switching
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode())
        return (result.get("text") or "").strip()
    except Exception:
        return ""


def try_google(wav_bytes: bytes) -> str:
    """Last-resort free Google Web Speech. Weak on code-switching."""
    try:
        import speech_recognition as sr
        r = sr.Recognizer()
        audio = sr.AudioData(wav_bytes, 16000, 2)  # rough; better to pass real AudioData
        for lang in ("yue-HK", "zh-HK", "en-US"):
            try:
                return r.recognize_google(audio, language=lang).strip()
            except Exception:
                continue
    except Exception:
        pass
    return ""


def transcribe(wav_bytes: bytes) -> tuple[str, str]:
    """Run the full priority chain. Returns (text, engine_name)."""
    for name, fn in (
        ("msi-qwen", try_qwen_remote),
        ("local-qwen", try_qwen_local),
        ("sensevoice", try_sensevoice),
        ("minimax", try_minimax),
        ("google", try_google),
    ):
        text = fn(wav_bytes)
        if text:
            return text, name
    return "", "none"
