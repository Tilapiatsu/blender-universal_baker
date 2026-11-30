from __future__ import annotations

from ..core.registry_baker import registry_baker
from ..enum.image_colorspace import ImageColorSpace
from ..enum.view_transform import DisplayDevice, ViewTransform
from ..parameter.metadata import BindingMetadata, BindingType, ParameterMetadata
from ..parameter.parameter import ParameterSource, ParameterType
from ..runtime.color_management_info import ColorManagementInfo
from .base import CustomBaker


class ColorAttribute(CustomBaker):
    id = "COLOR_ATTRIBUTE"
    name = "Color Attribute"
    description = "Color Attribute Baker"
    blender_bake_type = "EMIT"
    accumulator_id = "ALPHA_OVER"
    clear_preview_material: bool = True
    bake_colorspace: ImageColorSpace = ImageColorSpace.NON_COLOR
    image_colorspace: ImageColorSpace = ImageColorSpace.SRGB
    color_management_info = ColorManagementInfo(
        apply_view_transform=True,
        display_device=DisplayDevice.SRGB,
        view_transform=ViewTransform.RAW,
        look="None",
        exposure=0.0,
        gamma=1.0,
    )

    @property
    def parameters(self) -> tuple[ParameterMetadata, ...]:
        parameters: tuple[ParameterMetadata, ...] = ()

        b: tuple[BindingMetadata, ...] = (
            BindingMetadata(
                binding_type=BindingType.MATERIAL_SOCKET,
                material="UBK_Color_Attribute",
                node="Attribute",
                socket_input="attribute_name",
            ),
        )
        p = ParameterMetadata(
            identifier="attribute_name",
            name="Attribute Name",
            source=ParameterSource.UI,
            default="Attribute",
            description="The Attribute name to bake.",
            type=ParameterType.STRING,
            category="Color Attribute",
            order=0,
            visible=True,
            bindings=b,
        )

        parameters += (p,)

        return parameters


classes = (ColorAttribute,)


def register():
    for c in classes:
        baker = c()
        baker.register_custom()


def unregister():
    for c in classes:
        registry_baker.unregister_custom(c.id)


def refresh():
    unregister()
    register()
