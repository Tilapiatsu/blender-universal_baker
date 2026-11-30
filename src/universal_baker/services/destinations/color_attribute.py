from __future__ import annotations

from typing import TYPE_CHECKING

import bpy

from ...constant import LOG
from ...output.output_tokens import resolve_color_attribute_name
from .base import BakeDestination

if TYPE_CHECKING:
    from ...runtime.context_bake import BakeContext


class ColorAttributeBakeDestination(BakeDestination):
    """Bake directly into a persistent mesh color attribute."""

    blender_target = "VERTEX_COLORS"

    def invalidate_previous_output(self, ctx: BakeContext) -> None:
        # Unlike image outputs, a color attribute is persistent mesh data and
        # must not be invalidated through the image output repository.
        return

    def prepare(self, ctx: BakeContext) -> None:
        target = ctx.target
        if target is None or target.type != "MESH":
            raise RuntimeError("Color-attribute baking requires a mesh target")

        bake_group = ctx.task.bake_group
        if bake_group is None:
            raise RuntimeError(f"Bake group not found: {ctx.task.bake_group_uuid}")

        from ...core.controller import BakeController

        baker = BakeController.get_baker_from_uuid(ctx.task.baker_uuid)
        if baker is None:
            raise RuntimeError(f"Baker not found: {ctx.task.baker_uuid}")

        # ctx.target is the actual BakeObjects target passed to Blender's bake
        # operator. Its data is the persistent mesh datablock, not an evaluated
        # depsgraph mesh, so the attribute survives the bake and the job.
        mesh = target.data
        name = resolve_color_attribute_name(bake_group, baker, ctx.scene)
        attribute = mesh.color_attributes.get(name)

        print(name, attribute)

        expected_type = bake_group.color_attribute_type
        expected_domain = bake_group.color_attribute_domain

        if attribute is None:
            if not bake_group.create_color_attribute:
                raise RuntimeError(
                    f"Color attribute '{name}' does not exist on '{target.name}' and automatic creation is disabled"
                )
            attribute = mesh.color_attributes.new(
                name=name,
                type=expected_type,
                domain=expected_domain,
            )
            LOG.info(f"Created color attribute '{name}' on '{target.name}'", display_in_ui=True)
        elif attribute.data_type != expected_type or attribute.domain != expected_domain:
            if not bake_group.replace_incompatible_color_attribute:
                raise RuntimeError(
                    f"Color attribute '{name}' on '{target.name}' is "
                    f"{attribute.data_type}/{attribute.domain}; expected "
                    f"{expected_type}/{expected_domain}"
                )

            mesh.color_attributes.remove(attribute)
            attribute = mesh.color_attributes.new(
                name=name,
                type=expected_type,
                domain=expected_domain,
            )
            LOG.warning(f"Recreated incompatible color attribute '{name}' on '{target.name}'", display_in_ui=True)

        self._set_active_color(mesh, attribute)
        ctx.color_attribute = attribute
        LOG.debug(f"Using color attribute '{name}' on '{target.name}'", display_in_ui=True)

    def finalize(self, ctx: BakeContext) -> None:
        attribute = ctx.color_attribute
        if attribute is None:
            raise RuntimeError("Color attribute destination was not prepared")

        # Blender writes to the active color attribute during the bake. There
        # is no image export, image artifact, or baker.images update here.
        ctx.target.data.update()
        LOG.info(
            f"Baked '{ctx.baker.name}' to color attribute '{attribute.name}' on '{ctx.target.name}'",
            display_in_ui=True,
        )

    def cleanup(self, ctx: BakeContext) -> None:
        # The color attribute is the bake result; it is intentionally retained.
        ctx.color_attribute = None

    @staticmethod
    def _set_active_color(mesh: bpy.types.Mesh, attribute: bpy.types.Attribute) -> None:
        try:
            mesh.color_attributes.active_color = attribute
        except (AttributeError, TypeError, ValueError):
            # Keep compatibility with Blender builds exposing only the index.
            mesh.color_attributes.active_color_index = list(mesh.color_attributes).index(attribute)
