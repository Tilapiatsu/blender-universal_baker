from __future__ import annotations

from uuid import uuid4

import bpy

from ..constant import LOG
from ..properties.bake_group import UBK_BakeGroup
from ..properties.object import UBK_SourceObject, UBK_TargetObject
from ..runtime.runtime_manager import RuntimeManager
from ..services.collection_source_object import SourceObjectService
from .collection_bake_group import BakeGroupService
from .collection_target_object import TargetObjectService


class ProjectService:
    @staticmethod
    def get(context):
        return context.scene.ubk_project

    @staticmethod
    def add_bake_group(context: bpy.types.context):
        project = ProjectService.get(context)

        item = project.bake_groups.add()
        item.uuid = str(uuid4())

        project.active_bake_group_index = len(project.bake_groups) - 1

        return item

    @staticmethod
    def remove_bake_group(context: bpy.types.Context, index: int):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        project.bake_groups.remove(index)

        project.active_bake_group_index = min(
            project.active_bake_group_index,
            len(project.bake_groups) - 1,
        )
        if len(project.bake_groups) == 0:
            runtime = RuntimeManager.current(context).bake_visualization
            if runtime.active:
                runtime.disable()
                if project is None:
                    return
                project.visualization.refreshing = True
                project.visualization.enabled_preview = False
                project.visualization.enabled_display = False
                project.visualization.refreshing = False

    @staticmethod
    def add_target_object(context, obj: bpy.types.Object, bake_group: UBK_BakeGroup | None = None):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        if bake_group is None:
            bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        for item in bake_group.target_objects:
            if item.object == obj:
                return item

        if not obj.data.uv_layers:
            LOG.error(f"Object {obj.name} have no UV Map")
            return None

        item = bake_group.target_objects.add()
        item.object = obj
        item.uuid = str(uuid4())
        item.uv_layer = obj.data.uv_layers[0].name

        bake_group.active_target_object_index = len(bake_group.target_objects) - 1
        return item

    @staticmethod
    def add_selected_target_objects(context):
        created = []

        for obj in context.selected_objects:
            if obj.type != "MESH":
                continue

            created.append(
                ProjectService.add_target_object(
                    context,
                    obj,
                )
            )

        return created

    @staticmethod
    def remove_target_object(context, index: int):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        bake_group.target_objects.remove(index)

        bake_group.active_target_object_index = min(
            bake_group.active_target_object_index,
            len(bake_group.target_objects) - 1,
        )

    @staticmethod
    def add_selected_source_objects(context):
        created = []

        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        targets = [t.object for t in bake_group.target_objects]

        for obj in context.selected_objects:
            if obj.type != "MESH":
                continue

            if obj in targets:
                LOG.warning(f"{obj.name} is already a target object. It can't be added as source")
                continue

            created.append(
                ProjectService.add_source_object(
                    context,
                    obj,
                )
            )

        return created

    @staticmethod
    def add_source_object(context, obj: bpy.types.Object, target_object: UBK_TargetObject | None = None):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        if target_object is None:
            target_object = TargetObjectService.active(bake_group)

        if not target_object:
            return

        for item in target_object.source_objects:
            if item.object == obj:
                return item

        item = target_object.source_objects.add()
        item.object = obj
        item.uuid = str(uuid4())

        target_object.active_source_object_index = len(target_object.source_objects) - 1
        return item

    @staticmethod
    def remove_source_object(context, index: int):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        target_object = TargetObjectService.active(bake_group)

        if not target_object:
            return

        target_object.source_objects.remove(index)

        target_object.active_source_object_index = min(
            target_object.active_source_object_index,
            len(target_object.source_objects) - 1,
        )

    @classmethod
    def add_source_collection_objects(cls, context, target_object: UBK_TargetObject, collection: bpy.types.Collection):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        if collection is None:
            return

        for item in target_object.source_objects:
            if item.collection == collection:
                return item

        LOG.info(f"Adding source collection object : {collection.name}")

        item = target_object.source_objects.add()
        item.collection = collection
        item.uuid = str(uuid4())
        item.use_collection = True

        cls._get_source_collection_objects(target_object, item)

        if len(item.collection_objects) == 0:
            target_object.source_objects.remove(item)
            return None

        target_object.active_source_object_index = len(target_object.source_objects) - 1

        return item

    @classmethod
    def add_selected_source_collection_objects(cls, context):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return

        target_object = TargetObjectService.active(bake_group)

        if not target_object:
            return

        collection = context.collection

        if collection is None:
            return

        for item in target_object.source_objects:
            if item.collection == collection:
                return item

        LOG.info(f"Adding source collection object : {collection.name}")

        item = target_object.source_objects.add()
        item.collection = collection
        item.uuid = str(uuid4())
        item.use_collection = True

        cls._get_source_collection_objects(target_object, item)

        if len(item.collection_objects) == 0:
            target_object.source_objects.remove(item)
            return None

        target_object.active_source_object_index = len(target_object.source_objects) - 1

        return item

    @classmethod
    def refresh_source_collection_object(cls, context: bpy.types.Context, index: int):
        project = ProjectService.get(context)

        if not project.bake_groups:
            return False

        bake_group = BakeGroupService.active(project)

        if not bake_group:
            return False

        target_object = TargetObjectService.active(bake_group)

        if not target_object:
            return False

        source_object = SourceObjectService.get_index(target_object, index)

        if source_object is None:
            return False

        cls._get_source_collection_objects(target_object, source_object)

        return True

    @classmethod
    def refresh_all_source_collection_objects(cls, context: bpy.types.Context, target: UBK_TargetObject):
        for i in range(len(target.source_objects)):
            cls.refresh_source_collection_object(context, i)

    @classmethod
    def _get_source_collection_objects(
        cls,
        target_object: UBK_TargetObject,
        source_object: UBK_SourceObject,
    ) -> None:
        source_object.collection_objects.clear()

        if source_object.collection is None:
            return

        source_list = target_object.source_object_list

        cls._add_collection_objects(target_object, source_object, source_object.collection, source_list)

    @classmethod
    def _add_collection_objects(
        cls,
        target_object: UBK_TargetObject,
        source_object: UBK_SourceObject,
        collection: bpy.types.Collection | None,
        source_list: list[bpy.types.Object],
    ) -> None:
        if collection is None:
            return

        for o in collection.objects:
            if o == target_object.object:
                LOG.warning(f"Skipping target object {o.name}")
                continue
            if o in source_list:
                LOG.warning(f"Skipping source object {o.name} already a source")
                continue

            object = source_object.collection_objects.add()
            object.object = o
            source_list += [o]

        for c in collection.children:
            cls._add_collection_objects(target_object, source_object, c, source_list)

    @staticmethod
    def clear(context):
        project = ProjectService.get(context)
        project.objects.clear()
        project.active_object_index = 0

    @staticmethod
    def get_active_object_index(context) -> int:
        project = ProjectService.get(context)
        return project.active_object_index
