"""Settings for each LLM provider."""

PROVIDERS = {
    "openai": {"base_url": None, "key": "OPENAI_API_KEY", "model": "OPENAI_MODEL"},
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key": "GEMINI_API_KEY",
        "model": "GEMINI_MODEL",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key": "DEEPSEEK_API_KEY",
        "model": "DEEPSEEK_MODEL",
    },
}
