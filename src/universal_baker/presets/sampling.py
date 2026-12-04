from __future__ import annotations

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel

from .proxy import PRESET_DEFINES


class UBK_PT_sampling_presets_base(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/sampling_settings"
    preset_add_operator = "ubk.add_sampling_preset"


class UBK_PT_sampling_presets_global(UBK_PT_sampling_presets_base):
    preset_operator = "ubk.execute_sampling_preset_global"


class UBK_PT_sampling_presets_baker(UBK_PT_sampling_presets_base):
    preset_operator = "ubk.execute_sampling_preset_baker"


class UBK_PT_sampling_presets_packer(UBK_PT_sampling_presets_base):
    preset_operator = "ubk.execute_sampling_preset_packer"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKSamplingPresetsBase(Menu):
    bl_label = "Sampling Presets"
    draw = Menu.draw_preset
    preset_subdir = "ubk/sampling_settings"


class WM_MT_UBKSamplingPresetsGlobal(WM_MT_UBKSamplingPresetsBase):
    preset_operator = "ubk.execute_sampling_preset_global"


class WM_MT_UBKSamplingPresetsBaker(WM_MT_UBKSamplingPresetsBase):
    preset_operator = "ubk.execute_sampling_preset_baker"


class WM_MT_UBKSamplingPresetsPacker(WM_MT_UBKSamplingPresetsBase):
    preset_operator = "ubk.execute_sampling_preset_packer"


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
    bl_label = "Apply Sampling Preset"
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
    target = "GLOBAL"
    preset_menu_idname = "WM_MT_UBKSamplingPresetsGlobal"


class UBK_OT_execute_sampling_preset_baker(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_sampling_preset_baker"
    target = "BAKER"
    preset_menu_idname = "WM_MT_UBKSamplingPresetsBaker"


class UBK_OT_execute_sampling_preset_packer(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_sampling_preset_packer"
    target = "PACKER"
    preset_menu_idname = "WM_MT_UBKSamplingPresetsPacker"


class AddUBKSamplingPresetBase(
    UBK_OT_execute_sampling_preset_base,
    Operator,
):
    preset_subdir = "ubk/sampling_settings"


class AddUBKSamplingPresetGlobal(AddUBKSamplingPresetBase):
    bl_idname = "ubk.add_sampling_preset_global"
    bl_label = "Add UBK Sampling Preset Global"
    preset_menu = "WM_MT_UBKSamplingPresetsGlobal"

    target = "GLOBAL"


class AddUBKSamplingPresetBaker(AddUBKSamplingPresetBase):
    bl_idname = "ubk.add_sampling_preset_baker"
    bl_label = "Add UBK Sampling Preset Baker"
    preset_menu = "WM_MT_UBKSamplingPresetsBaker"

    target = "BAKER"


class AddUBKSamplingPresetPacker(AddUBKSamplingPresetBase):
    bl_idname = "ubk.add_sampling_preset_packer"
    bl_label = "Add UBK Sampling Preset Packer"
    preset_menu = "WM_MT_UBKSamplingPresetsPacker"

    target = "PACKER"


def panel_func_global(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKSamplingPresetsGlobal.__name__, text=WM_MT_UBKSamplingPresetsGlobal.bl_label)
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


def panel_func_override(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKSamplingPresetsBaker.__name__, text=WM_MT_UBKSamplingPresetsBaker.bl_label)
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKSamplingPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (
    UBK_OT_execute_sampling_preset_global,
    UBK_OT_execute_sampling_preset_baker,
    UBK_OT_execute_sampling_preset_packer,
    WM_MT_UBKSamplingPresetsGlobal,
    WM_MT_UBKSamplingPresetsBaker,
    WM_MT_UBKSamplingPresetsPacker,
    AddUBKSamplingPreset,
    AddUBKSamplingPresetGlobal,
    AddUBKSamplingPresetBaker,
    AddUBKSamplingPresetPacker,
    UBK_PT_sampling_presets_global,
    UBK_PT_sampling_presets_baker,
    UBK_PT_sampling_presets_packer,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
