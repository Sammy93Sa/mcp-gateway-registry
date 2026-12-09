"""PostHog analytics client for the registry.

The client is created once, where the FastAPI app is built (``registry/main.py``),
and attached to ``app.state.posthog``. Route handlers reach it through the
``get_posthog`` dependency, which returns ``None`` when PostHog is not configured.
"""

import atexit
import logging

from fastapi import Request
from posthog import Posthog

from .config import settings

logger = logging.getLogger(__name__)


def create_posthog_client() -> Posthog | None:
    """Create the shared PostHog client, or return None when no token is configured."""
    token = (settings.posthog_project_token or "").strip()
    if not token:
        # Server-side: warn outside production, stay a silent no-op in production.
        if settings.is_local_dev:
            logger.warning(
                "POSTHOG_PROJECT_TOKEN variable required by PostHog is missing or "
                "un-configured, this causes events to be silently missed. This error "
                "stops appearing once POSTHOG_PROJECT_TOKEN is configured"
            )
        return None

    client = Posthog(
        token,
        host=settings.posthog_host,
        enable_exception_autocapture=True,
    )
    atexit.register(client.shutdown)
    return client


def get_posthog(request: Request) -> Posthog | None:
    """FastAPI dependency: the shared PostHog client attached at app startup, or None."""
    return getattr(request.app.state, "posthog", None)
