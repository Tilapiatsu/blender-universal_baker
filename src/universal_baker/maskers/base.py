from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING

import numpy as np

from ..constant import LOG
from ..core.maskers import ImageMasker
from ..core.registry_compositor import registry_compositor
from ..enum.output_stage import OutputStage
from ..logger.blender import TaskProgress
from ..logger_bake_middleware.bake_summary import BakeStatus, EventCategory
from ..runtime.color_management_info import ColorManagementInfo
from ..services.artifact_service import ArtifactService

if TYPE_CHECKING:
    from ..runtime.context_mask import MaskContext
    from ..runtime.task import Task

LOG_SCOPE = "Masking"


class MaskerBase(ABC):
    """Abstract Masker interface.

    Every masker is responsible for preparing Blender,
    executing one masking, then restoring the scene.
    """

    id: str = ""
    name: str = ""
    description: str = ""
    icon: str = "MOD_MASK"
    color_management_info = ColorManagementInfo()

    def poll(self, task: Task) -> bool:
        """Whether this baker can execute this task."""
        return True

    def execute(self, ctx: MaskContext):
        """Prepare, bake and cleanup all at once."""
        with LOG.scope(LOG_SCOPE, ui_channel="mask"):
            LOG.info(f"{ctx.task!s}")

            self.prepare(ctx)
            self.masking(ctx)
            yield TaskProgress(1.0, f"Masking {ctx.task.target_name}")
            self.update_baker(ctx)
            self.export_file(ctx)
            self.cleanup(ctx)

        return "Masking Complete"

    def prepare(self, ctx: MaskContext) -> None:
        """Prepare Blender before baking."""
        LOG.debug("Preparing Scene ...")
        inputs = ctx.get_input_image_handles(ctx.session.runtime.outputs)
        if not len(inputs):
            LOG.error(
                "No Image found",
                category=EventCategory.MASK,
                data={
                    "status": BakeStatus.FAIL,
                },
            )

        LOG.debug(f"{len(inputs)} input(s) found")

        ctx.inputs = inputs

    def masking(self, ctx: MaskContext) -> None:
        """Execute the Accumulation."""
        LOG.debug("Masking ...")
        if ctx.inputs is None:
            LOG.error("Inputs are not defined")
            return

        mask = ctx.mask.mask_for_object(ctx.task.target_object_uuid)
        if mask is None:
            return

        for tile, buffer in mask.tile_buffers:
            alpha = buffer.pixels[..., 3]

            LOG.debug(
                f"MASK RESULT | "
                f"target={ctx.task.target_object_uuid} "
                f"tile={tile} "
                f"shape={buffer.pixels.shape} "
                f"coverage={np.count_nonzero(alpha)} "
                f"alpha_min={alpha.min()} "
                f"alpha_max={alpha.max()}"
            )

        for input in ctx.inputs:
            LOG.debug(
                f"MASK INPUT | "
                f"target={ctx.task.target_object_uuid} "
                f"artifact={input.artifact.uuid} "
                f"handle={id(input)} "
                f"loaded={input.is_loaded} "
                f"tiles={input.tiles()} "
                f"resolution=({input.artifact.output_settings.path.width},{input.artifact.output_settings.path.height})"
            )

            path = input.artifact.output_settings.path
            mask = ctx.mask.mask_for_object(ctx.task.target_object_uuid, resolution=(path.width, path.height))
            if mask is None:
                continue

            if not mask.contains(input.tileset):
                LOG.debug(f"Skipping {input.artifact.name}")
                continue

            ImageMasker.apply_mask(input, mask, registry_compositor[self.id])
            input.image()
            input.reload()

    def cleanup(self, ctx: MaskContext) -> None:
        """Restore Blender."""
        LOG.debug("Restoring ...")
        ctx.image.reset()

    def update_baker(self, ctx: MaskContext) -> None:
        LOG.debug("Update Baker ...")
        from ..core.controller import BakeController

        baker = BakeController.get_baker_from_uuid(ctx.task.baker_uuid)

        if baker is None:
            LOG.warning("Baker not found")
            return

        baker.accumulated_image = ctx.image.image

    def create_artifact(self, ctx: MaskContext) -> None:
        LOG.debug("Creating Artifact ...")
        artifact = ArtifactService.register(
            runtime=ctx.session.runtime,
            project=ctx.project,
            artifact_type=OutputStage.MASKED,
            name=ctx.task.output_name,
            bake_group_uuid=ctx.task.bake_group_uuid,
            target_object_uuid="ALL",
            producer_uuid=ctx.task.baker_uuid,
            image_layout=ctx.task.uv_layout.image_layout,
            uv_layout=ctx.task.uv_layout,
            absolute_path=ctx.task.absolute_filepath,
            output_settings=ctx.output_settings,
            color_management_info=ctx.task.color_management_info,
        )

        if artifact is None:
            LOG.error("Artifact creation Failed")
            return

        LOG.info(str(artifact))

        ctx.output = ctx.session.runtime.outputs.get(artifact)
        if ctx.output is None:
            return

        ctx.task.result.set_tileset(ctx.output.tileset, clear=True)

    def export_file(self, ctx: MaskContext) -> None:
        """Save Bake to disk."""
        LOG.debug("Saving File to Disk ...")
        if ctx.task.output_context.output_settings.path.export_file and ctx.inputs is not None:
            for input in ctx.inputs:
                input.save()
