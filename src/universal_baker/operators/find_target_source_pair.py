from __future__ import annotations

import bpy

from ..core.controller import BakeController
from .base import UBK_OT_Base


class UBK_OT_FindTargetSourcePair(UBK_OT_Base):
    """Add selected mesh objects as Target Objects."""

    bl_idname = "ubk.find_target_source_pair"
    bl_label = "Find Target<->Source Pair"
    bl_description = (
        "Search in the scene for targets and sources with matching base name, and feed them in the bake group"
    )
    bl_options = {"REGISTER", "UNDO"}

    search_in: bpy.props.EnumProperty(
        name="Search In",
        items=[
            ("SCENE", "Current Scene", ""),
            ("BLEND", "Blend File", ""),
        ],
        description="Where to look for target and source objects",
    )

    target_suffix: bpy.props.StringProperty(
        name="Target Suffix",
        default="_low",
    )

    source_suffix: bpy.props.StringProperty(
        name="Source Suffix",
        default="_high",
    )

    use_collection_as_source: bpy.props.BoolPoroperty(
        name="Use collection as source",
        default=True,
        description="All the objects in a collection can be used as source objects, Enabling this option will compare the name of the Collection instead of the name of the Object. If no correspondance is found, it will try to compare object names",
    )

    def execute(self, context):
        objects = BakeController.add_selected_target_objects(context)

        if not objects:
            self.report({"WARNING"}, "No mesh objects were added.")

            return {"CANCELLED"}
        elif None in objects:
            self.report({"WARNING"}, "Some Object were not added properly.")

            return {"CANCELLED"}

        self.report({"INFO"}, f"Added {len(objects)} bake target(s).")

        return {"FINISHED"}


classes = (UBK_OT_FindTargetSourcePair,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
