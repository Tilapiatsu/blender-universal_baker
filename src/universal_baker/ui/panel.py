from __future__ import annotations

import bpy

from universal_baker.constant import (
    ICON_BAKE,
    ICON_BAKE_GROUP,
    ICON_BAKER,
    ICON_DISPLAY,
    ICON_DISPLAY_ENABLE,
    ICON_INFO,
    ICON_PACKER,
    ICON_PREVIEW,
    ICON_PREVIEW_ENABLE,
    ICON_TARGET_OBJECT,
)

from ..core.controller import BakeController
from ..presets.baking import panel_func_global as draw_baking_preset_global
from ..presets.baking import panel_func_override as draw_baking_preset_override
from ..presets.sampling import panel_func_global as draw_sampling_preset_global
from ..presets.sampling import panel_func_override as draw_sampling_preset_override


# -------------------------------------------------------------------------
# Decorators
# -------------------------------------------------------------------------
#
def bake_group_needed(func):
    def wrapper(self, context):
        project = BakeController.project(context)
        if project is None:
            return

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Bake Group.", icon=ICON_INFO)
            return

        func(self, context)

    return wrapper


def object_needed(func):
    def wrapper(self, context):
        project = BakeController.project(context)
        if project is None:
            return

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Bake Group.", icon=ICON_INFO)

            return

        active_object = BakeController.active_target_object(context)

        if active_object is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Target Object.", icon=ICON_INFO)
            return

        func(self, context)

    return wrapper


def source_needed(func):
    def wrapper(self, context):
        project = BakeController.project(context)
        if project is None:
            return

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Bake Group.", icon=ICON_INFO)

            return

        active_object = BakeController.active_target_object(context)

        if active_object is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Target Object.", icon=ICON_INFO)
            return

        if len(active_object.source_objects) == 0:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a source Object", icon=ICON_INFO)
            return

        func(self, context)

    return wrapper


def baker_needed(func):
    def wrapper(self, context):
        project = BakeController.project(context)
        if project is None:
            return

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Bake Group.", icon=ICON_INFO)

            return

        active_baker = BakeController.active_baker(context)

        if active_baker is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Baker.", icon=ICON_INFO)
            return

        func(self, context)

    return wrapper


def packer_needed(func):
    def wrapper(self, context):
        project = BakeController.project(context)
        if project is None:
            return

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Bake Group.", icon=ICON_INFO)

            return

        active_packer = BakeController.active_packer(context)

        if active_packer is None:
            layout = self.layout
            box = layout.box()
            header = box.row()
            header.label(text="Add a Packer.", icon=ICON_INFO)
            return

        func(self, context)

    return wrapper


def draw_baker_settings(self, layout, context):
    box = layout.box()
    box.use_property_split = True
    box.use_property_decorate = False

    active_object = BakeController.active_target_object(context)
    assert active_object is not None

    active_baker = BakeController.active_baker(context)
    assert active_baker is not None

    box.prop(active_baker, "name")
    layout.prop(active_baker, "override_settings", toggle=1)
    if active_baker.override_settings:
        box.label(text=f"{active_object.target.object.name}_{active_baker.name} settings")
    else:
        box.label(text="Inherited from Global Settings")


# -------------------------------------------------------------------------
# Bake Settings Panel
# -------------------------------------------------------------------------


def draw_baking_settings(layout, settings_bake, active_bake_group=None, draw_all=False, mode="GLOBAL"):
    layout.use_property_split = True
    layout.use_property_decorate = False

    internal_data = BakeController.get_output_node(settings_bake.internal_name)
    if internal_data is None:
        layout.label(text="Add a Target object and a Map first.", icon=ICON_INFO)
    else:
        if mode == "GLOBAL":
            draw_baking_preset_global(layout)
        else:
            draw_baking_preset_override(layout)

        layout.prop(settings_bake, "device")
        if draw_all or active_bake_group is not None and active_bake_group.bake_target == "IMAGE_TEXTURES":
            layout.prop(settings_bake, "margin")
            layout.prop(settings_bake, "margin_type")
            layout.prop(settings_bake, "use_clear")


# -------------------------------------------------------------------------
# Sampling Settings Panel
# -------------------------------------------------------------------------


def draw_sampling_settings(layout, settings_bake, active_bake_group=None, draw_all=False, mode: str = "GLOBAL"):
    layout.use_property_split = True
    layout.use_property_decorate = False

    internal_data = BakeController.get_output_node(settings_bake.internal_name)
    if internal_data is None:
        layout.label(text="Add a Target object and a Map first.", icon=ICON_INFO)
    else:
        if mode == "GLOBAL":
            draw_sampling_preset_global(layout)
        else:
            draw_sampling_preset_override(layout)

        layout.prop(settings_bake, "adaptive_sampling")
        if settings_bake.adaptive_sampling:
            layout.prop(settings_bake, "noise_threshold")
            layout.prop(settings_bake, "min_samples")
            layout.prop(settings_bake, "max_samples")
        else:
            layout.prop(settings_bake, "samples")

        # layout.prop(settings_bake, "denoise")
        # if settings_bake.denoise:
        #     layout.prop(settings_bake, "denoise_use_gpu")
        #


def draw_bake_group_settings(layout, active_bake_group):
    box = layout.box()
    box.use_property_split = True
    box.use_property_decorate = False

    box.prop(active_bake_group, "bake_target")

    if active_bake_group.bake_target == "IMAGE_TEXTURES":
        box.separator()
        box.prop(active_bake_group, "detect_udim", toggle=1)
    else:
        box.separator()
        box.label(text="Color Attribute", icon="GROUP_VCOL")
        box.prop(active_bake_group, "color_attribute_name_template")
        box.prop(active_bake_group, "color_attribute_type")
        box.prop(active_bake_group, "color_attribute_domain")
        box.separator()
        box.prop(active_bake_group, "create_color_attribute")
        row = box.row()
        row.enabled = active_bake_group.create_color_attribute
        row.prop(active_bake_group, "replace_incompatible_color_attribute")


# -------------------------------------------------------------------------
# Main Panel
# -------------------------------------------------------------------------


class UBK_PT_MainPanel:
    """Main Universal Baker panel."""

    bl_label = "Universal Baker"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Universal Baker"


class UBK_PT_UniversalBakerPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_UniversalBakerPanel"
    bl_label = "Universal Baker"

    def draw(self, context):
        layout = self.layout
        project = BakeController.project(context)
        if project is None:
            return

        box = self.layout.box()
        box.label(text="Bake Groups", icon=ICON_BAKE_GROUP)
        box.template_list(
            "UBK_UL_BakeGroupList", "", project, "bake_groups", project, "active_bake_group_index", rows=2
        )
        row = box.row(align=True)
        row.operator("ubk.add_bake_group", text="+ Add group", icon=ICON_BAKE_GROUP)
        row.operator("ubk.remove_bake_group", text="", icon="REMOVE")

        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            return

        layout.separator()
        header, bake_group_settings = layout.panel("UBK_PT_bake_group_panel", default_closed=True)
        header.label(text=f"{active_bake_group.name} Group Settings", icon="OUTLINER")

        if bake_group_settings:
            draw_bake_group_settings(bake_group_settings, active_bake_group)

        layout.separator()
        row = layout.row(align=True)
        row.scale_y = 1.5
        row.prop(project, "tab", expand=True)


class UBK_PT_BakeGroupPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_BakeGroupPanel"
    bl_label = ""
    bl_parent_id = "UBK_PT_UniversalBakerPanel"

    @classmethod
    def poll(cls, context) -> bool:
        project = BakeController.project(context)
        if project is None:
            return False

        return project.tab in ["OBJECTS", "BAKERS", "PACKERS"]

    def draw(self, context):
        layout = self.layout
        project = BakeController.project(context)

        self.draw_bake_groups(context, project)

    def draw_header(self, context):
        layout = self.layout
        layout.label(text="Bake Groups", icon="OUTLINER")

    def draw_bake_groups(self, context, project):
        box = self.layout.box()
        box.template_list(
            "UBK_UL_BakeGroupList", "", project, "bake_groups", project, "active_bake_group_index", rows=2
        )
        row = box.row(align=True)
        row.operator("ubk.add_bake_group", text="Add group", icon="ADD")
        row.operator("ubk.remove_bake_group", text="", icon="REMOVE")


class UBK_PT_TargetObjectPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_TargetObjectPanel"
    bl_label = ""
    bl_parent_id = "UBK_PT_UniversalBakerPanel"

    @classmethod
    def poll(cls, context) -> bool:
        project = BakeController.project(context)
        if project is None:
            return False

        return project.tab in ["OBJECTS"] and len(project.bake_groups) > 0

    def draw(self, context):
        layout = self.layout
        project = BakeController.project(context)

        self.draw_objects(context)

    def draw_header(self, context):
        layout = self.layout
        layout.label(text="Target Objects", icon=ICON_TARGET_OBJECT)

    @bake_group_needed
    def draw_objects(self, context):
        box = self.layout.box()
        active_bake_group = BakeController.active_bake_group(context)

        if active_bake_group is None:
            return

        box.template_list(
            "UBK_UL_TargetObjectList",
            "",
            active_bake_group,
            "target_objects",
            active_bake_group,
            "active_target_object_index",
            rows=2,
        )
        row = box.row(align=True)
        row.operator("ubk.add_target_object", text="+ Add Selected Targets", icon=ICON_TARGET_OBJECT)
        row.operator("ubk.remove_target_object", text="", icon="REMOVE")


class UBK_PT_BakerPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_BakerPanel"
    bl_label = ""
    bl_parent_id = "UBK_PT_UniversalBakerPanel"

    @classmethod
    def poll(cls, context) -> bool:
        project = BakeController.project(context)
        if project is None:
            return False

        return project.tab in ["BAKERS"] and len(project.bake_groups) > 0

    def draw_header(self, context):
        layout = self.layout
        layout.label(text="Bakers", icon=ICON_BAKER)

    def draw(self, context):
        self.draw_bakers(context)

    @bake_group_needed
    def draw_bakers(self, context):
        box = self.layout.box()
        active_bake_group = BakeController.active_bake_group(context)

        assert active_bake_group is not None

        box.template_list(
            "UBK_UL_BakerList",
            "",
            active_bake_group,
            "bakers",
            active_bake_group,
            "active_baker_index",
            rows=2,
        )

        row = box.row(align=True)
        row.menu("UBK_MT_BakerAddMenu", icon=ICON_BAKER)
        row.operator("ubk.remove_baker", text="", icon="REMOVE")

        if len(active_bake_group.bakers) > 0:
            box = self.layout.box()
            project = BakeController.project(context)
            baker = BakeController.active_baker(context)
            if baker is None:
                return

            row = box.row(align=True)
            row.scale_y = 1.5

            column = row.column(align=True)
            column.prop(
                project.visualization,
                "enabled_preview",
                text=f"Preview {baker.name}" if baker.previewable else "This Baker Cannot Be previewed",
                toggle=1,
                icon=ICON_PREVIEW_ENABLE if project.visualization.enabled_preview else ICON_PREVIEW,
            )
            if not baker.previewable:
                column.enabled = False

            if project.visualization.cage_edit or project.visualization.skew_edit:
                row.enabled = False

            column = row.column(align=True)
            column.prop(
                project.visualization,
                "enabled_display",
                text=f"Display {baker.accumulated_image.name}" if baker.accumulated_image is not None else "Display",
                toggle=1,
                icon=ICON_DISPLAY_ENABLE if project.visualization.enabled_display else ICON_DISPLAY,
            )
            if active_bake_group.bake_target == "IMAGE_TEXTURES" and not baker.has_image:
                column.enabled = False

            column = box.column(align=True)
            column.scale_y = 1.5
            column.operator(
                "ubk.bake_group", icon=ICON_BAKE, text="Bake Selected Bakers"
            ).index = project.active_bake_group_index


class UBK_PT_ProcessPanel(UBK_PT_MainPanel, bpy.types.Panel):
    bl_idname = "UBK_PT_ProcessPanel"
    bl_label = ""
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Universal Baker"

    def draw_header(self, context):
        layout = self.layout
        layout.label(text="Process", icon="SETTINGS")

    @bake_group_needed
    def draw(self, context):
        layout = self.layout
        project = BakeController.project(context)
        if project is None:
            return

        # col = layout.column()
        # col.prop(project, "use_maskers", toggle=True)

        col = layout.column()
        col.scale_y = 1.6
        col.operator("ubk.bake_all", icon=ICON_BAKE, text="Bake All")
        col.operator("ubk.pack_all", icon=ICON_PACKER)
        col.operator("ubk.bake_and_pack_all", icon="LONGDISPLAY")


classes = (
    UBK_PT_UniversalBakerPanel,
    # UBK_PT_BakeGroupPanel,
    UBK_PT_TargetObjectPanel,
    UBK_PT_BakerPanel,
    UBK_PT_ProcessPanel,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
