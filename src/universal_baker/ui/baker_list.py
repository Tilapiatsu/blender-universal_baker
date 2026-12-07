from __future__ import annotations

import bpy

from ..constant import ICON_BAKE, ICON_BAKER
from ..core.controller import BakeController
from ..core.registry_baker import registry_baker
from ..runtime.runtime_manager import RuntimeManager


class UBK_UL_BakerList(bpy.types.UIList):
    """UIList displaying the bake maps of the active object."""

    bl_idname = "UBK_UL_BakerList"

    def filter_items(self, context, data, propname):
        items = getattr(data, propname)

        flags = [self.bitflag_filter_item] * len(items)
        order = []

        return flags, order

    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index, flt_flag):
        bake_map = item

        if self.layout_type in {"DEFAULT", "COMPACT"}:
            self.draw_default(layout, context, bake_map, index)

        elif self.layout_type == {"GRID"}:
            layout.alignment = "CENTER"
            layout.label(icon=ICON_BAKER)

    def draw_default(self, layout, context, item, index: int):

        row = layout.row(align=True)

        row.prop(item, "enabled", text="")

        row = layout.row(align=True)

        if not item.enabled:
            row.enabled = False

        baker = None

        if registry_baker.exists(item.baker):
            baker = registry_baker[item.baker]

        if baker:
            runtime = RuntimeManager.current(context)
            pcoll = runtime.image_preview.get(item.accumulated_uuid)
            if pcoll is None:
                row.prop(
                    item,
                    "name",
                    text="",
                    icon=baker.icon,
                    emboss=False,
                )
            else:
                if item.accumulated_image is not None:
                    row.prop(
                        item,
                        "name",
                        text="",
                        icon_value=pcoll[item.accumulated_image.name].icon_id,
                        emboss=False,
                    )

        else:
            row.label(text=item.baker, icon="QUESTION")

        info = row.row()
        info.alignment = "RIGHT"
        info.enabled = False

        if item.override_settings:
            active_bake_group = BakeController.active_bake_group(context)
            if active_bake_group is not None:
                if active_bake_group.bake_target == "IMAGE_TEXTURES":
                    text = f"{item.settings.output_settings.width}×{item.settings.output_settings.height}"
                else:
                    text = "Overriden"

                info.label(text=text, icon="IMAGE_DATA")

        else:
            info.label(text="Global", icon="SETTINGS")

        row = layout.row(align=True)

        bake = row.operator(
            "ubk.bake_map",
            text="",
            icon=ICON_BAKE,
        )

        bake.index = index

    def draw_filter(self, context, layout):
        """Reserved for future filtering."""
        pass


classes = (UBK_UL_BakerList,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
