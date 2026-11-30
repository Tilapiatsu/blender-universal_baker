from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..runtime.context_bake import BakeContext


class BakeDestination(ABC):
    """Destination-specific lifecycle for a single bake task.

    Bakers produce bake data; destinations prepare Blender's output target and
    decide how the result is finalized and retained.
    """

    blender_target: str

    @abstractmethod
    def invalidate_previous_output(self, ctx: BakeContext) -> None:
        """Invalidate any previous result owned by this destination."""

    @abstractmethod
    def prepare(self, ctx: BakeContext) -> None:
        """Prepare the output target before baker preparation/rendering."""

    @abstractmethod
    def finalize(self, ctx: BakeContext) -> None:
        """Persist/register the result after a successful bake."""

    @abstractmethod
    def cleanup(self, ctx: BakeContext) -> None:
        """Release temporary destination resources."""
