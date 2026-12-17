"""Shared HTTP client with connection pooling, bounded retries, and backoff."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse

import requests

from routing.constants import (
    HTTP_BACKOFF_BASE_SECONDS,
    HTTP_MAX_RETRIES,
    HTTP_TIMEOUT_SECONDS,
)

_session = requests.Session()


class ExternalServiceError(Exception):
    """Raised when an external HTTP dependency fails or returns invalid data."""

    def __init__(self, message: str, status_code: int = 502, provider: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.provider = provider


def _infer_provider(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc or url


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or 500 <= status_code < 600


def request_json(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    max_retries: int = HTTP_MAX_RETRIES,
) -> dict:
    """Execute an HTTP request and return parsed JSON with bounded retries.

    Retries with exponential backoff on timeouts, connection errors, HTTP 429,
    and 5xx responses. Raises ExternalServiceError on terminal failure.
    """
    provider = _infer_provider(url)
    attempts = max(0, max_retries) + 1

    for attempt in range(attempts):
        try:
            response = _session.request(
                method=method.upper(),
                url=url,
                params=params,
                headers=headers,
                timeout=timeout,
            )
        except requests.Timeout as exc:
            if attempt < attempts - 1:
                time.sleep(HTTP_BACKOFF_BASE_SECONDS * (2**attempt))
                continue
            raise ExternalServiceError(
                f"Request to {provider} timed out after {timeout}s",
                status_code=504,
                provider=provider,
            ) from exc
        except requests.RequestException as exc:
            if attempt < attempts - 1:
                time.sleep(HTTP_BACKOFF_BASE_SECONDS * (2**attempt))
                continue
            raise ExternalServiceError(
                f"Request to {provider} failed: {exc}",
                status_code=502,
                provider=provider,
            ) from exc

        if _is_retryable_status(response.status_code):
            upstream_detail = ""
            try:
                err_json = response.json()
                if isinstance(err_json, dict) and err_json.get("reason"):
                    upstream_detail = f" ({err_json['reason']})"
            except ValueError:
                upstream_detail = ""

            if response.status_code == 429:
                retry_after_raw = response.headers.get("Retry-After")
                try:
                    retry_after_val = float(retry_after_raw) if retry_after_raw is not None else None
                except ValueError:
                    retry_after_val = None
                # Long daily quota blocks should fail fast so fallback providers can run
                if retry_after_val is not None and retry_after_val > 30.0:
                    raise ExternalServiceError(
                        f"Upstream {provider} returned HTTP 429{upstream_detail}",
                        status_code=429,
                        provider=provider,
                    )

            if attempt < attempts - 1:
                delay = HTTP_BACKOFF_BASE_SECONDS * (2**attempt)
                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    try:
                        if retry_after is not None:
                            delay = max(delay, min(5.0, float(retry_after)))
                        else:
                            delay = max(delay, 1.5 * (attempt + 1))
                    except ValueError:
                        delay = max(delay, 1.5 * (attempt + 1))
                time.sleep(delay)
                continue
            raise ExternalServiceError(
                f"Upstream {provider} returned HTTP {response.status_code}{upstream_detail}",
                status_code=429 if response.status_code == 429 else 502,
                provider=provider,
            )

        if response.status_code >= 400:
            raise ExternalServiceError(
                f"Upstream {provider} returned HTTP {response.status_code}",
                status_code=502,
                provider=provider,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise ExternalServiceError(
                f"Invalid JSON response from {provider}",
                status_code=502,
                provider=provider,
            ) from exc

    raise ExternalServiceError(
        f"Request to {provider} exhausted retries",
        status_code=502,
        provider=provider,
    )
