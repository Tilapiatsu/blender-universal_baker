from __future__ import annotations

import bpy

from ..constant import SAFE_CHR
from ..core.registry_transform import registry_transform


def make_safe(value: str) -> str:
    return value.replace(" ", SAFE_CHR).replace("/", SAFE_CHR).replace("\\", SAFE_CHR)


def register():
    registry_transform.register(
        "lower",
        str.lower,
        "Convert to Lowercase",
    )
    registry_transform.register(
        "upper",
        str.upper,
        "Convert to Uppercase",
    )
    registry_transform.register(
        "title",
        str.title,
        "Convert to Titlecase",
    )
    registry_transform.register(
        "capitalize",
        str.capitalize,
        "Convert the first letter of each word to Uppercase",
    )
    registry_transform.register(
        "safe",
        make_safe,
        "Remove any problematic characters",
    )


def unregister():
    pass
