from __future__ import annotations

import bpy

from ..core.controller import BakeController
from .panel import bake_group_needed, draw_bake_group_settings

# -------------------------------------------------------------------------
# Main Settings Panel
# -------------------------------------------------------------------------


class UBK_UL_BakeGroupSettingsPanel(bpy.types.Panel):
    bl_idname = "UBK_PT_bake_group_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_label = ""
    # bl_parent_id = "UBK_PT_UniversalBakerPanel"
    bl_options = {"DEFAULT_CLOSED"}

    @bake_group_needed
    def draw_header(self, context):
        layout = self.layout
        active_bake_group = BakeController.active_bake_group(context)

        layout.label(text=f"{active_bake_group.name} Group Settings", icon="OUTLINER")

    @bake_group_needed
    def draw(self, context):
        layout = self.layout

        active_bake_group = BakeController.active_bake_group(context)

        draw_bake_group_settings(layout, active_bake_group)


classes = (UBK_UL_BakeGroupSettingsPanel,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
