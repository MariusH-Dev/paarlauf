"""One text-only model request for optional grading or benchmark drafting."""

import re

from . import claude, codex, local_models, pi
from .report import require


def validate(provider, model):
    require(isinstance(provider, str) and isinstance(model, str), "provider")
    if provider in local_models.ENDPOINTS:
        require(local_models.valid_model(model), "provider model")
    elif provider == "pi":
        require(pi.valid_model(model), "provider model")
    else:
        require(
            provider in ("claude-code", "codex")
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,127}", model),
            "provider model",
        )


def request(spec, payload, entry, deadline, control, *, system, claude_usd):
    provider, model = spec["provider"], spec["model"]
    validate(provider, model)
    if provider == "claude-code":
        response = claude.invoke(payload, system, model, "low", claude_usd, deadline, control)
        usage = {}
        claude.measure(response, usage)
        entry.update(tokens=usage["tokens"], cost_usd=usage["cost_usd"], delivered_model=usage["model"])
        require(
            response.get("is_error") is False and isinstance(response.get("result"), str), "model response"
        )
        return response["result"]
    if provider == "codex":
        text, tokens = codex.invoke(payload, system, model, "low", deadline, control)
    elif provider == "pi":
        text, tokens = pi.invoke(payload, system, model, deadline, control)
    else:
        require(model in local_models.models(provider, control), "local model unavailable")
        text, tokens = local_models.invoke(payload, system, provider, model, deadline, control)
    entry["tokens"] = tokens
    return text
