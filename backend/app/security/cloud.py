"""Request-scoped permission; copied into worker threads by asyncio.to_thread."""
from contextvars import ContextVar

AI_ALLOWED = ContextVar("hetu_ai_allowed", default=False)
VOICE_ALLOWED = ContextVar("hetu_voice_allowed", default=False)
