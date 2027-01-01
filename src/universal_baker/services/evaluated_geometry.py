from __future__ import annotations

"""Resolve source objects to owned, temporary evaluated mesh objects.

The returned meshes are snapshots. They are independent of the source datablocks
and must be released by calling ``EvaluatedGeometry.cleanup()``.
"""

from dataclasses import dataclass, field

import bpy

from ..constant import LOG

LOG_SCOPE = "Evaluated Geometry"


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
                LOG.warning(
                    f"Skipping source '{source.name}': {source.type} does not provide mesh geometry"
                )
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

    @classmethod
    def _resolve_collection_instance(cls, source, depsgraph, result):
        """Snapshot dependency-graph instances before processing them.

        `DepsgraphObjectInstance` is an iterator-backed RNA wrapper in Blender.
        Keeping wrappers in a list is unsafe: advancing the iterator can
        invalidate wrappers yielded earlier. Copy every required field while
        the wrapper is current, then operate only on the snapshots.
        """
        @dataclass(frozen=True, slots=True)
        class InstanceSnapshot:
            object: object
            object_ptr: int | None
            instance_object_ptr: int | None
            parent_ptr: int | None
            matrix_world: object
            persistent_id: tuple[int, ...]

        def pointer(value):
            if value is None:
                return None
            try:
                return value.as_pointer()
            except (AttributeError, ReferenceError):
                return None

        snapshots = []
        # Do not call list(depsgraph.object_instances): the yielded
        # DepsgraphObjectInstance wrappers may become invalid after iteration.
        for instance in depsgraph.object_instances:
            try:
                is_instance = bool(instance.is_instance)
                if not is_instance:
                    continue

                evaluated_object = instance.object
                instance_object = getattr(instance, "instance_object", None)
                parent = getattr(instance, "parent", None)
                matrix_world = instance.matrix_world.copy()
                persistent_id = tuple(instance.persistent_id)
                snapshots.append(
                    InstanceSnapshot(
                        object=evaluated_object,
                        object_ptr=pointer(evaluated_object),
                        instance_object_ptr=pointer(instance_object),
                        parent_ptr=pointer(parent),
                        matrix_world=matrix_world,
                        persistent_id=persistent_id,
                    )
                )
            except ReferenceError:
                # A dependency graph can be invalidated while being iterated
                # by external handlers. Skip the stale entry; the final
                # completeness check below will report a useful error.
                continue

        source_eval = source.evaluated_get(depsgraph)
        root_ptrs = {pointer(source), pointer(source_eval)}
        root_ptrs.discard(None)

        # Select direct members of this particular collection instance.
        selected = []
        selected_keys = set()
        for snapshot in snapshots:
            if (
                snapshot.parent_ptr in root_ptrs
                or snapshot.instance_object_ptr in root_ptrs
            ):
                key = (
                    snapshot.persistent_id,
                    snapshot.object_ptr,
                    tuple(
                        round(value, 7)
                        for row in snapshot.matrix_world
                        for value in row
                    ),
                )
                if key not in selected_keys:
                    selected.append(snapshot)
                    selected_keys.add(key)

        # Expand nested collection instances. The next level is associated
        # with an object emitted by the preceding level. Track both the
        # evaluated object and its original/instancer identity.
        selected_object_ptrs = {
            snapshot.object_ptr
            for snapshot in selected
            if snapshot.object_ptr is not None
        }

        changed = True
        while changed:
            changed = False
            for snapshot in snapshots:
                key = (
                    snapshot.persistent_id,
                    snapshot.object_ptr,
                    tuple(
                        round(value, 7)
                        for row in snapshot.matrix_world
                        for value in row
                    ),
                )
                if key in selected_keys:
                    continue

                if (
                    snapshot.parent_ptr in selected_object_ptrs
                    or snapshot.instance_object_ptr in selected_object_ptrs
                ):
                    selected.append(snapshot)
                    selected_keys.add(key)
                    if snapshot.object_ptr is not None:
                        selected_object_ptrs.add(snapshot.object_ptr)
                    changed = True

        seen = set()
        for snapshot in selected:
            evaluated = snapshot.object
            if evaluated is None:
                continue
            try:
                if evaluated.type != "MESH":
                    continue
                mesh = bpy.data.meshes.new_from_object(
                    evaluated,
                    preserve_all_data_layers=True,
                    depsgraph=depsgraph,
                )
            except ReferenceError:
                continue

            if mesh is None:
                continue

            pid = snapshot.persistent_id
            matrix = snapshot.matrix_world
            key = (
                pid,
                tuple(round(v, 7) for row in matrix for v in row),
            )
            if key in seen:
                bpy.data.meshes.remove(mesh)
                continue
            seen.add(key)

            name = f"{evaluated.name}_UBK_INSTANCE"
            obj = bpy.data.objects.new(name, mesh)
            obj.matrix_world = matrix
            cls._copy_material_slots(evaluated, obj)
            result.add(evaluated, obj, mesh, matrix, pid)

        if not result.items:
            raise RuntimeError(
                f"No evaluated mesh instances found for collection instance '{source.name}'. "
                "Check that the collection contains visible mesh objects and that the instance "
                "is evaluated in the current view layer."
            )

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
