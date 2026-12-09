from __future__ import annotations

from dataclasses import dataclass, field

import bpy

from ..constant import LOG
from ..services.bake_material import BakeMaterialSetup
from ..services.data_removal import LibraryRemoval, MaterialRemoval, ObjectRemoval
from ..services.object_offset import ObjectOffset

LOG_SCOPE = "Asset Setup"


@dataclass
class AssetSetup:
    """
    Temporary Blender state created for one custom baker operation.
    """

    target: bpy.types.Object | None = None
    cage: bpy.types.Object | None = None
    projection_cage: bpy.types.Object | None = None
    projection_target: bpy.types.Object | None = None
    sources: list[bpy.types.Object] | None = None
    temporary_objects: list[bpy.types.Object] = field(default_factory=list)
    temporary_materials: list[bpy.types.Material] = field(default_factory=list)
    temporary_node_group: list[bpy.types.NodeTree] = field(default_factory=list)
    # (owning node tree, node name) pairs for nodes injected into existing materials.
    temporary_nodes: list[tuple[bpy.types.NodeTree, str]] = field(default_factory=list)
    temporary_modifiers: list[tuple[bpy.types.Object, str]] = field(default_factory=list)
    temporary_libraries: list[bpy.types.Library] = field(default_factory=list)
    material_setup: BakeMaterialSetup | None = None
    object_offset_edit: ObjectOffset | None = None
    object_offset_preview: ObjectOffset | None = None

    def cleanup(self) -> None:
        """Remove temporary datablocks in dependency order and report leftovers."""
        LOG.debug("Cleaning up AssetSetup", display_in_ui=True)

        # Restore scene transforms before deleting any temporary objects that
        # may be part of an offset snapshot.
        for offset in (self.object_offset_edit, self.object_offset_preview):
            if offset is not None:
                try:
                    offset.revert()
                except Exception as exc:
                    LOG.warning(f"Unable to revert temporary object offset: {exc}")
        self.object_offset_edit = None
        self.object_offset_preview = None

        # First remove nodes injected into otherwise persistent material node trees.
        for node_tree, node_name in reversed(self.temporary_nodes):
            try:
                if node_tree is None:
                    continue
                node = node_tree.nodes.get(node_name)
                if node is not None:
                    node_tree.nodes.remove(node)
                    LOG.debug(f"Removed injected node '{node_name}' from '{node_tree.name}'")
            except (ReferenceError, RuntimeError) as exc:
                LOG.warning(f"Unable to remove temporary node '{node_name}': {exc}")
        self.temporary_nodes.clear()

        if self.material_setup is not None:
            try:
                self.material_setup.cleanup()
            except Exception as exc:
                LOG.warning(f"Material setup cleanup failed: {exc}")
            finally:
                self.material_setup = None

        # Remove temporary objects before their materials and node groups.
        for obj in reversed(self.temporary_objects):
            try:
                if obj is not None and bpy.data.objects.get(obj.name) == obj:
                    LOG.debug(f"Remove temporary object: {obj.name}")
                    ObjectRemoval.remove_object(obj)
            except (ReferenceError, RuntimeError) as exc:
                LOG.warning(f"Unable to remove temporary object: {exc}")
        self.temporary_objects.clear()

        for material in reversed(self.temporary_materials):
            try:
                if material is not None and bpy.data.materials.get(material.name) == material:
                    LOG.debug(f"Remove temporary material: {material.name}")
                    MaterialRemoval.remove_material(material)
            except (ReferenceError, RuntimeError) as exc:
                LOG.warning(f"Unable to remove temporary material: {exc}")
        self.temporary_materials.clear()

        # Remove appended node groups only after their injected group nodes and
        # temporary objects/materials have released their references.
        for node_group in reversed(self.temporary_node_group):
            try:
                if node_group is None:
                    continue
                if node_group.users == 0:
                    LOG.debug(f"Remove temporary node group: {node_group.name}")
                    bpy.data.node_groups.remove(node_group)
                else:
                    LOG.warning(
                        f"Temporary node group still has users; keeping '{node_group.name}' (users={node_group.users})"
                    )
            except (ReferenceError, RuntimeError) as exc:
                LOG.warning(f"Unable to remove temporary node group: {exc}")
        self.temporary_node_group.clear()

        self.temporary_modifiers.clear()

        # A Library ID can only be removed safely after its dependent IDs are gone.
        for library in reversed(self.temporary_libraries):
            try:
                if library is None:
                    continue
                remaining = LibraryRemoval.get_library_users(library)
                if remaining:
                    LOG.warning(
                        f"Keeping temporary library '{library.filepath}': "
                        f"{len(remaining)} linked datablock(s) remain: {', '.join(remaining[:12])}",
                        display_in_ui=True,
                    )
                    continue
                LOG.debug(f"Remove temporary library: {library.filepath}")
                LibraryRemoval.remove_library(library)
            except (ReferenceError, RuntimeError) as exc:
                LOG.warning(f"Unable to remove temporary library: {exc}")

        self.temporary_libraries.clear()

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):
        self.cleanup()

        return False


@dataclass
class BakerExecution:
    target: bpy.types.Object
    cage: bpy.types.Object
    sources: list[bpy.types.Object] | None = None
    setup: AssetSetup | None = None

    def cleanup(self):
        if self.setup is not None:
            self.setup.cleanup()
