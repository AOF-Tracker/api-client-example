"""A synchronous, standard-library client for https://aoftracker.org."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from math import isfinite
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

JSON = dict[str, Any]
_FILTERS = frozenset(
    "q type value framework source tag min_confidence since updated_since sort limit offset".split()
)


class APIError(Exception):
    """Request failure. A transport failure has no HTTP status."""

    def __init__(
        self, message: str, *, status: int | None = None, retry_after: int | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class AuthenticationError(APIError):
    """Missing credentials, rejected credentials, or a public-only result with a key."""


@dataclass(frozen=True)
class ExportPage:
    """A single native export, with pagination from the response headers."""

    content: bytes
    total: int
    next_offset: int | None


def _decode(raw: bytes) -> JSON:
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise APIError("Expected a JSON response from AOF Tracker") from None
    if not isinstance(data, dict):
        raise APIError("Expected a JSON object from AOF Tracker")
    return data


def _query(filters: Mapping[str, Any]) -> dict[str, Any]:
    if filters.keys() - _FILTERS:
        raise ValueError("Unknown indicator filter. See the AOF Tracker API reference.")
    query = {k: v for k, v in filters.items() if v is not None}
    for name, low, high in (("limit", 1, 500), ("offset", 0, 2**32 - 1), ("min_confidence", 0, 100)):
        if name in query:
            value = query[name]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer between {low} and {high}")
    return query


class Client:
    """Use Client() for the public preview or Client.from_env() for full access."""

    def __init__(self, api_key: str | None = None, *, timeout: float = 20.0) -> None:
        if api_key is not None and not re.fullmatch(r"aof_[0-9a-fA-F]{64}", api_key):
            raise AuthenticationError("Invalid API key format")
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        self._key = api_key
        self._timeout = timeout

    @classmethod
    def from_env(cls, *, timeout: float = 20.0) -> Client:
        """Read AOF_API_KEY explicitly. Fail if the environment variable is missing."""
        key = os.environ.get("AOF_API_KEY")
        if not key:
            raise AuthenticationError("Set AOF_API_KEY to an approved account's API key")
        return cls(key, timeout=timeout)

    def _request(
        self, path: str, query: Mapping[str, Any] | None = None, *, body: bytes | None = None
    ) -> tuple[bytes, dict[str, str]]:
        target = "/api/v1/" + path
        if query:
            target += "?" + urlencode(query)
        headers = {"User-Agent": "aoftracker-python/0.1.0"}
        if self._key:
            headers["Authorization"] = "Bearer " + self._key
        if body is not None:
            headers["Content-Type"] = "application/json"

        # Fixed HTTPS destination. Do not follow redirects or dereference indicators.
        conn = HTTPSConnection("aoftracker.org", timeout=self._timeout)
        try:
            conn.request("GET" if body is None else "POST", target, body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            fields = {k.lower(): v for k, v in response.getheaders()}
            raw = response.read()
        except (OSError, HTTPException):
            raise APIError("Could not complete the AOF Tracker request") from None
        finally:
            conn.close()

        if not 200 <= status < 300:
            retry = fields.get("retry-after", "")
            try:
                reason = _decode(raw).get("error")
            except APIError:
                reason = None
            message = reason if isinstance(reason, str) else f"AOF Tracker returned HTTP {status}"
            if self._key:
                message = message.replace(self._key, "[redacted]")
            error = AuthenticationError if status in (401, 403) else APIError
            raise error(message, status=status, retry_after=int(retry) if retry.isdecimal() else None)
        return raw, fields

    def _check_access(self, data: JSON) -> None:
        if self._key and data.get("full_access") is not True:
            raise AuthenticationError("Received the public preview. Check your API key.")

    def indicators(self, **filters: Any) -> JSON:
        """Return one page, including items, total, next_offset and full_access."""
        data = _decode(self._request("indicators", _query(filters))[0])
        self._check_access(data)
        return data

    def iter_indicators(self, **filters: Any) -> Iterator[JSON]:
        """Yield records across all matching pages. The limit is the page size."""
        params = _query(filters)
        while True:
            page = self.indicators(**params)
            yield from page["items"]
            offset = page["next_offset"]
            if offset is None:
                return
            if type(offset) is not int or offset <= params.get("offset", 0):
                raise APIError("Invalid pagination offset returned by AOF Tracker")
            params["offset"] = offset

    def detail(self, indicator_id: str) -> JSON:
        """Fetch one indicator, its observations and related records by UUID."""
        return _decode(self._request(f"indicators/{UUID(indicator_id)}")[0])

    def export(self, format: str, **filters: Any) -> ExportPage:
        """Download one page of CSV, JSON, STIX or MISP without changing its bytes."""
        if format not in ("csv", "json", "stix", "misp"):
            raise ValueError("Expected csv, json, stix or misp")
        params = _query(filters)
        if self._key and format != "json":
            # Non-JSON feed formats omit full_access. Check before downloading.
            self.indicators(limit=1)
        raw, fields = self._request("indicators", {**params, "format": format})
        if format == "json":
            self._check_access(_decode(raw))
        try:
            total = int(fields["x-total-count"])
            offset = int(fields["x-next-offset"]) if "x-next-offset" in fields else None
        except (KeyError, ValueError):
            raise APIError("Invalid export pagination headers") from None
        if offset is not None and offset <= params.get("offset", 0):
            raise APIError("Invalid export offset returned by AOF Tracker")
        return ExportPage(raw, total, offset)

    def submit_reports(self, reports: Sequence[Mapping[str, Any]]) -> JSON:
        """Submit up to 50 observations for moderation. Never retry a write automatically."""
        if not self._key:
            raise AuthenticationError("An API key is required to submit reports")
        if not 1 <= len(reports) <= 50 or not all(isinstance(r, Mapping) for r in reports):
            raise ValueError("Provide 1 to 50 report objects")
        body = json.dumps(
            {"reports": [dict(r) for r in reports]}, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        if len(body) > 65536:
            raise ValueError("The report batch exceeds 64 KiB")
        return _decode(self._request("reports", body=body)[0])

    def stats(self) -> JSON:
        """Return service-wide counts and the latest sighting timestamp."""
        return _decode(self._request("stats")[0])

    def health(self) -> JSON:
        """Check API and database availability."""
        return _decode(self._request("health")[0])
