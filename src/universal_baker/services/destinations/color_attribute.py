from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...runtime.context_bake import BakeContext
from .base import BakeDestination


class ColorAttributeBakeDestination(BakeDestination):
    """Color-attribute destination placeholder for the next implementation phase."""

    blender_target = "VERTEX_COLORS"

    def invalidate_previous_output(self, ctx: BakeContext) -> None:
        # Color attributes are stored directly on mesh data, not in the image
        # output repository. Attribute-specific invalidation will be added with
        # the concrete color-attribute implementation.
        return

    def prepare(self, ctx: BakeContext) -> None:
        raise NotImplementedError(
            "Color Attribute baking is not implemented yet. "
            "The destination lifecycle is in place; attribute preparation is next."
        )

    def finalize(self, ctx: BakeContext) -> None:
        raise NotImplementedError("Color Attribute result finalization is not implemented yet")

    def cleanup(self, ctx: BakeContext) -> None:
        return
