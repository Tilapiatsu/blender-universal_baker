from __future__ import annotations

from pathlib import Path

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from ..core.registry_baker import registry_baker


class UMI_PT_baker_presets(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "UBK/presets"
    preset_operator = "ubk.execute_preset"
    preset_add_operator = "ubk.add_baker_preset"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKBakerPresets(Menu):
    bl_label = "Baker Presets"
    preset_subdir = "UBK/presets"
    preset_operator = "script.execute_preset"
    draw = Menu.draw_preset

    @property
    def preset_subdir(self):
        from ..core.controller import BakeController

        active_bake_group = BakeController.active_bake_group(bpy.context)

        if active_bake_group is None:
            raise AttributeError("No active Bake Group")

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            raise AttributeError("No active Baker")

        producer = registry_baker[active_baker.baker]

        if producer is None:
            raise AttributeError("Producer not found")

        return AddUBKBakerPreset.operator_path(producer.name)


class AddUBKBakerPreset(AddPresetBase, Operator):
    bl_idname = "ubk.add_baker_preset"
    bl_label = "Add UBK Baker Preset"
    preset_menu = "WM_MT_UBKBakerPresets"

    preset_defines = [
        "ubk_project = bpy.context.scene.ubk_project",
        "active_bake_group = ubk_project.bake_groups[ubk_project.active_bake_group_index]",
        "active_baker = active_bake_group.bakers[active_bake_group.active_baker_index]",
    ]

    skip_prop = ["name", "settings_imported", "bl_rna", "addon_name", "supported_version", "bl_system_properties_get"]

    @property
    def preset_subdir(self):
        from ..core.controller import BakeController

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            raise AttributeError("No active Baker")

        producer = registry_baker[active_baker.baker]

        if producer is None:
            raise AttributeError("Producer not found")

        return AddUBKBakerPreset.operator_path(producer.name)

    @property
    def preset_values(self):
        from ..core.controller import BakeController

        active_bake_group = BakeController.active_bake_group(bpy.context)

        if active_bake_group is None:
            raise AttributeError("No active Bake Group")

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            raise AttributeError("No active Baker")

        properties_blacklist = Operator.bl_rna.properties.keys()

        baker_settings_name = f"{active_baker.baker.lower()}_settings"

        current_baker_settings = getattr(active_baker.baker_settings, baker_settings_name)

        ret = []
        for s in dir(current_baker_settings):
            if s.startswith("__"):
                continue
            if s in self.skip_prop:
                continue
            if s not in properties_blacklist:
                ret.append(f"active_baker.baker_settings.{baker_settings_name}.{s}")

        return ret

    @staticmethod
    def operator_path(produce_name: str) -> str:
        folder = f"{produce_name.replace(' ', '_')}_presets"
        return str(Path("ubk") / folder)


def panel_func(self, context, layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKBakerPresets.__name__, text=WM_MT_UBKBakerPresets.bl_label)
    row.operator(AddUBKBakerPreset.bl_idname, text="", icon="ADD")
    row.operator(AddUBKBakerPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (WM_MT_UBKBakerPresets, AddUBKBakerPreset, UMI_PT_baker_presets)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
