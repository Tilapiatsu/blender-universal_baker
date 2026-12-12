from __future__ import annotations

import bpy
from mathutils import Vector

from universal_baker.constant import LOG


class ObjectOffset:
    """Apply a reversible scene offset without depending on undo history.

    The original locations are captured once. ``revert`` restores those exact
    values instead of subtracting the offset, because Blender undo/redo may
    already have changed object transforms while this Python service remains
    alive.
    """

    def __init__(self, objects: list[bpy.types.Object], distance: tuple[float, float, float]) -> None:
        # Store names rather than long-lived RNA references. De-duplicate names
        # because callers may append an object that is already in the scene.
        self.object_names = list(dict.fromkeys(o.name for o in objects if o is not None))
        self.distance = Vector(distance)
        self._original_locations: dict[str, tuple[float, float, float]] = {}
        for name in self.object_names:
            obj = bpy.data.objects.get(name)
            if obj is not None:
                self._original_locations[name] = tuple(obj.location)
        self._offseted = False

    @property
    def objects(self):
        return [obj for name in self.object_names if (obj := bpy.data.objects.get(name)) is not None]

    def offset(self):
        for obj in self.objects:
            original = self._original_locations.get(obj.name)
            if original is None:
                # Objects added after construction have no captured baseline;
                # capture their current position before moving them.
                original = tuple(obj.location)
                self._original_locations[obj.name] = original
            LOG.debug(f"Offsetting object {obj.name}")
            obj.location = Vector(original) + self.distance

        self._offseted = True

    def revert(self):
        # Do not early-out based on _offseted: undo may have restored some or
        # all transforms while this Python-side flag remained unchanged.
        for obj in self.objects:
            original = self._original_locations.get(obj.name)
            if original is None:
                continue
            LOG.debug(f"Restoring object {obj.name} Position")
            obj.location = Vector(original)

        self._offseted = False

    def __enter__(self):
        self.offset()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.revert()
