from datetime import datetime


def iso(value: datetime | None) -> str | None:
    """RFC 3339 UTC string, or None."""
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")
