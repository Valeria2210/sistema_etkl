"""Adaptador opcional. Gemini elige herramientas; Django conserva permisos, consultas y datos."""
import json
import logging

from django.conf import settings
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


def generate(prompt, config):
    if not settings.GEMINI_API_KEY:
        return None
    try:
        with genai.Client(api_key=settings.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=6000)) as client:
            return client.models.generate_content(model=settings.GEMINI_MODEL, contents=prompt, config=config)
    except Exception as exc:
        # No registrar prompts, respuestas ni URLs que puedan contener credenciales.
        logger.warning("Gemini no disponible (%s); se usa el modo local.", type(exc).__name__)
        return None


def intent(question, tools):
    if not settings.GEMINI_API_KEY:
        return None
    response = generate(question, {
        "system_instruction": "Clasifica la pregunta. Elige solo una herramienta; si no corresponde, elige otro.",
        "tools": [{"function_declarations": [{"name": key, "description": description}
                                              for key, description in tools.items()]}],
        "tool_config": {"function_calling_config": {"mode": "ANY", "allowed_function_names": list(tools)}},
        "automatic_function_calling": {"disable": True},
    })
    calls = response.function_calls if response else None
    if calls and len(calls) == 1 and calls[0].name in tools and not calls[0].args:
        return calls[0].name
    return None


def variants(name, audience):
    fallback = (f"{name}: descubre tu beneficio de fidelidad.", f"Tenemos algo para ti: participa en {name}.")
    response = generate(json.dumps({"campaña": name, "segmento": audience}, ensure_ascii=False), {
        "system_instruction": "Redacta dos mensajes de fidelidad en español, de máximo 240 caracteres. "
                              "No prometas descuentos, fechas ni beneficios no indicados.",
        "response_mime_type": "application/json",
        "response_schema": {"type": "OBJECT", "properties": {"a": {"type": "STRING"}, "b": {"type": "STRING"}},
                            "required": ["a", "b"]},
    })
    try:
        data = json.loads(response.text) if response else {}
        a, b = data["a"].strip(), data["b"].strip()
        if 0 < len(a) <= 240 and 0 < len(b) <= 240 and a != b:
            return a, b
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return fallback
