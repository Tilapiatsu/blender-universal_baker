from __future__ import annotations

from .base import BakeDestination
from .color_attribute import ColorAttributeBakeDestination
from .image import ImageBakeDestination


class BakeDestinationFactory:
    """Resolve a destination implementation from a bake group's setting."""

    _DESTINATIONS: dict[str, type[BakeDestination]] = {
        "IMAGE_TEXTURES": ImageBakeDestination,
        "VERTEX_COLORS": ColorAttributeBakeDestination,
    }

    @classmethod
    def create(cls, bake_target: str) -> BakeDestination:
        destination_type = cls._DESTINATIONS.get(bake_target)
        if destination_type is None:
            raise ValueError(f"Unsupported bake destination: {bake_target!r}")
        return destination_type()
