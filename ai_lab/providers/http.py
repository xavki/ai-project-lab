"""Tiny stdlib HTTP helper (no third-party dependency) with error mapping."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ..errors import (
    ProviderAuthError,
    ProviderError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
)


def request_json(method: str, url: str, provider: str, payload: dict | None = None,
                 headers: dict[str, str] | None = None, timeout: float = 300) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        msg = f"{provider}: HTTP {exc.code}: {body}"
        if exc.code == 429:
            raise RateLimitError(msg, provider, exc.code) from None
        if exc.code in (401, 403):
            raise ProviderAuthError(msg, provider, exc.code) from None
        raise ProviderError(msg, provider, exc.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:  # socket.timeout is TimeoutError
        if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
            raise ProviderTimeoutError(f"{provider}: timed out after {timeout}s ({url})", provider) from None
        raise ProviderUnavailableError(f"{provider}: cannot reach {url}: {exc}", provider) from None
    except json.JSONDecodeError as exc:
        raise ProviderError(f"{provider}: invalid JSON response: {exc}", provider) from None
