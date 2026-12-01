from __future__ import annotations

import bpy
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from bl_operators.presets import AddPresetBase

from ..core.controller import BakeController
from ..core.registry_baker import registry_baker


class UMI_PT_format_presets(PresetPanel, Panel):
    bl_label = "UMI Presets"
    preset_subdir = "UMI/presets"
    preset_operator = "script.execute_preset"
    preset_add_operator = "umi.add_format_preset"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKBakerPresets(Menu):
    bl_label = "Format Presets"
    # preset_subdir = "ubk/presets"
    preset_operator = "script.execute_preset"
    draw = Menu.draw_preset

    @property
    def preset_subdir(self):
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
    bl_idname = "umi.add_format_preset"
    bl_label = "Add UMI Format Preset"
    preset_menu = "WM_MT_UMIFormatPresets"

    preset_defines = [
        f"umi_settings = bpy.context.preferences.addons['{ADDON_PACKAGE}'].preferences.umi_settings.umi_format_import_settings"
    ]

    skip_prop = ["name", "settings_imported", "bl_rna", "addon_name", "supported_version"]

    @property
    def preset_values(self):
        properties_blacklist = Operator.bl_rna.properties.keys()
        umi_settings = get_umi_settings()
        current_format = umi_settings.umi_file_format_current_settings.lower()
        current_module = getattr(umi_settings.umi_format_import_settings, f"{current_format}_import_module", None)

        assert current_module is not None

        current_module_name = current_module.name.lower()
        from ...format_handler import FormatHandler

        settings = FormatHandler(
            import_format=f"{current_format}", module_name=current_module_name, context=bpy.context
        ).format_settings

        ret = []
        for s in dir(settings):
            if s.startswith("__"):
                continue
            if s in self.skip_prop:
                continue
            if s not in properties_blacklist:
                ret.append(f"umi_settings.{current_format}_{current_module}_import_settings.{s}")

        return ret

    @staticmethod
    def operator_path(baker):
        import os

        folder = f"{baker}_presets"
        return os.path.join("umi", folder)


def panel_func(self, context):
    row = self.layout.row(align=True)
    row.menu(WM_MT_UBKBakerPresets.__name__, text=WM_MT_UBKBakerPresets.bl_label)
    row.operator(AddUBKBakerPreset.bl_idname, text="", icon="ADD")
    row.operator(AddUBKBakerPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (WM_MT_UBKBakerPresets, AddUBKBakerPreset, UMI_PT_format_presets)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
