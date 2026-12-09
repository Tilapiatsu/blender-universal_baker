from __future__ import annotations

import os
from pathlib import Path

import bpy

from ..constant import LOG
from ..resources.asset_external import AssetExtrenal
from ..runtime.asset_setup import AssetSetup

LOG_SCOPE = "External Asset Service"


class AssetExternalError(RuntimeError):
    """Raised when a custom baker asset cannot be loaded."""


class AssetExternalService:
    """Append external asset datablocks and register their ownership."""

    @staticmethod
    def _normalized_filepath(filepath: str | Path) -> str:
        return os.path.normcase(os.path.realpath(bpy.path.abspath(str(filepath))))

    @classmethod
    def track_library(cls, filepath: str | Path, setup: AssetSetup) -> bpy.types.Library | None:
        """Track the Library ID created/reused by Blender for this source file.

        Library datablock names are not guaranteed to be the source basename, so
        resolve by filepath instead of using bpy.data.libraries.get(filepath.name).
        """
        expected = cls._normalized_filepath(filepath)

        for library in bpy.data.libraries:
            try:
                actual = cls._normalized_filepath(library.filepath)
            except (ReferenceError, RuntimeError, TypeError):
                continue

            if actual != expected:
                continue

            if not any(item == library for item in setup.temporary_libraries):
                setup.temporary_libraries.append(library)
                LOG.debug(f"Track temporary library: {library.filepath}")

            return library

        LOG.warning(f"Blender did not expose a Library datablock for appended asset: {filepath}")
        return None

    @classmethod
    def load_prototype(cls, asset: AssetExtrenal, setup: AssetSetup) -> bpy.types.Object:
        LOG.debug(f"Loading Prototype: {asset.filepath}")
        filepath = Path(asset.filepath)

        if not filepath.is_file():
            raise AssetExternalError(f"Custom baker asset does not exist: {filepath}")

        with bpy.data.libraries.load(str(filepath), link=False) as (data_from, data_to):
            if asset.prototype_name not in data_from.objects:
                raise AssetExternalError(f"Prototype object '{asset.prototype_name}' was not found in '{filepath}'.")
            data_to.objects = [asset.prototype_name]

        cls.track_library(filepath, setup)

        prototype = next((obj for obj in data_to.objects if obj is not None), None)
        if prototype is None:
            raise AssetExternalError(f"Failed to load prototype '{asset.prototype_name}'.")

        LOG.debug(f"Prototype {asset.prototype_name} properly loaded")
        return prototype

    @classmethod
    def load_node_group(
        cls,
        asset: AssetExtrenal,
        node_name: str,
        setup: AssetSetup,
    ) -> bpy.types.NodeTree:
        filepath = Path(asset.filepath)
        if not filepath.is_file():
            raise AssetExternalError(f"Custom baker asset does not exist: {filepath}")

        with bpy.data.libraries.load(str(filepath), link=False) as (data_from, data_to):
            if node_name not in data_from.node_groups:
                raise AssetExternalError(f"Node group '{node_name}' was not found in '{filepath}'.")
            data_to.node_groups = [node_name]

        cls.track_library(filepath, setup)

        node_group = next((item for item in data_to.node_groups if item is not None), None)
        if node_group is None:
            raise AssetExternalError(f"Failed to append node group '{node_name}' from '{filepath}'.")

        if not any(item == node_group for item in setup.temporary_node_group):
            setup.temporary_node_group.append(node_group)

        LOG.debug(f"Loaded temporary node group: {node_group.name}")
        return node_group
