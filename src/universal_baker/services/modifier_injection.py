from __future__ import annotations

import bpy

from ..constant import LOG


class ModifierInjectionService:
    @classmethod
    def inject(cls, source: bpy.types.Object, target: bpy.types.Object) -> None:
        for source_modifier in source.modifiers:
            LOG.debug(f"Copying modifier {source_modifier.name} to {target.name}")
            modifier = target.modifiers.new(
                name=source_modifier.name,
                type=source_modifier.type,
            )

            cls._copy_rna_properties(
                source_modifier,
                modifier,
            )

    @classmethod
    def copy_node_group_tree(cls, node_tree: bpy.types.NodeTree, cache=None):
        """Create a local recursive copy of a node-group tree hierarchy."""
        if node_tree is None:
            return None

        if cache is None:
            cache = {}

        key = node_tree.as_pointer()
        if key in cache:
            return cache[key]

        copied_tree = node_tree.copy()
        cache[key] = copied_tree

        for node in copied_tree.nodes:
            if node.type == "GROUP" and node.node_tree is not None:
                node.node_tree = cls.copy_node_group_tree(node.node_tree, cache)

        return copied_tree

    @classmethod
    def make_node_groups_local(cls, node_tree: bpy.types.NodeTree) -> None:
        """Replace group references in a copied node tree with local copies."""
        if node_tree is None:
            return

        cache = {}
        for node in node_tree.nodes:
            if node.type == "GROUP" and node.node_tree is not None:
                node.node_tree = cls.copy_node_group_tree(node.node_tree, cache)

    @classmethod
    def _copy_rna_properties(cls, source, destination) -> None:
        is_node = source.type == "NODES"

        for prop in source.bl_rna.properties:
            identifier = prop.identifier

            if identifier in {"rna_type", "name", "type"}:
                continue

            if prop.is_readonly:
                continue

            try:
                value = getattr(source, identifier)

                # A modifier and its prototype must not share a library-owned
                # Geometry Nodes tree. The destination gets a recursive local
                # copy so the prototype can be deleted with its source library.
                if is_node and identifier == "node_group" and value is not None:
                    value = cls.copy_node_group_tree(value)

                setattr(destination, identifier, value)

            except (AttributeError, TypeError, ValueError):
                # Some RNA properties cannot be copied
                # generically. Ignore them for the MVP.
                continue

            if is_node:
                for prop in dir(source.properties.inputs):
                    if not prop.startswith("Socket"):
                        continue

                    try:
                        value = getattr(source.properties.inputs, prop)

                        if value is None:
                            continue

                        dst = getattr(destination.properties.inputs, prop)

                        if dst is None:
                            continue

                        dst.value = value.value

                    except AttributeError:
                        continue
