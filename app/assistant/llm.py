import json

import httpx
from opentelemetry.trace import SpanKind

from . import config, telemetry

# Valor de gen_ai.provider.name: o provider simulado, que só usa o formato da API da OpenAI.
PROVIDER_NAME = "provider-fake"

_client = httpx.Client(
    base_url=config.PROVIDER_BASE_URL,
    headers={"Authorization": f"Bearer {config.PROVIDER_API_KEY}"},
    timeout=20.0,
)


def _genai_messages(messages: list[dict], **extra) -> str:
    """As mensagens no formato de gen_ai.input.messages / gen_ai.output.messages, em JSON."""
    return json.dumps([{"role": m["role"], "parts": [{"type": "text", "content": m["content"]}], **extra}
                       for m in messages], ensure_ascii=False)


def chat(messages: list[dict]) -> tuple[str, dict]:
    """Devolve o texto gerado e o objeto usage do provider."""
    with telemetry.tracer.start_as_current_span(f"chat {config.CHAT_MODEL}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", PROVIDER_NAME)
        span.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
        telemetry.set_content(span, "gen_ai.input.messages", _genai_messages(messages))

        response = _client.post("/chat/completions", json={"model": config.CHAT_MODEL, "messages": messages})
        response.raise_for_status()
        body = response.json()
        choice, usage = body["choices"][0], body.get("usage", {})

        span.set_attribute("gen_ai.response.model", body.get("model", ""))
        span.set_attribute("gen_ai.response.id", body.get("id", ""))
        span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
        span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
        # Gravado mesmo quando é zero: zero em chamadas seguidas é o sintoma do INC-04.
        span.set_attribute("gen_ai.usage.cache_read.input_tokens",
                           usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
        telemetry.set_content(span, "gen_ai.output.messages",
                              _genai_messages([choice["message"]], finish_reason=choice.get("finish_reason") or ""))
        return choice["message"]["content"], usage


def embed(texts: list[str]) -> list[list[float]]:
    response = _client.post("/embeddings", json={"model": config.EMBEDDING_MODEL, "input": texts})
    response.raise_for_status()
    data = sorted(response.json()["data"], key=lambda item: item["index"])
    return [item["embedding"] for item in data]
