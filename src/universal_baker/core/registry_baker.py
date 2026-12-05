from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..bakers.base import BakerBase


class BakerRegistry:
    def __init__(self):
        self._bakers: dict[str, BakerBase] = {}
        self._enum_items = []

    def _refresh_enum_items(self):
        self._enum_items = [
            (
                baker.id,
                baker.name,
                baker.description,
                baker.icon,
                index,
            )
            for index, baker in enumerate(self._bakers.values())
        ]

    def register(self, baker: BakerBase) -> None:
        if baker.id in self._bakers:
            raise ValueError(f"Baker '{baker.id}' already registered.")

        self._bakers[baker.id] = baker
        self._refresh_enum_items()

    def unregister_custom(self, baker_id: str) -> None:
        bakers = []
        for baker in self._bakers:
            if baker.startswith(baker_id):
                bakers.append(baker)

        for baker in bakers:
            b = self._bakers.pop(baker, None)
            if b is not None:
                b.unregister_property_class()

        self._refresh_enum_items()

    def unregister(self, baker_id: str) -> None:
        baker = self._bakers.pop(baker_id, None)
        if baker is not None:
            baker.unregister_property_class()

        self._refresh_enum_items()

    def __getitem__(self, baker_id: str) -> BakerBase:
        return self._bakers[baker_id]

    def exists(self, baker_id: str) -> bool:
        return baker_id in self._bakers

    def items(self):
        return self._bakers.items()

    def values(self):
        return self._bakers.values()

    def keys(self):
        return self._bakers.keys()

    def enum_items(self):
        return self._enum_items

    def __iter__(self) -> Iterator[str]:
        return iter(self._bakers)


registry_baker = BakerRegistry()
