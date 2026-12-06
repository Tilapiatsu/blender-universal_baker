from __future__ import annotations

from typing import TYPE_CHECKING

import bpy

from ...constant import LOG
from ...enum.output_stage import OutputStage

if TYPE_CHECKING:
    from ...runtime.context_bake import BakeContext
from ...services.artifact_service import ArtifactService
from ...services.image_bake import ImageServiceBake
from ...services.material import MaterialService
from .base import BakeDestination


class ImageBakeDestination(BakeDestination):
    """Image-texture destination, preserving the existing UBK image workflow."""

    blender_target = "IMAGE_TEXTURES"

    def invalidate_previous_output(self, ctx: BakeContext) -> None:
        if ctx.session.output_invalidated:
            return

        LOG.debug("Invalidate Previous Output ...")
        ctx.session.runtime.outputs.invalidate(
            ctx.task.bake_group_uuid,
            ctx.task.baker_uuid,
        )
        ctx.session.output_invalidated = True

    def prepare(self, ctx: BakeContext) -> None:
        if ctx.task.uv_layout is None:
            raise RuntimeError("Image baking requires a UV layout")
        ctx.image = ImageServiceBake.acquire(ctx.image, ctx.task)
        MaterialService.prepare(ctx)

    def finalize(self, ctx: BakeContext) -> None:
        self._update_baker(ctx)
        self._export_file(ctx)
        self._create_artifact(ctx)

    def cleanup(self, ctx: BakeContext) -> None:
        ctx.image.reset()

    @staticmethod
    def _update_baker(ctx: BakeContext) -> None:
        LOG.debug("Update Baker ...")
        from ...core.controller import BakeController

        baker = BakeController.get_baker_from_uuid(ctx.task.baker_uuid)
        if baker is None:
            return

        if ctx.target.name not in baker.images:
            image = baker.images.add()
        else:
            image = baker.images[ctx.target.name]

        image.name = ctx.target.name
        image.image = ctx.image.image
        image.target_object_uuid = ctx.task.target.uuid

        target = BakeController.get_target_object_from_uuid(ctx.task.target.uuid)
        if target is None:
            return

        target.image = ctx.image.image

        if not ctx.task.has_multiple_targets:
            if ctx.image.image is None:
                return
            ctx.image.image.filepath_raw = str(ctx.task.absolute_filepath)
            baker.accumulated_image = ctx.image.image

            from ...runtime.runtime_manager import RuntimeManager

            runtime = RuntimeManager.current(bpy.context)
            runtime.image_preview.update(ctx.image.image, baker.accumulated_uuid)

    @staticmethod
    def _create_artifact(ctx: BakeContext) -> None:
        LOG.debug("Creating Artifact ...")
        if ctx.task.uv_layout is None:
            raise RuntimeError("Cannot register an image artifact without a UV layout")

        artifact = ArtifactService.register(
            runtime=ctx.session.runtime,
            project=ctx.project,
            artifact_type=OutputStage.BAKE,
            name=ctx.task.output_name,
            bake_group_uuid=ctx.task.bake_group_uuid,
            target_object_uuid=ctx.task.target_object_uuid,
            producer_uuid=ctx.task.baker_uuid,
            image_layout=ctx.task.uv_layout.image_layout,
            uv_layout=ctx.task.uv_layout,
            absolute_path=ctx.task.absolute_filepath,
            output_settings=ctx.output_settings,
            color_management_info=ctx.task.color_management_info,
        )

        if artifact is None:
            return

        ctx.output = ctx.session.runtime.outputs.get(artifact)
        if ctx.output is None:
            LOG.error("Output Artifact not found", display_in_ui=True)
            return

        ctx.task.result.set_tileset(ctx.output.tileset, clear=True)
        ctx.output.set_dirty(False)

    @staticmethod
    def _export_file(ctx: BakeContext) -> None:
        LOG.info("Saving File to Disk ...")
        ImageServiceBake.save(ctx.image, ctx.task.color_management_info)
