from __future__ import annotations

"""Resolve source objects to owned, temporary evaluated mesh objects.

The returned meshes are snapshots. They are independent of the source datablocks
and must be released by calling ``EvaluatedGeometry.cleanup()``.
"""

from dataclasses import dataclass, field

import bpy

from ..constant import LOG

LOG_SCOPE = "Evaluated Geometry"
LOG_INSTANCES = False  # set True to dump every instance seen by the resolver


def _pointer(value):
    if value is None:
        return None
    try:
        return value.as_pointer()
    except (AttributeError, ReferenceError):
        return None


@dataclass(slots=True)
class _CapturedInstance:
    name: str
    original: object
    mesh: object
    matrix_world: object
    persistent_id: tuple
    material_slots: list  # [(material, link)]


def _same_id(a, b) -> bool:
    """RNA equality is more reliable than names (which may be duplicated)."""
    if a is None or b is None:
        return False
    try:
        return a.as_pointer() == b.as_pointer()
    except (AttributeError, ReferenceError):
        return a == b


@dataclass(slots=True)
class EvaluatedGeometryItem:
    source_object: bpy.types.Object
    object: bpy.types.Object
    mesh: bpy.types.Mesh
    matrix_world: object
    persistent_id: tuple[int, ...] = ()


@dataclass
class EvaluatedGeometry:
    """Owns temporary objects and meshes created by the resolver."""

    items: list[EvaluatedGeometryItem] = field(default_factory=list)
    _cleaned: bool = False

    @property
    def objects(self) -> list[bpy.types.Object]:
        return [item.object for item in self.items]

    def add(self, source, obj, mesh, matrix_world, persistent_id=()):
        self.items.append(
            EvaluatedGeometryItem(
                source_object=source,
                object=obj,
                mesh=mesh,
                matrix_world=matrix_world.copy(),
                persistent_id=tuple(persistent_id),
            )
        )

    def cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True

        # Remove objects first so their meshes become unused.
        for item in reversed(self.items):
            obj = item.object
            if obj and bpy.data.objects.get(obj.name) == obj:
                bpy.data.objects.remove(obj, do_unlink=True)

        for item in reversed(self.items):
            mesh = item.mesh
            if mesh and bpy.data.meshes.get(mesh.name) == mesh:
                bpy.data.meshes.remove(mesh)

        self.items.clear()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.cleanup()


class EvaluatedGeometryService:
    """Convert one source object into one or more evaluated mesh objects.

    Collection instances are resolved from dependency-graph object instances,
    not by editing or traversing the original collection datablocks. This keeps
    instance transforms and evaluated modifiers intact.
    """

    @classmethod
    def resolve(cls, source: bpy.types.Object, depsgraph=None) -> EvaluatedGeometry:
        if source is None:
            raise ValueError("Source object is None")

        depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
        result = EvaluatedGeometry()
        try:
            if source.instance_type == "COLLECTION" and source.instance_collection:
                cls._resolve_collection_instance(source, depsgraph, result)
            elif source.type == "MESH":
                cls._resolve_mesh_object(source, depsgraph, result)
            else:
                LOG.warning(f"Skipping source '{source.name}': {source.type} does not provide mesh geometry")
            return result
        except Exception:
            result.cleanup()
            raise

    @classmethod
    def _resolve_mesh_object(cls, source, depsgraph, result):
        evaluated = source.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(
            evaluated,
            preserve_all_data_layers=True,
            depsgraph=depsgraph,
        )
        if mesh is None:
            return
        obj = bpy.data.objects.new(f"{source.name}_UBK_EVALUATED", mesh)
        obj.matrix_world = evaluated.matrix_world.copy()
        cls._copy_material_slots(evaluated, obj)
        result.add(source, obj, mesh, obj.matrix_world)
        cls._apply_material_slots(obj, [(s.material, s.link) for s in evaluated.material_slots])

    @classmethod
    def _resolve_collection_instance(cls, source, depsgraph, result):
        """Select the instances emitted by `source` and snapshot them while the iterator is current.

        The dependency graph flattens nested collection instances, and `instance.parent` is the
        top-level emitter for every level. Membership is therefore decided by the parent alone.
        Comparing instanced objects instead would also match every other instance of the same
        collection.
        """
        source_eval = source.evaluated_get(depsgraph)
        root_ptrs = {p for p in (_pointer(source), _pointer(source_eval)) if p is not None}

        captured: list[_CapturedInstance] = []
        seen = set()
        scanned = 0

        try:
            for instance in depsgraph.object_instances:
                try:
                    if not instance.is_instance:
                        continue
                    scanned += 1

                    evaluated = instance.object
                    parent = instance.parent
                    parent_ptr = _pointer(parent)

                    if LOG_INSTANCES:
                        inst_obj = getattr(instance, "instance_object", None)
                        LOG.debug(
                            f"instance obj={evaluated.name if evaluated else None} "
                            f"instance_object={inst_obj.name if inst_obj else None} "
                            f"parent={parent.name if parent else None} "
                            f"match={parent_ptr in root_ptrs} pid={tuple(instance.persistent_id)}"
                        )

                    if parent_ptr not in root_ptrs:
                        continue
                    if evaluated is None or evaluated.type != "MESH":
                        continue

                    matrix = instance.matrix_world.copy()
                    pid = tuple(instance.persistent_id)
                    name = evaluated.name
                    key = (pid, name, tuple(round(v, 7) for row in matrix for v in row))
                    if key in seen:
                        continue
                    seen.add(key)

                    mesh = bpy.data.meshes.new_from_object(
                        evaluated, preserve_all_data_layers=True, depsgraph=depsgraph
                    )
                    if mesh is None:
                        continue

                    captured.append(
                        _CapturedInstance(
                            name=name,
                            original=evaluated.original,
                            mesh=mesh,
                            matrix_world=matrix,
                            persistent_id=pid,
                            material_slots=[(slot.material, slot.link) for slot in evaluated.material_slots],
                        )
                    )
                except ReferenceError:
                    continue  # stale entry from a depsgraph invalidated during iteration
        except Exception:
            for item in captured:
                cls._remove_mesh(item.mesh)
            raise

        # Build the objects after the iteration, from copies only.
        try:
            for item in captured:
                obj = bpy.data.objects.new(f"{item.name}_UBK_INSTANCE", item.mesh)
                obj.matrix_world = item.matrix_world
                result.add(item.original or source, obj, item.mesh, item.matrix_world, item.persistent_id)
                cls._apply_material_slots(obj, item.material_slots)
        except Exception:
            owned = {_pointer(i.mesh) for i in result.items}
            for item in captured:
                if _pointer(item.mesh) not in owned:
                    cls._remove_mesh(item.mesh)
            raise

        LOG.debug(f"'{source.name}': {scanned} instances scanned, {len(captured)} meshes selected")

        if not result.items:
            raise RuntimeError(
                f"No evaluated mesh instances found for collection instance '{source.name}' "
                f"({scanned} instances scanned). Check that the collection contains visible mesh "
                "objects and that the instance is evaluated in the current view layer."
            )

    @staticmethod
    def _remove_mesh(mesh) -> None:
        try:
            bpy.data.meshes.remove(mesh)
        except (ReferenceError, RuntimeError):
            pass

    @staticmethod
    def _apply_material_slots(obj, slots) -> None:
        """Restore slot links without duplicating slots that new_from_object already created."""
        mesh = obj.data
        if len(mesh.materials) == len(slots):
            for target_slot, (material, link) in zip(obj.material_slots, slots):
                target_slot.link = link
                if link == "OBJECT":
                    target_slot.material = material
            return

        mesh.materials.clear()
        for material, link in slots:
            mesh.materials.append(material)
            target_slot = obj.material_slots[-1]
            target_slot.link = link
            if link == "OBJECT":
                target_slot.material = material

    @staticmethod
    def _copy_material_slots(source, target):
        # new_from_object generally carries mesh material indices, but copying
        # slots explicitly also preserves object-linked material assignments.
        for slot in source.material_slots:
            target.data.materials.append(slot.material)
            target_slot = target.material_slots[-1]
            target_slot.link = slot.link
            if slot.link == "OBJECT":
                target_slot.material = slot.material
