from __future__ import annotations

import bpy

from ..core.controller import BakeController
from .base import UBK_OT_Base


class UBK_OT_SourceCollectionObjectRefresh(UBK_OT_Base):
    """Add selected mesh objects as Source Objects."""

    bl_idname = "ubk.refresh_source_collection_object"
    bl_label = "Refresh Selected Collection Source Objects"
    bl_description = "Refresh selected Collection Source Objects, all objects in the collection will be registered as source objects. Collections sources are refreshed automatically before baking."
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty(name="Index", default=0)

    @classmethod
    def poll(cls, context):
        """Only available when mesh objects are selected."""
        active_source = BakeController.active_source_object(context)

        if active_source is None:
            return False

        return active_source.use_collection and active_source.collection is not None

    def execute(self, context):
        refreshed = BakeController.refresh_source_collection_object(context, self.index)

        if not refreshed:
            self.report({"WARNING"}, "The collection was not refreshed properly.")

            return {"CANCELLED"}

        self.report({"INFO"}, "The collection was refreshed sucessfully.")

        return {"FINISHED"}


classes = (UBK_OT_SourceCollectionObjectRefresh,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
