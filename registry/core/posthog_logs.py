"""PostHog log capture for the registry.

Sends a small, purpose-written set of log lines to PostHog Logs over OTLP.
Only the dedicated ``registry.posthog_logs`` logger is exported: it does not
propagate to the root logger, and the exporter handler is attached to it alone,
so the application's existing loggers and handlers are untouched. To also
export the app's existing logs, attach the same handler to the root logger,
i.e. add ``logging.getLogger().addHandler(handler)`` in ``_build_handler``.

The LoggerProvider is private (never registered as the global provider), so it
cannot interfere with any OpenTelemetry setup the app already has.

When ``POSTHOG_PROJECT_TOKEN`` is not configured the logger has no handlers and
every call is a no-op. Export runs on a background thread; nothing here waits
on PostHog during startup.
"""

import logging

from .config import settings

LOGGER_NAME = "registry.posthog_logs"
SERVICE_NAME = "mcp-gateway-registry"
_FLUSH_TIMEOUT_MILLIS = 5000
_EXPORT_TIMEOUT_SECONDS = 5

posthog_logger = logging.getLogger(LOGGER_NAME)
posthog_logger.propagate = False
posthog_logger.setLevel(logging.INFO)
posthog_logger.addHandler(logging.NullHandler())

_logger_provider = None


def setup_posthog_logs() -> logging.Logger:
    """Attach the PostHog OTLP exporter to the dedicated logger (idempotent).

    Returns:
        The dedicated logger. It exports to PostHog only when a project token
        is configured and the OpenTelemetry log exporter is importable.
    """
    global _logger_provider

    if _logger_provider is not None:
        return posthog_logger

    token = (settings.posthog_project_token or "").strip()
    if not token:
        # The missing-token warning is already emitted by create_posthog_client.
        return posthog_logger

    try:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.resources import Resource

        provider = LoggerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
        exporter = OTLPLogExporter(
            endpoint=f"{settings.posthog_host.rstrip('/')}/i/v1/logs",
            headers={"Authorization": f"Bearer {token}"},
            timeout=_EXPORT_TIMEOUT_SECONDS,
        )
        provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
        handler = LoggingHandler(level=logging.INFO, logger_provider=provider)
        posthog_logger.addHandler(handler)
        _logger_provider = provider
    except Exception as exc:
        logging.getLogger(__name__).warning("PostHog log export disabled: %s", exc)

    return posthog_logger


def shutdown_posthog_logs() -> None:
    """Flush and stop the exporter. Never raises."""
    global _logger_provider

    provider = _logger_provider
    if provider is None:
        return
    _logger_provider = None
    try:
        provider.force_flush(_FLUSH_TIMEOUT_MILLIS)
        provider.shutdown()
    except Exception as exc:
        logging.getLogger(__name__).warning("PostHog log flush failed during shutdown: %s", exc)
