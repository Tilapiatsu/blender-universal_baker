from __future__ import annotations

import bpy

from ..core.controller import BakeController
from .base import UBK_OT_Base


class UBK_OT_SourceCollectionObjectAdd(UBK_OT_Base):
    """Add selected mesh objects as Source Objects."""

    bl_idname = "ubk.add_source_collection_object"
    bl_label = "Add Selected Collection Source Objects"
    bl_description = "Add selected Collection as Source Objects to the active target object"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        """Only available when mesh objects are selected."""

        return bpy.context.collection is not None

    def execute(self, context):
        collection = BakeController.add_selected_source_collection_objects(context)

        if not collection:
            self.report({"WARNING"}, "No collection were added.")

            return {"CANCELLED"}

        self.report({"INFO"}, f"Added {collection.name} Source collection Object.")

        return {"FINISHED"}


classes = (UBK_OT_SourceCollectionObjectAdd,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
