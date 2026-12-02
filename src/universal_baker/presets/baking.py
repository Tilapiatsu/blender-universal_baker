from __future__ import annotations

from pathlib import Path

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel


class UBK_PT_baking_presets_global(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings_global"
    preset_operator = "script.execute_preset"
    preset_add_operator = "ubk.add_baking_preset_global"


class UBK_PT_baking_presets_override(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings_override"
    preset_operator = "script.execute_preset"
    preset_add_operator = "ubk.add_baking_preset_override"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKBakingPresetsGlobal(Menu):
    bl_label = "Baking Presets"
    preset_operator = "script.execute_preset"
    draw = Menu.draw_preset
    preset_subdir = "ubk/baking_settings_global"


class WM_MT_UBKBakingPresetsOverride(Menu):
    bl_label = "Baking Presets"
    preset_operator = "script.execute_preset"
    draw = Menu.draw_preset
    preset_subdir = "ubk/baking_settings_override"


class AddUBKBakingPreset(Operator):
    bl_idname = "ubk.add_baking_preset"
    bl_label = "Add UBK Baking Preset"

    remove_active: bpy.props.BoolProperty(
        name="Remove Active",
        default=False,
    )

    name: bpy.props.StringProperty(name="Name", default="")

    def invoke(self, context, event):
        if self.remove_active:
            return self.execute(context)
        else:
            wm = context.window_manager
            return wm.invoke_props_dialog(self, width=320)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")

    def execute(self, context):

        bpy.ops.ubk.add_baking_preset_global(name=self.name, remove_active=self.remove_active)
        bpy.ops.ubk.add_baking_preset_override(name=self.name, remove_active=self.remove_active)

        return {"FINISHED"}


class AddUBKBakingPresetBase(AddPresetBase, Operator):
    bl_idname = "ubk.add_baking_preset_base"
    bl_label = "Add UBK Baking Preset Base"

    preset_defines = [
        "ubk_project = bpy.context.scene.ubk_project",
        "active_bake_group = ubk_project.bake_groups[ubk_project.active_bake_group_index]",
        "active_baker = active_bake_group.bakers[active_bake_group.active_baker_index]",
    ]

    @property
    def preset_values(self):
        from ..core.controller import BakeController

        active_bake_group = BakeController.active_bake_group(bpy.context)

        if active_bake_group is None:
            raise AttributeError("No active Bake Group")

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            raise AttributeError("No active Baker")

        ret = [
            f"{self.source_settings}.device",
            f"{self.source_settings}.margin",
            f"{self.source_settings}.margin_type",
            f"{self.source_settings}.use_clear",
        ]

        return ret


class AddUBKBakingPresetGlobal(AddUBKBakingPresetBase):
    bl_idname = "ubk.add_baking_preset_global"
    bl_label = "Add UBK Baking Preset Global"
    preset_menu = "WM_MT_UBKBakingPresetsGlobal"

    preset_subdir = "ubk/baking_settings_global"
    source_settings = "ubk_project.settings_bake"


class AddUBKBakingPresetOverride(AddUBKBakingPresetBase):
    bl_idname = "ubk.add_baking_preset_override"
    bl_label = "Add UBK Baking Preset Override"
    preset_menu = "WM_MT_UBKBakingPresetsOverride"

    preset_subdir = "ubk/baking_settings_override"
    source_settings = "active_baker.settings"


def panel_func_global(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKBakingPresetsGlobal.__name__, text=WM_MT_UBKBakingPresetsGlobal.bl_label)
    row.operator(AddUBKBakingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKBakingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


def panel_func_override(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKBakingPresetsOverride.__name__, text=WM_MT_UBKBakingPresetsOverride.bl_label)
    row.operator(AddUBKBakingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKBakingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (
    WM_MT_UBKBakingPresetsGlobal,
    WM_MT_UBKBakingPresetsOverride,
    AddUBKBakingPreset,
    AddUBKBakingPresetGlobal,
    AddUBKBakingPresetOverride,
    UBK_PT_baking_presets_global,
    UBK_PT_baking_presets_override,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
