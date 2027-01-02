from __future__ import annotations

import bpy

from ..constant import LOG
from ..properties.object import UBK_TargetObject
from ..properties.settings_cage import UBK_CageSettings
from ..runtime.asset_setup import AssetSetup
from ..runtime.bake_objects import BakeObjects
from ..services.evaluated_geometry import EvaluatedGeometry, EvaluatedGeometryService
from .cage_skew import CustomCagePair
from .visibility_override import VisibilityOverride


class ScenePrepare:
    bake_to_image: bool = True
    target_objects: list[UBK_TargetObject]
    bake_objects: dict[str, BakeObjects]
    visibility_override: list[VisibilityOverride]
    temporary_objects: list[bpy.types.Object]
    asset_setups: list[AssetSetup]
    evaluated_geometry: list[EvaluatedGeometry]

    def __init__(self) -> None:
        self.target_objects: list[UBK_TargetObject] = []
        self.bake_objects: dict[str, BakeObjects] = {}
        self.visibility_override: list[VisibilityOverride] = []
        self.asset_setups: list[AssetSetup] = []
        self.evaluated_geometry: list[EvaluatedGeometry] = []

    def add_target_object(self, target_object: UBK_TargetObject):
        self.target_objects.append(target_object)

    def _resolve_geometry(self, obj):
        geometry = EvaluatedGeometryService.resolve(obj)
        self.evaluated_geometry.append(geometry)
        return geometry

    def __enter__(self) -> dict[str, BakeObjects]:
        for obj in self.target_objects:
            if not obj.enabled or obj.object is None:
                continue

            LOG.debug(f"Prepare Object {obj.object.name}")

            source_objects = obj.enabled_source_object_list

            resolved_sources = []

            for s in source_objects:
                geometry = self._resolve_geometry(s)
                resolved_sources.extend(geometry.objects)

            evaluated_source_objects = []

            for o in self.evaluated_geometry:
                for s in o.objects:
                    # NOTE: Set source object invisible to camera
                    vo = VisibilityOverride(
                        s,
                        render=True,
                        visible_camera=False,
                        visible_diffuse=True,
                        visible_glossy=True,
                        visible_transmission=True,
                        visible_volume_scatter=True,
                        visible_shadow=True,
                    )
                    vo.set_visibility()
                    self.visibility_override.append(vo)
                    evaluated_source_objects.append(s)

            target = obj.target_object
            target_original = obj.target_object
            obj.ensure_cage_object()
            cage = obj.settings_cage.cage_object

            if obj.have_source:
                if cage is None:
                    message = "Cage Object Missing"
                    LOG.critical(message)
                    raise RuntimeError(message)

                vo = VisibilityOverride(cage, render=False)
                vo.set_visibility()
                self.visibility_override.append(vo)

            if self.bake_to_image:
                evaluated_target = self._resolve_geometry(target)
                if len(evaluated_target.objects) > 1:
                    message = "Multiple targets found after evaluation"
                    LOG.critical(message)
                    raise RuntimeError(message)

                evaluated_target = evaluated_target.objects[0]
                if evaluated_target != target:
                    vo = VisibilityOverride(target, render=False)
                    vo.set_visibility()
                    self.visibility_override.append(vo)

                vo = VisibilityOverride(evaluated_target, render=False)
                vo.set_visibility()
                self.visibility_override.append(vo)
                target = evaluated_target

            evaluated_cage = self._resolve_geometry(cage)
            if len(evaluated_cage.objects) > 1:
                message = "Multiple cages found after evaluation"
                LOG.critical(message)
                raise RuntimeError(message)

            cage = evaluated_cage.objects[0]

            bake_object = BakeObjects(
                target_object=target,
                target_original=target_original,
                cage_object=cage,
                is_cage_generated=obj.settings_cage.is_cage_generated,
                source_objects=evaluated_source_objects,
            )

            if obj.have_source:
                if bake_object.is_valid:
                    LOG.info(f"Target Object {obj.object.name} is valid")
                else:
                    assert cage is not None
                    message = f"{bake_object.target_object.name} Object and {cage.name} cage topology doesn't match"
                    LOG.critical(message)
                    LOG.debug(f"{obj.object.name} vert count : {len(obj.object.data.vertices)}")
                    LOG.debug(
                        f"{obj.settings_cage.cage_object.name} vert count : {len(obj.settings_cage.cage_object.data.vertices)}"
                    )
                    LOG.debug(
                        f"{bake_object.target_object.name} vert count : {len(bake_object.target_object.data.vertices)}"
                    )
                    LOG.debug(f"{cage.name} vert count : {len(cage.data.vertices)}")
                    raise RuntimeError(message)

            self.bake_objects[obj.uuid] = bake_object

        return self.bake_objects

    def __exit__(self, exc_type, exc_value, traceback):
        LOG.debug("Cleaning Scene Preparation")
        for vo in self.visibility_override:
            vo.revert_visibility()

        for s in self.asset_setups:
            s.cleanup()

        for o in self.evaluated_geometry:
            o.cleanup()

    @classmethod
    def get_skew_cage(
        cls,
        obj: bpy.types.Object,
        settings_cage: UBK_CageSettings,
        uv_layer_name: str,
    ) -> CustomCagePair:
        from ..services.cage_skew import SkewCageBuilder

        service = SkewCageBuilder()

        return service.build(
            target_object=obj,
            cage_object=settings_cage.cage_object_generated,
            skew_image=settings_cage.skew_image,
            uv_layer_name=uv_layer_name,
            cage_extrusion=settings_cage.cage_extrusion,
        )
