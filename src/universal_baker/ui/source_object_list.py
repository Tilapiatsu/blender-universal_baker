from __future__ import annotations

import bpy

from ..constant import ICON_COLLECTION, ICON_REFRESH, ICON_SOURCE_OBJECT, ICON_TARGET_OBJECT
from .list import draw_indent


class UBK_UL_SourceObjectList(bpy.types.UIList):
    """UIList displaying the bake source objects."""

    bl_idname = "UBK_UL_SourceObjectList"

    def filter_items(self, context, data, propname):
        items = getattr(data, propname)

        flags = [self.bitflag_filter_item] * len(items)
        order = []

        return flags, order

    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index, flt_flag):
        obj_settings = item

        if self.layout_type in {"DEFAULT", "COMPACT"}:
            self.draw_default(layout, obj_settings, index)

        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"

            layout.label(text="", icon=ICON_TARGET_OBJECT)

    def draw_default(self, layout, item, index: int):
        """Draw one object row."""

        row = layout.row(align=True)
        draw_indent(item, row, "expanded", 0, len(item.collection_objects))

        row.prop(item, "enabled", text="")

        row = layout.row(align=True)
        if not item.enabled:
            row.enabled = False

        if item.use_collection:
            self.draw_collection(layout, item, index)
        else:
            self.draw_object(row, item.object)

    def draw_collection(self, layout, item, index):
        col = layout.column(align=True)
        if not item.enabled:
            col.enabled = False

        if item.collection is None or len(item.collection_objects) == 0:
            col.label(text="<Missing or Empty Collection>", icon="ERROR")
            return

        row = col.row(align=True)
        row.label(text=f"{item.collection.name}", icon=ICON_COLLECTION)
        row.operator("ubk.refresh_source_collection_object", text="", icon=ICON_REFRESH).index = index

        if not item.expanded:
            return

        objs = item.collection_objects
        for o in objs:
            col.label(text=f"{o.object.name}", icon=ICON_SOURCE_OBJECT)

    def draw_object(self, layout, obj):
        if obj is not None:
            layout.prop(obj, "name", text="", emboss=False, icon=ICON_SOURCE_OBJECT)

        else:
            layout.label(text="<Missing Object>", icon="ERROR")

    def draw_filter(self, context, layout):
        """Reserved for future filtering options."""
        pass


classes = (UBK_UL_SourceObjectList,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
