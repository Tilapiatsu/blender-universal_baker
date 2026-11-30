from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import PropertyGroup

from ..services.uv import UVService
from ..services.visualization_cage import update_active_source
from .settings_cage import UBK_CageSettings


def get_uv_layer(self, context, edit_text):
    return [uv.name for uv in self.object.data.uv_layers]


class UBK_SourceObject(PropertyGroup):
    """Source object property"""

    uuid: StringProperty()

    enabled: BoolProperty(
        default=True,
    )
    expanded: BoolProperty(
        name="",
        default=False,
    )

    object: PointerProperty(name="Source Object", type=bpy.types.Object)


class UBK_TargetObject(PropertyGroup):
    """Bake settings for one target object."""

    uuid: StringProperty()

    enabled: BoolProperty(
        default=True,
    )
    expanded_bake_group: BoolProperty(
        name="",
        default=False,
    )
    expanded_target: BoolProperty(
        name="",
        default=False,
    )

    object: PointerProperty(
        name="Target",
        type=bpy.types.Object,
    )
    target_skew: PointerProperty(
        name="skew_target",
        type=bpy.types.Object,
    )

    image: PointerProperty(type=bpy.types.Image)

    source_objects: CollectionProperty(type=UBK_SourceObject)
    active_source_object_index: IntProperty(default=0, update=update_active_source)

    uv_layer: StringProperty(
        name="UV Map", description="UV layer used for baking", default="UVMap", search=get_uv_layer
    )

    settings_cage: PointerProperty(type=UBK_CageSettings)

    @property
    def target_object(self) -> bpy.types.Object:
        if self.settings_cage.is_skew_correction_enabled:
            return self.target_skew
        else:
            return self.object

    @property
    def source_object_list(self) -> list[bpy.types.Object]:
        object_list: list[bpy.types.Object] = [o.object for o in self.source_objects if o.enabled and o is not None]

        return object_list

    @property
    def have_source(self) -> bool:
        return len(self.source_object_list) > 0

    @property
    def is_uv_layer_valid(self):
        return UVService.is_valid_uv_layer(self.object, self.uv_layer)

    def ensure_cage_object(self) -> None:
        if not self.have_source or self.settings_cage.cage_mode == "OBJECT":
            return

        from ..services.cage_object import CageObjectService

        self.settings_cage.cage_object_generated = CageObjectService.acquire(self)


classes = (
    UBK_SourceObject,
    UBK_TargetObject,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
