"""Text that has been through the guard (architecture 7.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_KEY = object()  # held by this package only; test_import_rules checks that nobody else takes it


class SafeText:
    """Redacted text. Only guard.redact() can create one.

    It never prints its content, so a stray log line or error cannot reveal it.
    """

    __slots__ = ("kinds", "value")
    value: str
    kinds: tuple[str, ...]  # kinds of personal data removed, never the values

    def __init__(self, value: str, kinds: tuple[str, ...] = (), *, key: object = None) -> None:
        if key is not _KEY:
            raise TypeError("SafeText can only be created by guard.redact()")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "kinds", kinds)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("SafeText cannot be changed")

    __delattr__ = __setattr__  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"<SafeText {len(self.value)} chars>"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SafeText) and other.value == self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __reduce__(self) -> Any:  # pickling would allow a copy to be built without the guard
        raise TypeError("SafeText cannot be pickled or copied")


@dataclass(frozen=True)
class FactText:
    """The text of an approved official fact. Created by the corpus loader only."""

    value: str
