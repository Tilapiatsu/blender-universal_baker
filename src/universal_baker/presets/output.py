from __future__ import annotations

from dataclasses import dataclass

import bpy
from bl_operators.presets import AddPresetBase
from bl_ui.utils import PresetPanel
from bpy.types import Menu, Operator, Panel


@dataclass(slots=True)
class OutputPreset:
    uuid: str
    node: bpy.types.CompositorNodeOutputFile

    def __init__(self, uuid: str, node: bpy.types.CompositorNodeOutputFile) -> None:
        self.uuid = uuid
        self.node = node
        node.name = uuid
        node.label = uuid
        node.format.media_type = "IMAGE"

    @property
    def format(self) -> bpy.types.ImageFormatSettings:
        return self.node.format


class UBK_PT_output_presets_base(PresetPanel, Panel):
    bl_label = "UBK Presets"
    preset_subdir = "ubk/output_settings"
    preset_add_operator = "ubk.add_output_preset"


class UBK_PT_output_presets_global(UBK_PT_output_presets_base):
    preset_operator = "ubk.execute_output_preset_global"


class UBK_PT_output_presets_baker(UBK_PT_output_presets_base):
    preset_operator = "ubk.execute_output_preset_baker"


class UBK_PT_output_presets_packer(UBK_PT_output_presets_base):
    preset_operator = "ubk.execute_output_preset_packer"


#  From https://sinestesia.co/blog/tutorials/using-blenders-presets-in-python/
class WM_MT_UBKOutputPresetsBase(Menu):
    bl_label = "Output Presets"
    draw = Menu.draw_preset
    preset_subdir = "ubk/output_settings"


class WM_MT_UBKOutputPresetsGlobal(WM_MT_UBKOutputPresetsBase):
    preset_operator = "ubk.execute_output_preset_global"


class WM_MT_UBKOutputPresetsBaker(WM_MT_UBKOutputPresetsBase):
    preset_operator = "ubk.execute_output_preset_baker"


class WM_MT_UBKOutputPresetsPacker(WM_MT_UBKOutputPresetsBase):
    preset_operator = "ubk.execute_output_preset_packer"


class AddUBKOutputPreset(AddPresetBase, Operator):
    bl_idname = "ubk.add_output_preset"
    bl_label = "Add Output Preset"
    preset_menu = "WM_MT_UBKOutputPresetsGlobal"

    preset_subdir = "ubk/output_settings"

    # Properties included in the preset.
    preset_property_names = (
        "output_settings.width",
        "output_settings.height",
        "output_settings.override_colorspace",
        "output_settings.colorspace",
        "output_settings.output_path",
        "output_settings.filename_template",
    )

    # TODO: Need to normalize the format settings declaration across the entire addon to simplify maintainance. Also declared in
    # properties/artifact.py
    # factories/output_preset.py
    # runtime/settings_image.py
    preset_node_property_names = (
        "file_format",
        "color_mode",
        "color_depth",
        "compression",
        "quality",
        "exr_codec",
        "use_cineon_log",
        "jpeg2k_codec",
        "use_jpeg2k_cinema_preset",
        "use_jpeg2k_cinema_48",
        "use_jpeg2k_ycc",
        "tiff_codec",
    )

    # This code is written at the beginning of each generated preset.
    preset_defines = [
        "from universal_baker.presets.proxy import PresetSettingsProxy",
        "from universal_baker.presets.proxy import get_preset_settings",
        "from universal_baker.presets.proxy import get_preset_format_settings",
        "bpy._ubk_preset_settings = PresetSettingsProxy(get_preset_settings(bpy.context, bpy._ubk_preset_target))",
        "bpy._ubk_preset_node_settings = PresetSettingsProxy(get_preset_format_settings(bpy.context, bpy._ubk_preset_target))",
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
        return [f"bpy._ubk_preset_node_settings.{name}" for name in self.preset_node_property_names] + [
            f"bpy._ubk_preset_settings.{name}" for name in self.preset_property_names
        ]

    def draw(self, context):
        self.layout.prop(self, "source")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        target_name = "_ubk_preset_target"
        target_node_name = "_ubk_preset_node_target"

        had_previous = hasattr(bpy, target_name)
        previous = getattr(bpy, target_name, None)

        had_previous_node = hasattr(bpy, target_node_name)
        previous_node = getattr(bpy, target_node_name, None)

        # During saving, use the selected source.
        # During loading, this is injected by the application operator.
        setattr(bpy, target_name, self.source)
        setattr(bpy, target_node_name, self.source)

        try:
            return super().execute(context)

        finally:
            if had_previous:
                setattr(bpy, target_name, previous)
            else:
                delattr(bpy, target_name)

            if had_previous_node:
                setattr(bpy, target_node_name, previous_node)
            else:
                delattr(bpy, target_node_name)


# ------------------------------------------------------------------------
# Apply preset
# ------------------------------------------------------------------------


class UBK_OT_execute_output_preset_base:
    bl_label = "Apply Output Preset"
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


class UBK_OT_execute_output_preset_global(
    UBK_OT_execute_output_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_output_preset_global"
    target = "GLOBAL"
    preset_menu_idname = "WM_MT_UBKOutputPresetsGlobal"


class UBK_OT_execute_output_preset_baker(
    UBK_OT_execute_output_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_output_preset_baker"
    target = "BAKER"
    preset_menu_idname = "WM_MT_UBKOutputPresetsBaker"


class UBK_OT_execute_output_preset_packer(
    UBK_OT_execute_output_preset_base,
    Operator,
):
    bl_idname = "ubk.execute_output_preset_packer"
    target = "PACKER"
    preset_menu_idname = "WM_MT_UBKOutputPresetsPacker"


class AddUBKOutputPresetBase(
    UBK_OT_execute_output_preset_base,
    Operator,
):
    preset_subdir = "ubk/output_settings"


class AddUBKOutputPresetGlobal(AddUBKOutputPresetBase):
    bl_idname = "ubk.add_output_preset_global"
    bl_label = "Add UBK Output Preset Global"
    preset_menu = "WM_MT_UBKOutputPresetsGlobal"
    target = "GLOBAL"


class AddUBKOutputPresetBaker(AddUBKOutputPresetBase):
    bl_idname = "ubk.add_output_preset_override"
    bl_label = "Add UBK Output Preset Baker"
    preset_menu = "WM_MT_UBKOutputPresetsBaker"
    target = "BAKER"


class AddUBKOutputPresetPacker(AddUBKOutputPresetBase):
    bl_idname = "ubk.add_output_preset_override"
    bl_label = "Add UBK Output Preset Packer"
    preset_menu = "WM_MT_UBKOutputPresetsPacker"
    target = "PACKER"


def panel_func_global(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKOutputPresetsGlobal.__name__, text=WM_MT_UBKOutputPresetsGlobal.bl_label)
    row.operator(AddUBKOutputPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKOutputPreset.bl_idname, text="", icon="REMOVE").remove_active = True


def panel_func_override(layout):
    row = layout.row(align=True)
    row.menu(WM_MT_UBKOutputPresetsBaker.__name__, text=WM_MT_UBKOutputPresetsBaker.bl_label)
    row.operator(AddUBKOutputPreset.bl_idname, text="", icon="ADD").remove_active = False
    row.operator(AddUBKOutputPreset.bl_idname, text="", icon="REMOVE").remove_active = True


classes = (
    UBK_OT_execute_output_preset_global,
    UBK_OT_execute_output_preset_baker,
    UBK_OT_execute_output_preset_packer,
    WM_MT_UBKOutputPresetsGlobal,
    WM_MT_UBKOutputPresetsBaker,
    WM_MT_UBKOutputPresetsPacker,
    AddUBKOutputPreset,
    AddUBKOutputPresetGlobal,
    AddUBKOutputPresetBaker,
    AddUBKOutputPresetPacker,
    UBK_PT_output_presets_global,
    UBK_PT_output_presets_baker,
    UBK_PT_output_presets_packer,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
