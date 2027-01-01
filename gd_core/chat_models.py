"""Chat-only Gemini capabilities. Unknown IDs inherit provider defaults."""
# https://ai.google.dev/gemini-api/docs/thinking
_STANDARD = ("low", "medium", "high")
_FLASH = ("minimal", *_STANDARD)
_LEVELS = {
    "gemini-4-hydrogen": (*_STANDARD, "xhigh"),
    "gemini-4-neon": (*_STANDARD, "xhigh"),
    "gemini-4-carbon": _STANDARD,
    "gemini-4-argon": _STANDARD,
    "gemini-3.8-flash": _STANDARD,
    "gemini-3.6-flash": _FLASH,
    "gemini-3.5-flash-lite": _FLASH,
    "gemini-3.1-flash-lite": _FLASH,
    "gemini-3.1-pro-preview": _STANDARD,
    "gemini-3-flash-preview": _FLASH,
    "gemini-2.5-flash-lite": _STANDARD,
}


def efforts(model):
    return ("default", *_LEVELS.get(model, ()))


def valid_effort(model, value):
    return value if value in efforts(model) else "default"


def thinking_config(model, value):
    from google.genai import types
    level = valid_effort(model, value)
    if level == "default":
        return None
    if model == "gemini-2.5-flash-lite":
        return types.ThinkingConfig(thinking_budget={"low": 1024, "medium": 4096, "high": 12288}[level])
    return types.ThinkingConfig(thinking_level=level.upper())


def context_limit(model):
    # Input limits from models.list(). Never assume the size of a custom model.
    return 1_048_576 if model in _LEVELS else None
