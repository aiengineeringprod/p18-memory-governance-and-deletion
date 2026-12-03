import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

tracer = trace.get_tracer("p18-memory-governance", "1.0.0")
erasure_outcomes = Counter(
    "p18_erasure_outcomes", "Erasure requests by terminal status", ["status"]
)
store_steps = Counter(
    "p18_store_steps", "Deletion steps by store and outcome", ["store", "outcome"]
)
policy_denials = Counter("p18_policy_denials", "Governance denials by rule", ["rule"])
audit_events = Counter("p18_audit_events", "Audit events appended", ["event_type"])
erasure_latency = Histogram(
    "p18_erasure_duration_seconds",
    "Time from erasure execution start to receipt",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10),
)


def configure_tracing():
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    provider = TracerProvider(resource=Resource.create({"service.name": "p18-memory-governance"}))
    trace.set_tracer_provider(provider)
    if not endpoint:
        return provider
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
    )
    return provider
