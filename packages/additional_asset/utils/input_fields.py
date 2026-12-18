"""Request field names in any letter case, with or without underscores.

`CustomerId`, `customerid`, `CUSTOMERID` and `customer_id` are the same input, as the integration guide says and
as the reference validator does (asset_validator/core/request_keys.py lowercases every key and removes the
underscores). If a request sends the same field twice in different spellings, the later one wins, also as in the
reference. Used by both routes' JSON and multipart parsers; the check flags follow the same rule
(validation_catalogue/core/check_flags.py).
"""

from __future__ import annotations

from typing import Any, Iterable


def compact_name(key: Any) -> str:
    """'Customer_Id' -> 'customerid'."""
    return str(key).lower().replace("_", "")


class InputFields:
    """Read request fields by name, whatever their case or underscores."""

    def __init__(self, items: Iterable[tuple[Any, Any]]):
        self._values: dict[str, Any] = {}
        for key, value in items:
            if isinstance(key, str):
                self._values[compact_name(key)] = value  # a later spelling of the same field wins

    def get(self, *names: str) -> Any:
        """The first of `names` (aliases, in order) sent with a value; null and blank text count as not sent."""
        for name in names:
            value = self._values.get(compact_name(name))
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            return value
        return None

    def __contains__(self, name: str) -> bool:
        return compact_name(name) in self._values


__all__ = ["InputFields", "compact_name"]
