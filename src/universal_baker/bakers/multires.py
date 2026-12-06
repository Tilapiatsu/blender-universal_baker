from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from ..parameter.metadata import ParameterMetadata
from ..runtime.asset_setup import AssetSetup, BakerExecution
from ..runtime.bake_objects import BakeObjects
from ..services.bake_material import BakeMaterialService
from .base import BakerBase

if TYPE_CHECKING:
    from ..runtime.context_bake import BakeContext


class MultiresBaker(BakerBase):
    use_multires = True
    previewable = False

    @property
    def parameters(self) -> tuple[ParameterMetadata, ...]:
        parameters: tuple[ParameterMetadata, ...] = ()
        return parameters

    @classmethod
    def validate(cls, ctx: BakeContext, bake_target: str) -> bool:
        if bake_target == "VERTEX_COLORS":
            return False

        return cls._has_multires(ctx.target)

    @contextmanager
    def prepare_execution(
        self,
        bake_objects: BakeObjects,
    ) -> Generator[BakerExecution, Any, Any]:

        multires = None
        multires_levels = 0
        # multires_sculpt_levels = 0
        # multires_render_levels = 0
        for m in bake_objects.target_object.modifiers:
            if m.type == "MULTIRES":
                multires = m
                break

        if multires is not None:
            multires_levels = multires.levels
            # multires_sculpt_levels = multires.sculpt_levels
            # multires_render_levels = multires.render_levels
            multires.levels = 0
            # multires.sculpt_levels = 0
            # multires.render_levels = 0

        material_setup = BakeMaterialService.prepare(
            targets=[bake_objects.target_object],
            sources=bake_objects.source_objects,
        )
        baker_setup = AssetSetup(material_setup=material_setup)

        hide_render = {}

        for s in bake_objects.baker_material_objects:
            hide_render[s] = s.hide_render

        try:
            yield BakerExecution(
                target=bake_objects.target_object,
                cage=bake_objects.cage_object,
                sources=bake_objects.source_objects,
                setup=baker_setup,
            )

        finally:
            for obj, render in hide_render.items():
                obj.hide_render = render

            material_setup.cleanup()

            if multires is not None:
                multires.levels = multires_levels
                # multires.sculpt_levels = multires_sculpt_levels
                # multires.render_levels = multires_render_levels
