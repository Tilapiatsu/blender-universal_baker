from __future__ import annotations

from typing import TYPE_CHECKING

from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from bpy.types import PropertyGroup

from .settings_base import get_colorspace_items


class UBK_Output(PropertyGroup):
    # -------------------------------------------------------------------------
    # Image
    # -------------------------------------------------------------------------

    width: IntProperty(
        name="Width",
        default=256,
        min=1,
        subtype="PIXEL",
    )

    height: IntProperty(
        name="Height",
        default=256,
        min=1,
        subtype="PIXEL",
    )

    # -------------------------------------------------------------------------
    # Color
    # -------------------------------------------------------------------------

    override_colorspace: BoolProperty(
        name="Override Colorspace",
        default=False,
    )

    colorspace: EnumProperty(
        name="Colorspace",
        items=get_colorspace_items,
    )

    # -------------------------------------------------------------------------
    # Path
    # -------------------------------------------------------------------------

    export_file: BoolProperty(name="Export File", default=True)
    if TYPE_CHECKING:  # keeps IDE typing, no runtime effect
        output_path: str
        filename_template: str


classes = (UBK_Output,)


def register():
    from bpy.utils import register_class

    from ..output.output_description import filename_description, output_path_description

    # NOTE: Adding dynamic description to the output tokens and transforms

    UBK_Output.__annotations__["output_path"] = StringProperty(
        name="Output Path",
        default="//baking",
        subtype="FILE_PATH",
        description=output_path_description(),
    )
    UBK_Output.__annotations__["filename_template"] = StringProperty(
        name="Filename",
        default="{bake_group}_{image_name}",
        description=filename_description(),
    )
    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
