"""Voice via Gnani Vachana (speech-to-text and text-to-speech), proxied by our server.

Privacy:
  - The browser never talks to Gnani directly (CSP stays 'self'); the API key stays on the server.
  - Audio is forwarded once for transcription and never stored or logged.
  - Text sent for read-aloud is PII-redacted first (the screen should never show raw IDs anyway).
  - Users are told on screen not to say Aadhaar or bank numbers aloud.
Without GNANI_API_KEY the frontend uses the browser's built-in speech instead.
"""
import json
import logging
import os
import secrets
import urllib.error
import urllib.request

from . import config
from .security.pii import redact
from .security.cloud import VOICE_ALLOWED

log = logging.getLogger("hetu.voice")
LANG = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}


class VoiceError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(os.getenv("GNANI_API_KEY"))


def _key() -> str:
    k = os.getenv("GNANI_API_KEY")
    if not k:
        raise VoiceError("voice service not configured")
    return k


def _send(req: urllib.request.Request, timeout: float = 30.0) -> tuple[str, bytes]:
    """Separate function so tests can replace the network call."""
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.headers.get("Content-Type", ""), r.read()


def transcribe(wav: bytes, lang: str) -> str:
    if not VOICE_ALLOWED.get():
        raise VoiceError("speech consent required")
    if not wav.startswith(b"RIFF") or wav[8:12] != b"WAVE":
        raise VoiceError("audio must be WAV")
    boundary = "----hetu" + secrets.token_hex(12)
    fields = {"language_code": LANG.get(lang, "hi-IN"), "format": "transcribe"}
    if config.GNANI_STT_MODEL:
        fields["model"] = config.GNANI_STT_MODEL
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="audio_file"; filename="speech.wav"\r\n'
                 f'Content-Type: audio/wav\r\n\r\n'.encode() + wav + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(config.GNANI_BASE + "/stt/v3", data=b"".join(parts), method="POST",
                                 headers={"X-API-Key-ID": _key(), "Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": config.USER_AGENT})
    try:
        _, body = _send(req)
        text = (json.loads(body.decode("utf-8")).get("transcript") or "").strip()
    except urllib.error.HTTPError as exc:
        log.warning("Gnani STT failed: HTTP %s", exc.code)
        raise VoiceError("transcription failed") from None
    except Exception as exc:
        log.warning("Gnani STT failed: %s", type(exc).__name__)
        raise VoiceError("transcription failed") from None
    return text[:500]


def synthesize(text: str, lang: str) -> bytes:
    if not VOICE_ALLOWED.get():
        raise VoiceError("speech consent required")
    safe = redact((text or "").strip())[:600]
    if not safe:
        raise VoiceError("nothing to read")
    body = {"text": safe, "voice": config.GNANI_TTS_VOICE, "model": config.GNANI_TTS_MODEL, "language": LANG.get(lang, "hi-IN"),
            "speed": 1.0, "audio_config": {"sample_rate": 24000, "num_channels": 1, "sample_width": 2,
                                           "encoding": "linear_pcm", "container": "wav"}}
    req = urllib.request.Request(config.GNANI_BASE + "/api/v1/tts/inference", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"X-API-Key-ID": _key(), "Content-Type": "application/json", "User-Agent": config.USER_AGENT})
    try:
        ctype, audio = _send(req)
    except urllib.error.HTTPError as exc:
        log.warning("Gnani TTS failed: HTTP %s", exc.code)
        raise VoiceError("speech failed") from None
    except Exception as exc:
        log.warning("Gnani TTS failed: %s", type(exc).__name__)
        raise VoiceError("speech failed") from None
    if not audio.startswith(b"RIFF"):
        raise VoiceError("unexpected audio format")
    return audio
