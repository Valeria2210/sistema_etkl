import json
import logging

import requests
from django.conf import settings

from . import gemini

logger = logging.getLogger(__name__)


def provider():
    if settings.OPENAI_API_KEY:
        return "OpenAI", settings.OPENAI_MODEL
    if settings.GEMINI_API_KEY:
        return "Gemini", settings.GEMINI_MODEL
    return "Local", None


_MODEL = None


def _models():
    seen = []
    for m in [settings.OPENAI_MODEL, "gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-5-mini", "gpt-3.5-turbo"]:
        if m and m not in seen:
            seen.append(m)
    return seen


def structured(instructions, prompt, properties):
    global _MODEL
    last = None
    for model in ([_MODEL] if _MODEL else _models()):
        try:
            response = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                timeout=(3, 12), allow_redirects=False,
                json={"model": model, "store": False, "max_completion_tokens": 300,
                      "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
                      "response_format": {"type": "json_schema", "json_schema": {
                          "name": "resultado", "strict": True, "schema": {"type": "object", "properties": properties,
                            "required": list(properties), "additionalProperties": False}}}})
            response.raise_for_status()
            _MODEL = model
            return json.loads(response.json()["choices"][0]["message"]["content"])
        except requests.HTTPError as exc:
            last = exc
    raise last


def safe_generate(*args):
    try:
        result = structured(*args)
        return result if isinstance(result, dict) else {}
    except requests.HTTPError as exc:
        body = getattr(exc.response, "text", "")[:200]
        logger.warning("OpenAI no disponible (HTTP %s: %s); se usa el modo local.",
                       getattr(exc.response, "status_code", "?"), body)
        return {}
    except (requests.RequestException, ValueError, TypeError, IndexError, KeyError) as exc:
        logger.warning("OpenAI no disponible (%s); se usa el modo local.", type(exc).__name__)
        return {}


def intent(question, tools):
    if not settings.OPENAI_API_KEY:
        return gemini.intent(question, tools)
    result = safe_generate(f"Clasifica la pregunta con una herramienta permitida: {json.dumps(tools, ensure_ascii=False)}",
                           question, {"tool": {"type": "string", "enum": list(tools)}}).get("tool")
    return result if isinstance(result, str) and result in tools else None


def variants(name, audience):
    if not settings.OPENAI_API_KEY:
        return gemini.variants(name, audience)
    data = safe_generate("Redacta dos mensajes de fidelidad distintos en español, hasta 240 caracteres cada uno. "
                         "No prometas descuentos no indicados.", json.dumps({"nombre": name, "segmento": audience}),
                         {"a": {"type": "string"}, "b": {"type": "string"}})
    a, b = data.get("a"), data.get("b")
    if all(isinstance(s, str) and s.strip() and len(s)<=240 for s in (a, b)) and a != b:
        return a, b
    return f"{name}: descubre tu beneficio de fidelidad.", f"Tenemos algo para ti: participa en {name}."
