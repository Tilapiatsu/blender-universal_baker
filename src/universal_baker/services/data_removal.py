from __future__ import annotations

import bpy


class ObjectRemoval:
    @classmethod
    def remove_object(cls, obj: bpy.data.Object):
        data = obj.data
        geo_nodes = [m.node_group for m in obj.modifiers if m.type == "NODES"]

        node_groups = []
        for n in geo_nodes:
            for node in n.nodes:
                if node.type == "GROUP":
                    node_groups.append(node.node_tree)

        bpy.data.objects.remove(
            obj,
            do_unlink=True,
        )
        if data.users == 0:
            bpy.data.meshes.remove(data)

        NodeRemoval.remove_nodes(node_groups + geo_nodes)


class MaterialRemoval:
    @classmethod
    def remove_material(cls, material: bpy.types.Material):
        material.use_nodes = True
        node_groups = [n.node_tree for n in material.node_tree.nodes if n.type == "GROUP"]

        bpy.data.materials.remove(
            material,
            do_unlink=True,
        )

        NodeRemoval.remove_nodes(node_groups)


class NodeRemoval:
    @classmethod
    def remove_nodes(cls, nodes: list[bpy.types.NodeTree], count: int | None = None):
        """Remove unused node groups, including nested groups released by parents."""
        pending = list(nodes)
        visited = set()

        while pending:
            node_tree = pending.pop()
            if node_tree is None:
                continue

            try:
                pointer = node_tree.as_pointer()
                if pointer in visited:
                    continue

                if node_tree.users != 0:
                    continue

                nested_groups = [
                    node.node_tree for node in node_tree.nodes if node.type == "GROUP" and node.node_tree is not None
                ]

                bpy.data.node_groups.remove(node_tree)
                visited.add(pointer)
                # Removing the parent decrements nested group users. Process
                # those dependencies afterwards so the whole unused tree can
                # be released without touching groups still used elsewhere.
                pending.extend(nested_groups)

            except (ReferenceError, RuntimeError, TypeError):
                continue


class LibraryRemoval:
    @staticmethod
    def get_library_users(library: bpy.types.Library) -> list[str]:
        """Return datablocks still linked to this library, grouped by RNA collection."""
        if library is None:
            return []

        users = []
        for prop in bpy.data.bl_rna.properties:
            if prop.identifier == "rna_type" or prop.type != "COLLECTION":
                continue

            try:
                collection = getattr(bpy.data, prop.identifier)
                for datablock in collection:
                    try:
                        if getattr(datablock, "library", None) == library:
                            users.append(f"{prop.identifier}:{datablock.name}")
                    except (ReferenceError, AttributeError):
                        continue
            except (ReferenceError, AttributeError, TypeError):
                continue

        return users

    @classmethod
    def remove_library(cls, library: bpy.types.Library):
        if library is None:
            return

        remaining = cls.get_library_users(library)
        if remaining:
            raise RuntimeError(f"Library still owns {len(remaining)} linked datablock(s): {', '.join(remaining[:12])}")

        bpy.data.libraries.remove(library)
