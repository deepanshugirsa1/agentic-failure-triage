"""Strip likely secrets and cap untrusted trajectory text before it is stored."""

from __future__ import annotations

import re

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|github_pat_[A-Za-z0-9_]+|AKIA[0-9A-Z]{16}|hf_[A-Za-z0-9]{10,})"
)
_MAX = 1500


def sanitize(text: str | None, limit: int = _MAX) -> str | None:
    if text is None:
        return None
    cleaned = _SECRET.sub("[redacted]", str(text)).strip()
    if not cleaned:
        return None
    if len(cleaned) > limit:
        return cleaned[:limit] + "…"
    return cleaned
