"""Which AI and which voice. Env only, read on every request, so a restart with a new .env is all it takes.

  SADIH_LLM_PROVIDER    placeholder (default) | openai | anthropic
  SADIH_LLM_API_KEY     the provider's key. openai may leave it empty when SADIH_LLM_BASE_URL is a local server
  SADIH_LLM_MODEL       the model name, exactly as the provider spells it
  SADIH_LLM_BASE_URL    openai: any OpenAI-compatible API (default https://api.openai.com/v1)
                        anthropic: only for a proxy or a test server (default https://api.anthropic.com)

  SADIH_TTS_PROVIDER    device (default: the phone's own Arabic voice) | openai (OpenAI-compatible /audio/speech)
  SADIH_TTS_API_KEY, SADIH_TTS_MODEL, SADIH_TTS_VOICE, SADIH_TTS_BASE_URL (default https://api.openai.com/v1)
  SADIH_TTS_FORMAT      the audio format asked for: mp3 (default) | wav | … (Groq's Orpheus voices give only wav)
  SADIH_TTS_MAX_CHARS   the longest reply the voice takes (Groq: 200). Longer: the phone's own voice says it.
                        Empty or 0: no limit of the voice's own (the route still cuts at 300)

  Time limits, seconds: SADIH_OPTIONS_TIMEOUT_S 6 · SADIH_SUMMARY_TIMEOUT_S 30 · SADIH_SPEAK_TIMEOUT_S 10 ·
  SADIH_NEXT_TIMEOUT_S 1.6 (does a finished sentence need a reply: short, so the card still opens within 2 s)
"""
import os

LLM_PROVIDERS = ("openai", "anthropic")
TTS_PROVIDERS = ("openai",)


def env(name: str, default: str = "") -> str:
    """Pasted keys arrive with newlines and quotes; clean them the way server.py does."""
    v = os.environ.get(name, default) or ""
    return v.strip().strip('"').strip("'")


def _seconds(name: str, default: float) -> float:
    try:
        return max(0.5, float(env(name) or default))
    except ValueError:
        return default


def llm() -> dict:
    return {"provider": (env("SADIH_LLM_PROVIDER") or "placeholder").lower(), "key": env("SADIH_LLM_API_KEY"),
            "model": env("SADIH_LLM_MODEL"), "base": env("SADIH_LLM_BASE_URL")}


def ai_missing(c: dict | None = None) -> list[str]:
    """The variable NAMES still needed before the chosen AI can run. Never a value."""
    c = c or llm()
    if c["provider"] not in LLM_PROVIDERS:
        return []
    need = []
    if not c["key"] and not (c["provider"] == "openai" and c["base"]):
        need.append("SADIH_LLM_API_KEY")
    if not c["model"]:
        need.append("SADIH_LLM_MODEL")
    return need


def llm_on(c: dict | None = None) -> bool:
    c = c or llm()
    return c["provider"] in LLM_PROVIDERS and not ai_missing(c)


def ai_label() -> str:
    c = llm()
    return f"{c['provider']} · {c['model']}" if llm_on(c) else "placeholder"


def _format(v: str) -> str:
    v = v.lower()
    return v if v.isalnum() and len(v) <= 8 else "mp3"


def _count(name: str) -> int:
    try:
        return max(0, int(env(name) or 0))
    except ValueError:
        return 0


def tts() -> dict:
    return {"provider": (env("SADIH_TTS_PROVIDER") or "device").lower(), "key": env("SADIH_TTS_API_KEY"),
            "model": env("SADIH_TTS_MODEL"), "voice": env("SADIH_TTS_VOICE"), "base": env("SADIH_TTS_BASE_URL"),
            "format": _format(env("SADIH_TTS_FORMAT") or "mp3"), "max_chars": _count("SADIH_TTS_MAX_CHARS")}


def tts_on(c: dict | None = None) -> bool:
    c = c or tts()
    return c["provider"] in TTS_PROVIDERS and bool(c["model"]) and bool(c["key"] or c["base"])


def tts_label() -> str:
    c = tts()
    return c["provider"] if tts_on(c) else "device"


def tts_names() -> dict:
    """The server voice's model and voice name, for settings. Names only, never a key; empty with no server voice."""
    c = tts()
    return {"tts_model": c["model"], "tts_voice": c["voice"]} if tts_on(c) else {"tts_model": "", "tts_voice": ""}


def timeouts() -> dict:
    return {"options": _seconds("SADIH_OPTIONS_TIMEOUT_S", 6), "summary": _seconds("SADIH_SUMMARY_TIMEOUT_S", 30),
            "speak": _seconds("SADIH_SPEAK_TIMEOUT_S", 10), "next": _seconds("SADIH_NEXT_TIMEOUT_S", 1.6)}
