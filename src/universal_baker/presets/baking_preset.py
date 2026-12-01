from __future__ import annotations

from pathlib import Path

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from ..core.registry_baker import registry_baker


class UMI_PT_baking_presets(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings"
    preset_operator = "ubk.execute_preset"
    preset_add_operator = "ubk.add_baking_preset"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKBakingPresets(Menu):
    bl_label = "Baking Presets"
    preset_operator = "script.execute_preset"
    draw = Menu.draw_preset
    preset_subdir = "ubk/baking_settings"


class AddUBKBakingPreset(AddPresetBase, Operator):
    bl_idname = "ubk.add_baking_preset"
    bl_label = "Add UBK Baking Preset"
    preset_menu = "WM_MT_UBKBakingPresets"

    mode: bpy.props.EnumProperty(
        name="Mode",
        default="GLOBAL",
        items=[
            ("GLOBAL", "Global", ""),
            ("ACTIVE", "Active", ""),
        ],
        options={"HIDDEN"},
    )

    preset_defines = [
        "ubk_project = bpy.context.scene.ubk_project",
        "active_bake_group = ubk_project.bake_groups[ubk_project.active_bake_group_index]",
        "active_baker = active_bake_group.bakers[active_bake_group.active_baker_index]",
    ]

    preset_subdir = "ubk/baking_settings"

    @property
    def preset_values(self):
        from ..core.controller import BakeController

        active_bake_group = BakeController.active_bake_group(bpy.context)

        if active_bake_group is None:
            raise AttributeError("No active Bake Group")

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            raise AttributeError("No active Baker")

        source_settings = None

        match self.mode:
            case "GLOBAL":
                source_settings = "active_bake_group.settings"
            case "ACTIVE":
                source_settings = "active_baker.settings"
            case _:
                pass

        ret = [
            f"{source_settings}.device",
            f"{source_settings}.margin",
            f"{source_settings}.margin_type",
            f"{source_settings}.use_clear",
        ]

        return ret


def panel_func(layout, mode: str):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKBakingPresets.__name__, text=WM_MT_UBKBakingPresets.bl_label)
    row.operator(AddUBKBakingPreset.bl_idname, text="", icon="ADD").mode = mode
    op = row.operator(AddUBKBakingPreset.bl_idname, text="", icon="REMOVE")
    op.remove_active = True
    op.mode = mode


classes = (WM_MT_UBKBakingPresets, AddUBKBakingPreset, UMI_PT_baking_presets)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
