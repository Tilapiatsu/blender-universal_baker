from __future__ import annotations

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from .proxy import PresetSettingsProxy, get_preset_settings


class UBK_PT_baking_presets_global(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings"
    preset_operator = "script.execute_preset"
    preset_add_operator = "ubk.add_baking_preset_global"


class UBK_PT_baking_presets_override(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings"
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

    remove_name: bpy.props.BoolProperty(
        name="Remove Name",
        default=False,
    )

    name: bpy.props.StringProperty(name="Name", default="")

    def invoke(self, context, event):
        if self.remove_name:
            return self.execute(context)
        else:
            wm = context.window_manager
            return wm.invoke_props_dialog(self, width=320)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")

    def execute(self, context):
        bpy.ops.ubk.add_baking_preset_global(name=self.name, remove_active=self.remove_name)
        bpy.ops.ubk.add_baking_preset_override(name=self.name, remove_active=self.remove_name)

        return {"FINISHED"}


class AddUBKBakingPresetBase(AddPresetBase, Operator):
    bl_idname = "ubk.add_baking_preset_base"
    bl_label = "Add UBK Baking Preset Base"

    preset_defines = [
        "from universal_baker.presets.baking import PresetSettingsProxy",
        "from universal_baker.presets.baking import get_preset_settings",
        "bpy._ubk_preset_settings = PresetSettingsProxy(get_preset_settings(bpy.context, bpy._ubk_preset_target))",
    ]
    preset_property_names = (
        "device",
        "margin",
        "margin_type",
        "use_clear",
    )

    @property
    def preset_values(self):
        return [f"bpy._ubk_preset_settings.{name}" for name in self.preset_property_names]

    def execute(self, context):
        # Resolve the selected source.
        settings = get_preset_settings(context, self.source)

        # AddPresetBase evaluates preset_values with bpy available.
        # Expose the proxy through that namespace.
        proxy_name = "_ubk_preset_settings"

        had_previous = hasattr(bpy, proxy_name)
        previous = getattr(bpy, proxy_name, None)

        setattr(bpy, proxy_name, PresetSettingsProxy(settings))

        try:
            return super().execute(context)

        finally:
            if had_previous:
                setattr(bpy, proxy_name, previous)
            else:
                delattr(bpy, proxy_name)


class AddUBKBakingPresetGlobal(AddUBKBakingPresetBase):
    bl_idname = "ubk.add_baking_preset_global"
    bl_label = "Add UBK Baking Preset Global"
    preset_menu = "WM_MT_UBKBakingPresetsGlobal"

    preset_subdir = "ubk/baking_settings"
    source = "GLOBAL"


class AddUBKBakingPresetOverride(AddUBKBakingPresetBase):
    bl_idname = "ubk.add_baking_preset_override"
    bl_label = "Add UBK Baking Preset Override"
    preset_menu = "WM_MT_UBKBakingPresetsOverride"

    preset_subdir = "ubk/baking_settings"
    source = "OVERRIDE"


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
