import bpy

from ..constant import INTERNAL_DATA_NAME
from ..presets.output import OutputPreset


class InternalDataService:
    TREE_NAME = INTERNAL_DATA_NAME

    @classmethod
    def get_tree(cls) -> bpy.types.NodeTree:
        tree = bpy.data.node_groups.get(cls.TREE_NAME)

        if tree is None:
            tree = bpy.data.node_groups.new(
                cls.TREE_NAME,
                "CompositorNodeTree",
            )
            # Important to add fake user because the node is connected to nothing and doesn't survive after save and load
            # blend file
            tree.use_fake_user = True

        return tree

    @classmethod
    def get_output_node(cls, uuid) -> bpy.types.Node:
        tree = cls.get_tree()
        return tree.nodes.get(uuid)

    @classmethod
    def create_output_node(cls, uuid) -> OutputPreset:
        tree = cls.get_tree()

        node = tree.nodes.new("CompositorNodeOutputFile")
        preset = OutputPreset(uuid, node)

        return preset

    @classmethod
    def ensure_output_node(cls, uuid) -> bpy.types.Node:
        node = cls.get_output_node(uuid)

        if node is None:
            node = cls.create_output_node(uuid)

        return node

    @classmethod
    def remove_output_node(cls, uuid):
        tree = cls.get_tree()
        node = tree.nodes.get(uuid)

        if node is not None:
            tree.nodes.remove(node)
