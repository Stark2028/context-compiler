import base64
import logging
import os
from functools import lru_cache

from opentelemetry import trace

logger = logging.getLogger("context_compiler.telemetry")


@lru_cache(maxsize=1)
def tracer():
    """Create an opt-in exporter for metadata-only spans."""
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    headers = {}
    public = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret = os.getenv("LANGFUSE_SECRET_KEY")
    if not endpoint and public and secret:
        root = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com").rstrip("/")
        endpoint = f"{root}/api/public/otel/v1/traces"
        encoded = base64.b64encode(f"{public}:{secret}".encode()).decode("ascii")
        headers = {"Authorization": f"Basic {encoded}", "x-langfuse-ingestion-version": "4"}
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor
        except ImportError:
            logger.warning("Telemetry export is configured. Install the telemetry extra to enable it.")
        else:
            provider = TracerProvider()
            provider.add_span_processor(BatchSpanProcessor(
                OTLPSpanExporter(endpoint=endpoint, headers=headers or None, timeout=4)))
            return provider.get_tracer("context_compiler")
    return trace.get_tracer("context_compiler")
