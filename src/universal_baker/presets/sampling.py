from __future__ import annotations

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from .proxy import PRESET_DEFINES


class UBK_PT_sampling_presets_global(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/sampling_settings"
    preset_operator = "ubk.execute_sampling_preset_global"
    preset_add_operator = "ubk.add_sampling_preset"


class UBK_PT_sampling_presets_override(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/sampling_settings"
    preset_operator = "ubk.execute_sampling_preset_override"
    preset_add_operator = "ubk.add_sampling_preset"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKSamplingPresetsGlobal(Menu):
    bl_label = "Sampling Presets"
    preset_operator = "ubk.execute_sampling_preset_global"
    draw = Menu.draw_preset
    preset_subdir = "ubk/sampling_settings"


class WM_MT_UBKSamplingPresetsOverride(Menu):
    bl_label = "Sampling Presets"
    preset_operator = "ubk.execute_sampling_preset_override"
    draw = Menu.draw_preset
    preset_subdir = "ubk/sampling_settings"


class AddUBKSamplingPreset(AddPresetBase, Operator):
    bl_idname = "ubk.add_sampling_preset"
    bl_label = "Add Sampling Preset"
    preset_menu = "WM_MT_UBKSamplingPresetsGlobal"

    preset_subdir = "ubk/sampling_settings"

    # Properties included in the preset.
    preset_property_names = (
        "adaptive_sampling",
        "noise_threshold",
        "min_samples",
        "max_samples",
        "samples",
    )

    # This code is written at the beginning of each generated preset.
    preset_defines = PRESET_DEFINES
    source: bpy.props.EnumProperty(
        name="Save Settings From",
        items=[
            (
                "GLOBAL",
                "Global Settings",
                "Read values from global bake settings",
            ),
            (
                "OVERRIDE",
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
        target_name = "_ubk_preset_target"

        had_previous = hasattr(bpy, target_name)
        previous = getattr(bpy, target_name, None)

        # During saving, use the selected source.
        # During loading, this is injected by the application operator.
        setattr(bpy, target_name, self.source)

        try:
            return super().execute(context)

        finally:
            if had_previous:
                setattr(bpy, target_name, previous)
            else:
                delattr(bpy, target_name)


# ------------------------------------------------------------------------
# Apply preset
# ------------------------------------------------------------------------


class UBK_OT_execute_sampling_preset_base:
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    menu_idname: bpy.props.StringProperty()

    target = "GLOBAL"
    preset_menu_idname = ""

    def execute(self, context):
        target_name = "_ubk_preset_target"

        had_previous = hasattr(bpy, target_name)
        previous = getattr(bpy, target_name, None)

        setattr(bpy, target_name, self.target)

        try:
            return bpy.ops.script.execute_preset(
                filepath=self.filepath,
                menu_idname=self.preset_menu_idname,
            )

        finally:
            if had_previous:
                setattr(bpy, target_name, previous)
            else:
                delattr(bpy, target_name)


class UBK_OT_execute_sampling_preset_global(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_sampling_preset_global"
    bl_label = "Apply Sampling Preset"

    target = "GLOBAL"
    preset_menu_idname = "WM_MT_UBKSamplingPresetsGlobal"


class UBK_OT_execute_sampling_preset_override(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_sampling_preset_override"
    bl_label = "Apply Sampling Preset"

    target = "OVERRIDE"
    preset_menu_idname = "WM_MT_UBKSamplingPresetsOverride"


class AddUBKSamplingPresetGlobal(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.add_sampling_preset_global"
    bl_label = "Add UBK Sampling Preset Global"
    preset_menu = "WM_MT_UBKSamplingPresetsGlobal"

    preset_subdir = "ubk/sampling_settings"
    target = "GLOBAL"


class AddUBKSamplingPresetOverride(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.add_sampling_preset_override"
    bl_label = "Add UBK Sampling Preset Override"
    preset_menu = "WM_MT_UBKSamplingPresetsOverride"

    preset_subdir = "ubk/sampling_settings"
    target = "OVERRIDE"


def panel_func_global(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKSamplingPresetsGlobal.__name__, text=WM_MT_UBKSamplingPresetsGlobal.bl_label)
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


def panel_func_override(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKSamplingPresetsOverride.__name__, text=WM_MT_UBKSamplingPresetsOverride.bl_label)
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (
    UBK_OT_execute_sampling_preset_global,
    UBK_OT_execute_sampling_preset_override,
    WM_MT_UBKSamplingPresetsGlobal,
    WM_MT_UBKSamplingPresetsOverride,
    AddUBKSamplingPreset,
    AddUBKSamplingPresetGlobal,
    AddUBKSamplingPresetOverride,
    UBK_PT_sampling_presets_global,
    UBK_PT_sampling_presets_override,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
