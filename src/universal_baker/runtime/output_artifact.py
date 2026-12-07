from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import bpy

from ..constant import LOG
from ..enum.channels import Channel
from ..resources.image import ImageResource
from ..runtime.bake_group import BakeGroup
from .color_management_info import ColorManagementInfo
from .logical_image import LogicalImage
from .tile_set import TileSet

if TYPE_CHECKING:
    from bpy.types import Scene

    from ..properties.artifact import UBK_Artifact
    from .settings_output import OutputSettings


class OutputArtifact:
    uuid: str
    dependencies: list[str]
    dependency_mapping: list[Channel]
    image: LogicalImage
    output_settings: OutputSettings
    color_management_info: ColorManagementInfo

    def __init__(self, scene: Scene, property_group: UBK_Artifact):
        udim_tiles = property_group.get_udim_tiles()
        self.image = LogicalImage.create(
            layout=property_group.image_layout,
            path=property_group.absolute_path,
            tiles=udim_tiles,
        )
        self.scene = scene
        self.data = property_group
        self.output_settings: OutputSettings = property_group.get_output_settings()
        self.name = property_group.name
        self.bake_group = BakeGroup(self.data.bake_group_uuid)
        self.uuid = property_group.uuid
        self.color_management_info: ColorManagementInfo = property_group.get_color_management_info()
        self.type = property_group.type
        self.bake_group_uuid = property_group.bake_group_uuid
        self.producer_uuid = property_group.producer_uuid
        self.target_object_uuid = property_group.target_object_uuid

        self.dependencies = []
        self.dependency_mapping = []

        for d in property_group.dependencies:
            self.dependencies.append(d.uuid)

        for m in property_group.dependencies_mapping:
            self.dependency_mapping.append(m)

    @property
    def is_udim(self) -> bool:
        return self.image.is_udim

    @property
    def path(self) -> Path:
        """Returns the resolved path  of the file"""
        return self.image.path

    def exists(self) -> bool:
        """Returns true if the file exists on disk"""
        return self.image.exists

    def load_image(self) -> ImageResource:
        """
        Returns an ImageResource.
        """
        from ..services.image_io import ImageIOService

        image = bpy.data.images.get(self.name)

        if self.image.blender_image_name in bpy.data.images:
            image = bpy.data.images[self.image.blender_image_name]
            path = self.output_settings.path
            if self.output_settings.color.colorspace != image.colorspace_settings.name or (
                image.size[0],
                image.size[1],
            ) != (path.width, path.height):
                bpy.data.images.remove(image)

        if image is None:
            LOG.debug(f"Loading Image {self.name}")
            image = ImageIOService.load(self.path, self.output_settings.color, self.image.is_udim)

        return ImageIOService.init_resource(image, self.output_settings, self.image.is_udim)

    def init_empty_image(self) -> None:
        from ..services.image_codec import ImageCodec

        LOG.debug("Init Empty image files for Artrifact")
        tileset = TileSet()
        for t in self.image.tiles:
            tileset.add_empty_tile(
                t,
                (
                    self.output_settings.path.width,
                    self.output_settings.path.height,
                ),
            )

        ImageCodec.export_tiles(self, tileset, self.output_settings)

    def __repr__(self) -> str:
        result = f"{self.uuid} | {self.image}"
        return result
