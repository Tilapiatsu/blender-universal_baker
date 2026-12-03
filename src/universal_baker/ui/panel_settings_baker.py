from __future__ import annotations

from collections.abc import Callable

import bpy

from ..constant import ICON_BAKER
from ..core.controller import BakeController
from ..core.registry_definition import registry_definition
from ..parameters_definition.baker_settings import UBK_BakerSettings
from ..presets.baker import UBK_PT_baker_presets
from ..presets.baking import UBK_PT_baking_presets_override
from ..presets.output import UBK_PT_output_presets_override
from ..presets.sampling import UBK_PT_sampling_presets_override
from ..properties.baker import UBK_Baker
from ..ui.baker_settings_ui import BakerSettingsUI
from .panel import (
    UBK_PT_MainPanel,
    baker_needed,
    draw_baking_settings,
    draw_sampling_settings,
)
from .panel_settings_output import (
    draw_output_settings,
)


def draw_map_settings(self, context, draw: Callable):
    project = BakeController.project(context)
    if project is None:
        return

    active_baker = BakeController.active_baker(context)
    if active_baker is None:
        return

    active_bake_group = BakeController.active_bake_group(context)

    layout = self.layout

    if active_baker.override_settings:
        settings_bake = active_baker.settings
    else:
        settings_bake = project.settings_bake
        layout.enabled = False

    draw(layout, settings_bake, active_bake_group, mode="OVERRIDE")


# -------------------------------------------------------------------------
# Main Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_BakerSettingsPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_settings_baker_panel"
    bl_label = ""
    bl_parent_id = "UBK_PT_BakerPanel"

    @classmethod
    def poll(cls, context):
        return BakeController.active_baker(context) is not None

    def draw_header(self, context):
        layout = self.layout
        active_baker = BakeController.active_baker(context)
        if active_baker is None:
            layout.label(text="Baker Settings", icon=ICON_BAKER)
            return

        layout.label(text=f"{active_baker.name} Baker Settings", icon=ICON_BAKER)

    def draw_header_preset(self, _context):
        UBK_PT_baker_presets.draw_panel_header(self.layout)

    @baker_needed
    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.use_property_split = True
        box.use_property_decorate = False

        active_bake_group = BakeController.active_bake_group(context)
        if active_bake_group is None:
            return

        active_baker = BakeController.active_baker(context)
        if active_baker is None:
            return

        baker_settings = active_baker.baker_settings
        if baker_settings is not None:
            self.draw_baker_settings(context, box, active_baker, baker_settings)

        box = layout.box()
        box.prop(
            active_baker,
            "override_settings",
            toggle=1,
            icon="DECORATE_UNLOCKED" if active_baker.override_settings else "DECORATE_LOCKED",
        )

        if active_baker.override_settings:
            box.label(text=f"{active_baker.name} settings")
        else:
            box.label(text="Inherited from Global Settings")

    def draw_baker_settings(self, context, layout, baker: UBK_Baker, baker_settings: UBK_BakerSettings):
        definition = registry_definition.get(baker.baker)
        if definition is None:
            layout.label(text=f"Definition for {baker.baker} not found")
            return

        BakerSettingsUI.draw(
            layout,
            definition,
            baker.baker_settings,
        )
        # BakerParameterUI.draw(layout, definition, custom_baker)


# -------------------------------------------------------------------------
# Output Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_BakerSettingsOutputPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_settings_baker_panel"
    bl_label = "Output"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, _context):
        UBK_PT_output_presets_override.draw_panel_header(self.layout)

    @classmethod
    def poll(cls, context):
        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            return False

        return active_bake_group.bake_target == "IMAGE_TEXTURES"

    # def draw_header_preset(self, _context):
    #     UBK_PT_output_presets_override.draw_panel_header(self.layout)

    def draw(self, context):
        draw_map_settings(self, context, draw_output_settings)


# -------------------------------------------------------------------------
# Bake Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_BakerSettingsBakingPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_settings_baker_panel"
    bl_label = "Baking"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, _context):
        UBK_PT_baking_presets_override.draw_panel_header(self.layout)

    def draw(self, context):
        draw_map_settings(self, context, draw_baking_settings)


# -------------------------------------------------------------------------
# Sampling Settings Panel
# -------------------------------------------------------------------------


class UBK_PT_BakerSettingsSamplingPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_parent_id = "UBK_PT_settings_baker_panel"
    bl_label = "Sampling"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, _context):
        UBK_PT_sampling_presets_override.draw_panel_header(self.layout)

    def draw(self, context):
        draw_map_settings(self, context, draw_sampling_settings)


classes = (
    UBK_PT_BakerSettingsPanel,
    UBK_PT_BakerSettingsBakingPanel,
    UBK_PT_BakerSettingsSamplingPanel,
    UBK_PT_BakerSettingsOutputPanel,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
