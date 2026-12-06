from __future__ import annotations

from typing import TYPE_CHECKING

from ..core.registry_baker import registry_baker
from ..core.registry_definition import registry_definition
from ..parameter.metadata import ParameterMetadata
from ..parameter.parameter import ParameterSource, ParameterType
from ..services.image_base import ImageServiceBase
from ..services.parameter_service import ParameterService
from .multires import MultiresBaker

if TYPE_CHECKING:
    from ..runtime.context_bake import BakeContext


class NormalMultires(MultiresBaker):
    """Bake the Normal from multires."""

    id = "NORMAL_MULTIRES"
    name = "Normal Multires"
    description = "Bake Normal from Multires"
    blender_bake_type = "NORMALS"

    @property
    def parameters(self) -> tuple[ParameterMetadata, ...]:
        parameters: tuple[ParameterMetadata, ...] = ()

        p = ParameterMetadata(
            identifier="invert_r",
            source=ParameterSource.UI,
            name="Invert R",
            default=False,
            description="Invert Red Channel.",
            type=ParameterType.BOOL,
            category="Influence",
            order=1,
            visible=True,
        )
        parameters += (p,)

        p = ParameterMetadata(
            identifier="invert_g",
            name="Invert G",
            source=ParameterSource.UI,
            default=False,
            description="Invert Green Channel.",
            type=ParameterType.BOOL,
            category="Influence",
            order=2,
            visible=True,
        )

        parameters += (p,)

        p = ParameterMetadata(
            identifier="invert_b",
            name="Invert B",
            source=ParameterSource.UI,
            default=False,
            description="Invert Blue Channel.",
            type=ParameterType.BOOL,
            category="Influence",
            order=3,
            visible=True,
        )

        parameters += (p,)

        return parameters

    def composite(self, ctx: BakeContext) -> None:

        definition = registry_definition.get_local(self.id)

        if definition is None:
            return

        from ..core.controller import BakeController

        baker = BakeController.get_baker_from_uuid(ctx.task.baker_uuid)

        if baker is None:
            return

        snapshot = ParameterService.snapshot_regular(definition, baker.baker_settings.normal_multires_settings)
        invert_r = snapshot["invert_r"]
        invert_g = snapshot["invert_g"]
        invert_b = snapshot["invert_b"]

        ImageServiceBase.invert(
            ctx.image,
            invert_r,
            invert_g,
            invert_b,
            False,
        )


classes = (NormalMultires,)


def register():
    for c in classes:
        baker = c()
        baker.register_local()


def unregister():
    for c in classes:
        registry_baker.unregister(c.id)
