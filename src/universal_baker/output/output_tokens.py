from __future__ import annotations

import bpy

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..properties.baker import UBK_Baker
    from ..properties.packer import UBK_Packer

from ..core.registry_token import registry_token


def get_variables(
    bake_group_name: str,
    baker: UBK_Baker | None,
    packer: UBK_Packer | None,
    image_name: str,
    scene: bpy.types.Scene,
    extension: str,
):
    return {
        "bake_group": bake_group_name,
        "baker": baker,
        "packer": packer,
        "image_name": image_name,
        "scene": scene,
        "extension": extension,
    }


def register():
    registry_token.register(
        "bake_group",
        lambda variables: variables["bake_group"],
        description="{bake_group} : Will be replaced by the name of the current bake group",
    )
    registry_token.register(
        "baker",
        lambda variables: variables["baker"].baker if variables["baker"].baker else "",
        description="{baker} : Will be replaced by the name of the current baker type",
    )
    registry_token.register(
        "packer",
        lambda variables: variables["packer"].name if variables["packer"].name else "",
        description="{packer} : Will be replaced by the name of the current packer",
    )
    registry_token.register(
        "image_name",
        lambda variables: variables["image_name"],
        description="{image_name} : Will be replaced by the name of the current image name defined either in the baker or the packer",
    )
    registry_token.register(
        "scene",
        lambda variables: variables["scene"].name,
        description="{scene} : Will be replaced by the name of the current scene",
    )
    registry_token.register(
        "blend",
        lambda variables: bpy.path.basename(bpy.data.filepath).split(".")[0],
        description="{blend} : Will be replaced by the name of the current blend file",
    )
    registry_token.register(
        "extension",
        lambda variables: variables["extension"],
        description="{extention} : Will be replaced by the name of the current file extension",
    )


def unregister():
    pass


def resolve_color_attribute_name(
    bake_group,
    baker: UBK_Baker,
    scene: bpy.types.Scene,
) -> str:
    """Resolve the color attribute name for one baker in a bake group.

    The template is group-configured, but its variables are baker-specific.
    In particular, ``image_name`` is unique per baker instance and therefore
    avoids collisions when the same baker type is added more than once.
    """
    from ..core.output_resolver import OutputResolver

    variables = get_variables(
        bake_group_name=bake_group.name,
        baker=baker,
        packer=None,
        image_name=baker.name,
        scene=scene,
        extension="",
    )

    return OutputResolver.resolve_filename(
        bake_group.color_attribute_name_template,
        variables,
    )
