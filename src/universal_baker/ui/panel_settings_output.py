from __future__ import annotations

from collections.abc import Callable

import bpy

from ..constant import ICON_INFO
from ..core.controller import BakeController
from ..presets.baking import UBK_PT_baking_presets_global
from ..presets.output import UBK_PT_output_presets_global
from ..presets.sampling import UBK_PT_sampling_presets_global
from .panel import (
    UBK_PT_MainPanel,
    draw_baking_settings,
    draw_sampling_settings,
)

# -------------------------------------------------------------------------
# Draw Settings Functions
# -------------------------------------------------------------------------


def draw_global_output_settings(self, context, draw: Callable):
    project = BakeController.project(context)
    if project is None:
        return

    layout = self.layout

    settings_bake = project.settings_bake

    draw(layout, settings_bake, draw_all=True, mode="GLOBAL")


# -------------------------------------------------------------------------
# Output Settings Panel
# -------------------------------------------------------------------------


def draw_output_settings(layout, settings, active_bake_group=None, draw_all=False, mode: str = "GLOBAL"):
    layout.use_property_split = True
    layout.use_property_decorate = False
    internal_data = BakeController.get_output_node(
        settings.internal_name if settings.internal_name == "Default" else settings.uuid
    )
    if internal_data is None:
        layout.label(text="Add a Target object and a Map first.", icon=ICON_INFO)
    else:
        layout.label(text="Output")
        layout.prop(settings.output_settings, "width")
        layout.prop(settings.output_settings, "height")
        layout.template_image_settings(internal_data.format, color_management=False)
        layout.separator()

        col = layout.row(align=True)
        row = col.row(align=True)
        row.prop(settings.output_settings, "colorspace")
        if not settings.output_settings.override_colorspace:
            row.enabled = False
        col.prop(
            settings.output_settings,
            "override_colorspace",
            toggle=1,
            text="",
            icon="DECORATE_UNLOCKED" if settings.output_settings.override_colorspace else "DECORATE_LOCKED",
        )

        layout.separator()
        layout.label(text="Export")
        # layout.prop(settings.output_settings, "export_file", toggle=1)
        col = layout.column(align=True)
        if not settings.output_settings.export_file:
            col.enabled = False
        col.prop(settings.output_settings, "output_path")
        col.prop(settings.output_settings, "filename_template")


# -------------------------------------------------------------------------
# Global Main Settings Panel
# -------------------------------------------------------------------------


class UBK_UL_GlobalSettingsPanel:
    """Global Bake Settings panel."""

    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Universal Baker"


class UBK_PT_GlobalBakerSettingsPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_global_settings_baker_panel"
    bl_parent_id = "UBK_PT_UniversalBakerPanel"
    bl_label = ""
    bl_category = "Universal Baker"

    @classmethod
    def poll(cls, context) -> bool:
        project = BakeController.project(context)
        if project is None:
            return False

        return project.tab in ["SETTINGS"]

    def draw_header(self, context):
        layout = self.layout
        layout.label(text="Global Settings", icon="MODIFIER")

    def draw(self, context):
        layout = self.layout

        box = layout.box()
        header = box.row()
        header.label_multiline(
            text="Bakers and Packers inherits Gobal Settings by default, and can be overriden case by case.",
            icon=ICON_INFO,
        )


# -------------------------------------------------------------------------
# Output Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_GlobalBakerSettingsOutputPanel(UBK_UL_GlobalSettingsPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_global_settings_baker_panel"
    bl_label = "Output"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, context):
        UBK_PT_output_presets_global.draw_panel_header(self.layout)

    def draw(self, context):
        draw_global_output_settings(self, context, draw_output_settings)


# -------------------------------------------------------------------------
# Bake Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_GlobalBakerSettingsBakingPanel(UBK_UL_GlobalSettingsPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_global_settings_baker_panel"
    bl_label = "Baking"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, context):
        UBK_PT_baking_presets_global.draw_panel_header(self.layout)

    def draw(self, context):
        draw_global_output_settings(self, context, draw_baking_settings)


# -------------------------------------------------------------------------
# Sampling Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_GlobalBakerSettingsSamplingPanel(UBK_UL_GlobalSettingsPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_global_settings_baker_panel"
    bl_label = "Sampling"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, context):
        UBK_PT_sampling_presets_global.draw_panel_header(self.layout)

    def draw(self, context):
        draw_global_output_settings(self, context, draw_sampling_settings)


classes = (
    UBK_PT_GlobalBakerSettingsPanel,
    UBK_PT_GlobalBakerSettingsBakingPanel,
    UBK_PT_GlobalBakerSettingsSamplingPanel,
    UBK_PT_GlobalBakerSettingsOutputPanel,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
