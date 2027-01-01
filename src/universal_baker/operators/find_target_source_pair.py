from __future__ import annotations

import bpy

from ..constant import LOG
from ..core.controller import BakeController
from .base import UBK_OT_Base


class UBK_OT_FindTargetSourcePair(UBK_OT_Base):
    """Search the current scene or current blend file for target and sources pair and add them in the current bake group"""

    bl_idname = "ubk.find_target_source_pair"
    bl_label = "Find Target / Source Pair"
    bl_description = (
        "Search in the scene for targets and sources with matching base name, and feed them in the bake group"
    )
    bl_options = {"REGISTER", "UNDO"}

    search_in: bpy.props.EnumProperty(
        name="Search In",
        items=[
            ("SCENE", "Current Scene", "", "SCENE_DATA", 0),
            ("BLEND", "Blend File", "", "FILE_BLEND", 1),
        ],
        description="Where to look for target and source objects",
    )

    target_suffix: bpy.props.StringProperty(
        name="Target Suffix",
        default="_low",
    )

    source_suffix: bpy.props.StringProperty(
        name="Source Suffix",
        default="_high",
    )

    use_collection_as_source: bpy.props.BoolProperty(
        name="Use collection as source",
        default=True,
        description="All the objects in a collection can be used as source objects, Enabling this option will compare the name of Collections instead of the name of Objects for sources. If no correspondance is found, it will try to compare object names",
    )

    case_sensitive: bpy.props.BoolProperty(
        name="Case Sensitive",
        default=False,
        description="If enable the case of the source, target, and suffixes have to match exactly",
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.use_property_split = True
        self.layout.use_property_decorate = True
        col = self.layout.column()

        row = col.row(align=True)
        row.prop(self, "search_in", expand=True)
        col.prop(self, "case_sensitive", toggle=1)
        col.prop(self, "target_suffix")
        col.prop(self, "source_suffix")
        col.prop(self, "use_collection_as_source", toggle=1)

    def execute(self, context):
        added_pairs = 0
        match self.search_in:
            case "SCENE":
                LOG.info("Searching for pairs in current scene")
                added_pairs = self.create_target_source_pair(
                    context,
                    context.scene.objects,
                    self._get_children_collections(context.scene.collection, []),
                )
            case "BLEND":
                LOG.info("Searching for pairs in current blend file")
                added_pairs = self.create_target_source_pair(context, bpy.data.objects, bpy.data.collections)
            case _:
                pass

        if not added_pairs:
            self.report({"WARNING"}, "No Target/Source Pair were added.")

            return {"CANCELLED"}

        self.report({"INFO"}, f"{added_pairs} pairs where added.")

        return {"FINISHED"}

    def create_target_source_pair(
        self,
        context,
        objects: list[bpy.types.Object],
        collections: list[bpy.types.Collection],
    ) -> int:
        active_bake_group = BakeController.active_bake_group(context)
        if active_bake_group is None:
            return 0

        pair_dict = {}

        # NOTE: Looking For Pairs
        for o in objects:
            if self._compare_suffix(o.name, self.target_suffix):
                o_basename = self._replace_suffix(o.name, self.target_suffix, "")
                if self.use_collection_as_source:
                    for c in collections:
                        if self._compare_suffix(c.name, self.source_suffix) and o_basename == self._replace_suffix(
                            c.name, self.source_suffix, ""
                        ):
                            if o in pair_dict:
                                continue
                            pair_dict[o] = c

                    self._get_object_pair(objects, o, pair_dict, o_basename)

                else:
                    self._get_object_pair(objects, o, pair_dict, o_basename)

        from ..services.project import ProjectService

        added_pairs = 0

        # NOTE: Update existing target
        for target in active_bake_group.target_objects:
            source = pair_dict.get(target.object)
            if source is None:
                continue

            is_collection = isinstance(source, bpy.types.Collection)
            if is_collection:
                ProjectService.add_source_collection_objects(context, target, source)
            else:
                ProjectService.add_source_object(context, source)

            pair_dict.pop(target.object)
            added_pairs += 1

        # NOTE: Creating missing property
        for target, source in pair_dict.items():
            is_collection = isinstance(source, bpy.types.Collection)

            target_object = ProjectService.add_target_object(context, target)

            if is_collection:
                ProjectService.add_source_collection_objects(context, target_object, source)
            else:
                ProjectService.add_source_object(context, source, target_object)

            added_pairs += 1

        return added_pairs

    def _get_object_pair(
        self,
        objects: list[bpy.types.Object],
        target: bpy.types.Object,
        pair_dict: dict[bpy.types.Object, bpy.type.Objects | bpy.types.Collection],
        target_basename: str,
    ):
        for s in objects:
            if self._compare_suffix(s.name, self.source_suffix) and target_basename == self._replace_suffix(
                s.name, self.source_suffix, ""
            ):
                if target in pair_dict:
                    continue

                pair_dict[target] = s

    def _get_children_collections(
        self,
        collection: bpy.types.Collection,
        collection_result: list[bpy.types.Collection],
    ) -> list[bpy.types.Collection]:
        if collection in collection_result:
            LOG.debug(f"{collection.name} already chosen : skipping ...")
            return collection_result

        LOG.debug(f"parsing {collection.name}'s children ")
        for c in collection.children:
            if c in collection_result:
                LOG.debug(f"{c.name} already chosen : skipping ...")
                continue

            collection_result += self._get_children_collections(c, collection_result)

            LOG.debug(f"Selecting {c.name}'s collection")
            collection_result.append(c)

        return collection_result

    def _compare_suffix(self, string: str, suffix: str):
        if self.case_sensitive:
            return string.endswith(suffix)
        else:
            return string.lower().endswith(suffix.lower())

    def _replace_suffix(self, string: str, suffix: str, replacement: str):
        if self.case_sensitive:
            return string.replace(suffix, replacement)
        else:
            return string.lower().replace(suffix.lower(), replacement.lower())

    def _case_sensitivity_resolve(self, string_01: str, string_02: str) -> bool:
        if self.case_sensitive:
            return string_01 == string_02
        else:
            return string_01.lower() == string_02.lower()


classes = (UBK_OT_FindTargetSourcePair,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
