"""Traces da aplicação, exportados por OTLP/HTTP."""

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config

# A única decisão de captura de conteúdo (pergunta, mensagens enviadas ao modelo, resposta):
# só `development` grava. Qualquer outro valor de APP_ENV, inclusive um erro de digitação,
# fica sem conteúdo. O Collector redige CPF e valores em qualquer ambiente (otel/collector.yaml).
CAPTURE_CONTENT = config.APP_ENV == "development"


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


def set_content(span: trace.Span, key: str, value: str) -> None:
    """Grava um atributo de conteúdo. Todo conteúdo passa por aqui, nunca por set_attribute."""
    if CAPTURE_CONTENT:
        span.set_attribute(key, value)
