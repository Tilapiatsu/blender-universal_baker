from __future__ import annotations

from abc import ABC, abstractmethod

from ..constant import LOG
from ..resources.image_buffer import ImageBuffer


class Compositor(ABC):
    id: str
    name: str
    description: str
    icon: str

    @abstractmethod
    def composite(self, buffer: ImageBuffer, image: ImageBuffer) -> None:
        """Composite Image to buffer"""

    @staticmethod
    def match_size(buffer: ImageBuffer, image: ImageBuffer) -> ImageBuffer:
        """Return `image` resized to `buffer` size, without mutating either."""
        if (buffer.width, buffer.height) != (image.width, image.height):
            LOG.warning(f"Resizing {image.name} {image.width}x{image.height} -> {buffer.width}x{buffer.height}")
            return image.resized(buffer.width, buffer.height)
        return image
