"""Reads .env (no extra dependency); real environment variables override it."""
import os
from backend.app.database import PROJECT_ROOT


def _load():
    values = {}
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    values.update({k: v for k, v in os.environ.items() if k.startswith("LLM_")})
    return values


class Settings:
    def __init__(self):
        v = _load()
        self.llm_provider = v.get("LLM_PROVIDER", "none").lower()   # none|anthropic|openai|gemini|groq|ollama|local
        self.llm_model = v.get("LLM_MODEL", "")                     # empty = provider default (see llm.py)
        self.llm_api_key = v.get("LLM_API_KEY", "")
        self.llm_base_url = v.get("LLM_BASE_URL", "").rstrip("/")   # empty = provider default


settings = Settings()
