from __future__ import annotations

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from .proxy import PresetSettingsProxy, get_preset_settings


class UBK_PT_baking_presets_global(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings"
    preset_operator = "ubk.execute_baking_preset_global"
    preset_add_operator = "ubk.add_baking_preset"


class UBK_PT_baking_presets_override(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/baking_settings"
    preset_operator = "ubk.execute_baking_preset_override"
    preset_add_operator = "ubk.add_baking_preset"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKBakingPresetsGlobal(Menu):
    bl_label = "Baking Presets"
    preset_operator = "ubk.execute_baking_preset_global"
    draw = Menu.draw_preset
    preset_subdir = "ubk/baking_settings"


class WM_MT_UBKBakingPresetsOverride(Menu):
    bl_label = "Baking Presets"
    preset_operator = "ubk.execute_baking_preset_override"
    draw = Menu.draw_preset
    preset_subdir = "ubk/baking_settings"


class AddUBKBakingPreset(AddPresetBase, Operator):
    bl_idname = "ubk.add_baking_preset"
    bl_label = "Add Baking Preset"
    preset_menu = "WM_MT_UBKBakingPresetsGlobal"

    preset_subdir = "ubk/baking_settings"

    # Properties included in the preset.
    preset_property_names = (
        "device",
        "margin",
        "margin_type",
        "use_clear",
    )

    # This code is written at the beginning of each generated preset.
    preset_defines = [
        "from universal_baker.presets.proxy import PresetSettingsProxy",
        "from universal_baker.presets.proxy import get_preset_settings",
        "bpy._ubk_preset_settings = PresetSettingsProxy(get_preset_settings(bpy.context, bpy._ubk_preset_target))",
    ]

    source: bpy.props.EnumProperty(
        name="Save Settings From",
        items=[
            (
                "GLOBAL",
                "Global Settings",
                "Read values from global bake settings",
            ),
            (
                "ACTIVE_BAKER",
                "Active Baker",
                "Read values from the active baker",
            ),
        ],
        default="GLOBAL",
        options={"SKIP_SAVE"},
    )

    @property
    def preset_values(self):
        return [f"bpy._ubk_preset_settings.{name}" for name in self.preset_property_names]

    def draw(self, context):
        self.layout.prop(self, "source")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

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


# ------------------------------------------------------------------------
# Apply preset
# ------------------------------------------------------------------------


class UBK_OT_execute_baking_preset_base:
    """Shared implementation for the two preset application operators."""

    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    menu_idname: bpy.props.StringProperty()

    target = "GLOBAL"

    def execute(self, context):
        target_name = "_ubk_preset_target"

        had_previous = hasattr(bpy, target_name)
        previous = getattr(bpy, target_name, None)

        setattr(bpy, target_name, self.target)

        try:
            return bpy.ops.script.execute_preset(
                filepath=self.filepath,
                menu_idname=self.menu_idname,
            )

        finally:
            if had_previous:
                setattr(bpy, target_name, previous)
            else:
                delattr(bpy, target_name)


class AddUBKBakingPresetGlobal(
    UBK_OT_execute_baking_preset_base,
    Operator,
):
    bl_idname = "ubk.add_baking_preset_global"
    bl_label = "Add UBK Baking Preset Global"
    preset_menu = "WM_MT_UBKBakingPresetsGlobal"

    preset_subdir = "ubk/baking_settings"
    target = "GLOBAL"


class AddUBKBakingPresetOverride(
    UBK_OT_execute_baking_preset_base,
    Operator,
):
    bl_idname = "ubk.add_baking_preset_override"
    bl_label = "Add UBK Baking Preset Override"
    preset_menu = "WM_MT_UBKBakingPresetsOverride"

    preset_subdir = "ubk/baking_settings"
    target = "OVERRIDE"


class UBK_OT_execute_baking_preset_global(
    UBK_OT_execute_baking_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_baking_preset_global"
    bl_label = "Apply Baking Preset"

    target = "GLOBAL"


class UBK_OT_execute_baking_preset_override(
    UBK_OT_execute_baking_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_baking_preset_override"
    bl_label = "Apply Baking Preset"

    target = "OVERRIDE"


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
    UBK_OT_execute_baking_preset_global,
    UBK_OT_execute_baking_preset_override,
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
