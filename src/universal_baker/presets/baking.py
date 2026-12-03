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
        "from universal_baker.presets.proxy import PresetSettingsProxy",
        "from universal_baker.presets.proxy import get_preset_targets",
        "ubk_settings = PresetSettingsProxy(targets=get_preset_targets(bpy.context))",
    ]
    preset_property_names = (
        "device",
        "margin",
        "margin_type",
        "use_clear",
    )

    @property
    def preset_values(self):
        return [f"_ubk_preset_settings.{name}" for name in self.preset_property_names]

    def execute(self, context):
        # Removing a preset doesn't need a source settings object.
        if self.remove_active or self.remove_name:
            return super().execute(context)

        source_settings = get_preset_settings(
            context,
            self.source,
        )

        # The expressions in preset_values are evaluated by
        # AddPresetBase in the bl_operators.presets module.
        #
        # Temporarily expose our proxy in that module's globals.
        import bl_operators.presets as blender_presets

        proxy_name = "_ubk_preset_settings"

        proxy = PresetSettingsProxy(
            source=source_settings,
            targets=[],
        )

        previous_proxy = getattr(
            blender_presets,
            proxy_name,
            None,
        )

        had_previous_proxy = hasattr(
            blender_presets,
            proxy_name,
        )

        setattr(blender_presets, proxy_name, proxy)

        try:
            # AddPresetBase writes the native Python preset file.
            return super().execute(context)

        finally:
            if had_previous_proxy:
                setattr(
                    blender_presets,
                    proxy_name,
                    previous_proxy,
                )
            else:
                delattr(blender_presets, proxy_name)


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
