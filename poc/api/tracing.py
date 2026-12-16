"""Traces for Phoenix: which route found a match, what each search returned, what the agents did (D21).

Off unless a test script calls start(). Phoenix stores what it receives, and the website promises
not to store medicine lists, so main.py must never call it. While off, every call here does
nothing and no package is needed.

    Terminal 1, from poc/:      ./phoenix.sh            then open http://localhost:6006
    Terminal 2, from poc/api/:  .venv/bin/python trace_pairs.py Haloperidol Azithromycin
"""

import json
from contextlib import contextmanager

ENDPOINT = "http://127.0.0.1:6006/v1/traces"  # this computer only
PROJECT = "medscheck-tests"
_tracer = None


def start() -> None:
    """Send traces to the local Phoenix. Also records every step of the ADK agents."""
    global _tracer
    from openinference.instrumentation.google_adk import GoogleADKInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource({"openinference.project.name": PROJECT}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=ENDPOINT)))
    GoogleADKInstrumentor().instrument(tracer_provider=provider)
    _tracer = provider.get_tracer("medscheck")


class Span:
    """One step. Does nothing while tracing is off."""

    def __init__(self, span=None):
        self._span = span

    def note(self, **values) -> None:
        """Show these values on the step. Text as it is, the rest as JSON."""
        if self._span:
            for key, value in values.items():
                if value is not None:
                    name = {"input": "input.value", "output": "output.value"}.get(key, f"medscheck.{key}")
                    self._span.set_attribute(name, value if isinstance(value, (str, int, float, bool))
                                             else json.dumps(value, ensure_ascii=False))

    def passages(self, found: list[dict]) -> None:
        """Show passages as Phoenix documents, and how many there are."""
        if self._span:
            self._span.set_attribute("medscheck.passages_found", len(found))
            for i, p in enumerate(found):
                doc = f"retrieval.documents.{i}.document"
                self._span.set_attribute(f"{doc}.content", p["text"])
                self._span.set_attribute(f"{doc}.metadata", json.dumps(
                    {k: p[k] for k in ("label_of", "mentions", "match", "term", "section", "title", "url") if k in p}))

    @contextmanager
    def active(self):
        """Steps started inside belong to this one, also in another thread. Does not end it."""
        if self._span is None:
            yield self
            return
        from opentelemetry import trace
        with trace.use_span(self._span, end_on_exit=False):
            yield self

    def end(self) -> None:
        if self._span:
            self._span.end()


def open_span(name: str, kind: str = "CHAIN") -> Span:
    """A step that the caller ends with end(). kind: CHAIN, RETRIEVER, AGENT or LLM."""
    return Span(_tracer and _tracer.start_span(name, attributes={"openinference.span.kind": kind}))


@contextmanager
def step(name: str, kind: str = "CHAIN"):
    """A step that ends with the block. An error is recorded on it and passed on."""
    span = open_span(name, kind)
    try:
        with span.active():
            yield span
    finally:
        span.end()


def finish() -> None:
    """Send what is left. Call it before the script ends."""
    if _tracer:
        _tracer.span_processor.force_flush()
