from __future__ import annotations

from enum import StrEnum


class BakeTarget(StrEnum):
    IMAGE_TEXTURES = "IMAGE_TEXTURES"
    VERTEX_COLORS = "VERTEX_COLORS"


BAKE_TARGET_ITEMS = [
    (BakeTarget.IMAGE_TEXTURES.value, "Image Textures", "Bake to image textures", "IMAGE_DATA", 0),
    (BakeTarget.VERTEX_COLORS.value, "Color Attribute", "Bake to the active color attribute", "GROUP_VCOL", 1),
]


COLOR_ATTRIBUTE_TYPE_ITEMS = [
    ("FLOAT_COLOR", "Float Color", "32-bit floating-point color values"),
    ("BYTE_COLOR", "Byte Color", "8-bit color values"),
]

COLOR_ATTRIBUTE_DOMAIN_ITEMS = [
    ("CORNER", "Face Corner", "Store a separate color for each face corner"),
    ("POINT", "Point", "Store one color per mesh vertex"),
]
