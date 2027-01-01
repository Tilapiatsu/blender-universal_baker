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
        root_eval = source.evaluated_get(depsgraph)
        instances = list(depsgraph.object_instances)

        # Blender exposes the instancer through instance_object and/or parent.
        # For nested collection instances, parent remains the owning instancer
        # in supported dependency-graph versions. We accept both relationships
        # and additionally walk the parent chain where Blender exposes it.
        candidates = []
        for instance in instances:
            if not instance.is_instance:
                continue
            instancer = getattr(instance, "instance_object", None)
            parent = getattr(instance, "parent", None)
            if _same_id(instancer, root_eval) or _same_id(instancer, source):
                candidates.append(instance)
            elif _same_id(parent, root_eval) or _same_id(parent, source):
                candidates.append(instance)

        # A collection instance may expose its direct children with the source
        # empty as `parent`; nested descendants are included when their parent
        # is one of the already selected instancer objects.
        selected = list(candidates)
        selected_ids = {tuple(getattr(i, "persistent_id", ())) for i in selected}
        selected_instancers = [
            getattr(i, "object", None) for i in selected
            if getattr(i, "object", None) is not None
        ]
        changed = True
        while changed:
            changed = False
            for instance in instances:
                if not instance.is_instance:
                    continue
                pid = tuple(getattr(instance, "persistent_id", ()))
                if pid in selected_ids:
                    continue
                instancer = getattr(instance, "instance_object", None)
                parent = getattr(instance, "parent", None)
                if any(_same_id(instancer, obj) or _same_id(parent, obj) for obj in selected_instancers):
                    selected.append(instance)
                    selected_ids.add(pid)
                    child = getattr(instance, "object", None)
                    if child is not None:
                        selected_instancers.append(child)
                    changed = True

        seen = set()
        for instance in selected:
            evaluated = getattr(instance, "object", None)
            if evaluated is None or evaluated.type != "MESH":
                continue

            pid = tuple(getattr(instance, "persistent_id", ()))
            matrix = instance.matrix_world.copy()
            # Persistent IDs distinguish repeated instances of the same source
            # object; matrix is included as a defensive discriminator.
            key = (pid, tuple(round(v, 7) for row in matrix for v in row))
            if key in seen:
                continue
            seen.add(key)

            mesh = bpy.data.meshes.new_from_object(
                evaluated,
                preserve_all_data_layers=True,
                depsgraph=depsgraph,
            )
            if mesh is None:
                continue

            source_object = getattr(instance, "object", None)
            name = f"{getattr(source_object, 'name', source.name)}_UBK_INSTANCE"
            obj = bpy.data.objects.new(name, mesh)
            obj.matrix_world = matrix
            cls._copy_material_slots(evaluated, obj)
            result.add(source_object or source, obj, mesh, matrix, pid)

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
