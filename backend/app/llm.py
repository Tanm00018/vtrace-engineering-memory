"""One small client for every provider (standard library only).

anthropic  -> Claude Messages API
openai / gemini / groq / ollama / local / anything else -> OpenAI-compatible /chat/completions
"""
import json
import urllib.error
import urllib.request

from backend.app.config import settings

PRESETS = {
    "anthropic": ("https://api.anthropic.com", "claude-haiku-5-5"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash"),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "ollama": ("http://127.0.0.1:11434/v1", "llama3.2"),
    "local": ("http://127.0.0.1:8080/v1", "local-model"),
}
KEYLESS = {"ollama", "local"}


class LLMError(RuntimeError):
    """A readable problem the UI can show (never contains the API key)."""


def _resolve():
    provider = settings.llm_provider
    base, model = PRESETS.get(provider, ("", ""))
    return provider, (settings.llm_base_url or base).rstrip("/"), (settings.llm_model or model)


def available():
    provider, base, _ = _resolve()
    if provider in ("", "none") or not base:
        return False
    return provider in KEYLESS or bool(settings.llm_api_key)


def status():
    provider, base, model = _resolve()
    return {"provider": provider, "model": model, "base_url": base, "configured": available(),
            "needs_key": provider not in KEYLESS and provider not in ("", "none") and not settings.llm_api_key}


def complete(system, user, max_tokens=900, timeout=90):
    provider, base, model = _resolve()
    if provider in ("", "none"):
        raise LLMError("No AI model configured. Set LLM_PROVIDER and LLM_API_KEY in .env.")
    if not base:
        raise LLMError(f"Unknown provider '{provider}'. Set LLM_BASE_URL in .env.")
    if provider not in KEYLESS and not settings.llm_api_key:
        raise LLMError(f"LLM_API_KEY is missing for provider '{provider}'.")

    if provider == "anthropic":
        url = f"{base}/v1/messages"
        headers = {"Content-Type": "application/json", "x-api-key": settings.llm_api_key,
                   "anthropic-version": "2023-06-01"}
        body = {"model": model, "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}]}
    else:
        url = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if settings.llm_api_key:
            headers["Authorization"] = f"Bearer {settings.llm_api_key}"
        body = {"model": model, "max_tokens": max_tokens, "temperature": 0.2, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}

    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = json.loads(resp.read())
        if provider == "anthropic":
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        else:
            text = data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300].replace(settings.llm_api_key or "\0", "***")
        raise LLMError(f"{provider} returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"Could not reach {base}: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise LLMError(f"Request to {provider} failed: {exc}") from exc
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise LLMError(f"Unexpected response from {provider}.") from exc
    text = (text or "").strip()
    if not text:
        raise LLMError(f"{provider} returned an empty answer.")
    return text
