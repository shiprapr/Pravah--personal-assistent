"""Choose Pravah's STT, LLM and TTS providers from .env.local.

Switching provider or model is a config change, not a code change, so every
experiment is easy to repeat and compare in the metrics log.

    PRAVAH_STT=deepgram      PRAVAH_STT_MODEL=nova-3
    PRAVAH_LLM=google        PRAVAH_LLM_MODEL=gemini-3.8-flash   PRAVAH_LLM_THINKING=MINIMAL
    PRAVAH_TTS=cartesia      PRAVAH_TTS_MODEL=sonic-3
"""

import os

from livekit.plugins import cartesia, deepgram, google

# LiveKit plugins must be imported when the program starts (on the main thread),
# never inside a function. Optional ones are imported here if they are installed.
try:
    from livekit.plugins import groq
except ImportError:
    groq = None
try:
    from livekit.plugins import anthropic
except ImportError:
    anthropic = None
try:
    from livekit.plugins import openai
except ImportError:
    openai = None


def _need(plugin, extra: str):
    if plugin is None:
        raise RuntimeError(f'Install it first: uv add "livekit-agents[{extra}]~=1.8"')
    return plugin


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name, "").strip()
    return value or default


def make_stt():
    provider = _env("PRAVAH_STT", "deepgram")
    model = _env("PRAVAH_STT_MODEL")
    if provider == "deepgram":
        return deepgram.STT(model=model or "nova-3", language="multi")
    if provider == "cartesia":
        return cartesia.STT(model=model) if model else cartesia.STT()
    raise ValueError(f"Unknown PRAVAH_STT provider: {provider}")


def make_llm():
    provider = _env("PRAVAH_LLM", "google")
    model = _env("PRAVAH_LLM_MODEL")
    if provider == "google":
        kwargs = {}
        if model:
            kwargs["model"] = model
        # Thinking makes answers smarter but delays the first word; voice wants it low.
        thinking = _env("PRAVAH_LLM_THINKING", "MINIMAL")
        if thinking != "default":
            kwargs["thinking_config"] = {"thinking_level": thinking}
        return google.LLM(**kwargs)
    if provider == "anthropic":
        # needs ANTHROPIC_API_KEY
        return _need(anthropic, "anthropic").LLM(model=model or "claude-haiku-5-5")
    if provider == "groq":
        # needs GROQ_API_KEY
        plugin = _need(groq, "groq")
        return plugin.LLM(model=model) if model else plugin.LLM()
    if provider == "cerebras":
        # needs CEREBRAS_API_KEY
        _need(openai, "openai")
        return (
            openai.LLM.with_cerebras(model=model)
            if model
            else openai.LLM.with_cerebras()
        )
    raise ValueError(f"Unknown PRAVAH_LLM provider: {provider}")


def make_tts():
    provider = _env("PRAVAH_TTS", "cartesia")
    model = _env("PRAVAH_TTS_MODEL")
    voice = _env("PRAVAH_TTS_VOICE")
    language = _env("PRAVAH_TTS_LANGUAGE") 
    if provider == "cartesia":
        kwargs = {}
        if model:
            kwargs["model"] = model
        if voice:
            kwargs["voice"] = voice
        if language:                             # new
            kwargs["language"] = language 
        return cartesia.TTS(**kwargs)
    raise ValueError(f"Unknown PRAVAH_TTS provider: {provider}")


def describe(stt, llm, tts) -> dict[str, str]:
    """A short label for each component, written into every metrics row."""
    return {
        "stt": f"{stt.provider}/{stt.model}",
        "llm": f"{llm.provider}/{llm.model}",
        "tts": f"{tts.provider}/{tts.model}",
    }
