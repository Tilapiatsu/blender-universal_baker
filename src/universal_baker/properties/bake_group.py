from __future__ import annotations

from typing import TYPE_CHECKING

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import PropertyGroup

from ..constant import NAME_DICT_BAKE_GROUP
from ..enum.bake_target import (
    BAKE_TARGET_ITEMS,
    COLOR_ATTRIBUTE_DOMAIN_ITEMS,
    COLOR_ATTRIBUTE_TYPE_ITEMS,
)
from ..runtime.bake_targets import BakeTargets
from ..services.visualization_bake import update_visualization
from ..services.visualization_cage import update_active_target
from .baker import UBK_Baker
from .object import UBK_TargetObject
from .packer import UBK_Packer
from .settings_bake import UBK_BakeSettings

updating = False


def update_name(self, context):
    from .update_guard import updates_suspended

    if updates_suspended():
        return

    # ISSUE: Need to rename Artifacts when renaming baker Group ?
    from ..core.controller import BakeController

    global updating

    if updating:
        return

    updating = True
    NAME_DICT_BAKE_GROUP.pop(self.uuid, None)
    self.name = BakeController.get_unique_name(self.name, self.uuid, NAME_DICT_BAKE_GROUP)

    updating = False


class UBK_BakeGroup(PropertyGroup):
    """Bake target contains all properties for one group of target objects."""

    uuid: StringProperty(name="uuid", default="")
    enabled: BoolProperty(
        name="Enabled",
        default=True,
    )

    expanded: BoolProperty(
        name="",
        default=True,
    )

    name: StringProperty(
        name="Target",
        default="Group",
        update=update_name,
    )

    detect_udim: BoolProperty(
        name="Detect UDIM",
        description="Detect UDIM for the entire bake group, and save baked imaged using the established naming convention.",
        default=False,
    )

    bake_target: EnumProperty(
        name="Bake Target",
        description="Where the bakers in this group write their results",
        items=BAKE_TARGET_ITEMS,
        default="IMAGE_TEXTURES",
    )

    create_color_attribute: BoolProperty(
        name="Create if Missing",
        description="Create the color attribute when the resolved name does not exist",
        default=True,
    )

    replace_incompatible_color_attribute: BoolProperty(
        name="Replace Incompatible",
        description=(
            "Replace an existing attribute with the resolved name if its type "
            "or domain does not match the settings below"
        ),
        default=True,
    )

    color_attribute_type: EnumProperty(
        name="Data Type",
        description="Storage type used when creating a color attribute",
        items=COLOR_ATTRIBUTE_TYPE_ITEMS,
        default="FLOAT_COLOR",
    )

    color_attribute_domain: EnumProperty(
        name="Domain",
        description="Mesh domain used when creating a color attribute",
        items=COLOR_ATTRIBUTE_DOMAIN_ITEMS,
        default="CORNER",
    )

    target_objects: CollectionProperty(type=UBK_TargetObject)

    active_target_object_index: IntProperty(default=0, update=update_active_target)

    bakers: CollectionProperty(type=UBK_Baker)
    active_baker_index: IntProperty(
        update=update_visualization,
    )

    packers: CollectionProperty(type=UBK_Packer)
    active_packer_index: bpy.props.IntProperty(
        default=0,
    )

    override_settings: BoolProperty(
        name="Override Settings",
        default=False,
    )

    settings: PointerProperty(
        type=UBK_BakeSettings,
    )

    @property
    def target_objects_list(self) -> list[bpy.types.Object]:
        return [o.object for o in self.target_objects if o.object is not None]

    @property
    def enabled_target_objects_list(self) -> list[bpy.types.Object]:
        return [o.object for o in self.target_objects if o.enabled and o.object is not None]

    @property
    def bake_targets(self) -> list[BakeTargets]:
        bake_targets = []

        for target in self.target_objects:
            bake_targets.append(
                BakeTargets(
                    uuid=target.uuid,
                    target=target.object,
                    sources=target.source_object_list,
                )
            )

        return bake_targets

    if TYPE_CHECKING:  # keeps IDE typing, no runtime effect
        color_attribute_name_template: str


classes = (UBK_BakeGroup,)


def register():
    from bpy.utils import register_class

    from ..output.output_description import attribute_description

    # The template belongs to the group, but the resolved name is evaluated
    # independently for each baker. This prevents different bakers from
    # overwriting the same color attribute.
    UBK_BakeGroup.__annotations__["color_attribute_name_template"] = StringProperty(  # noqa: B032
        name="Attribute Name",
        # description=(
        #     "Name template resolved separately for each baker. Supports the "
        #     "same output tokens and transforms as image filenames"
        # ),
        default="{bake_group.safe}_{image_name.safe}",
        description=attribute_description(),
    )

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
