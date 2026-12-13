from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum, auto

import bpy
import gpu

from ..constant import LOG
from ..core.registry_definition import registry_definition
from ..resources.asset_info import CageSkewInfo, SourcesInfo
from ..runtime.asset_setup import AssetSetup
from ..services.material_override import MaterialSnapshot
from ..services.temp_collection import TempCollection
from ..services.visibility_override import VisibilityOverride


class CageEditMode(Enum):
    NONE = auto()
    EDIT = auto()
    SKEW = auto()


@dataclass()
class CageVisualizationRuntime:
    active: bool = False

    session_id: str = ""
    # (bpy.data collection name, datablock name) -> as_pointer() of every ID kept by the runtime
    fingerprint: dict[tuple[str, str], int] = field(default_factory=dict)

    cage_edit_mode: CageEditMode = CageEditMode.NONE

    target_uuid: str | None = None
    target_name: str | None = None
    cage_name: str | None = None
    cage_asset_setup: AssetSetup | None = None
    cage_clipping_setup: AssetSetup | None = None
    uv_layer: str | None = None

    skew_atlas_size: tuple[int, int] = (1, 1)
    skew_lookup_size: tuple[int, int] = (0, 0)
    skew_tile_mapping: dict[int, tuple[int, int, int, int]] = field(default_factory=dict)

    skew_texture: gpu.types.GPUTexture | None = None
    udim_lookup_texture: gpu.types.GPUTexture | None = None
    # Keep only the datablock name across undo/redo. Blender can invalidate
    # Image RNA wrappers when an undo rebuilds the ID datablocks.
    skew_image: bpy.types.Image | None = None  # transient compatibility only
    skew_image_datablock_name: str | None = None
    skew_texture_image_name: str | None = None
    skew_texture_dirty: bool = False
    skew_refresh_timer_registered: bool = False
    skew_last_update: float = 0.0
    # Original object visibility.
    visibility: dict[str, VisibilityOverride] = field(default_factory=dict)

    # skew material_snapshots
    skew_material_snapshots: list[MaterialSnapshot] = field(default_factory=list)
    skew_material_name: str | None = None

    # Original active object / mode.
    active_object_name: str | None = None
    active_object_mode: str = "OBJECT"

    # Temporary collection.
    temporary_collection: TempCollection | None = None
    temporary_collection_name: str | None = None
    owns_temporary_collection: bool = False

    # Objects that this service linked to the temporary collection.
    #
    # We only remove links that we created ourselves.
    temporary_links: set[str] = field(default_factory=set)

    # Objects involved in the visualization.
    source_object_names: list[str] = field(default_factory=list)
    target_object_names: list[str] = field(default_factory=list)

    # GPU resources.
    draw_handler: object | None = None

    surface_shader: object | None = None
    wire_shader: object | None = None

    surface_batch: object | None = None
    wire_batch: object | None = None

    # The cage datablock may change its evaluated geometry while
    # weight painting. The GPU batches therefore need to be rebuilt.
    gpu_dirty: bool = False

    # Undo/redo temporarily invalidates evaluated mesh and GPU state.
    undo_suspended: bool = False
    undo_refresh_pending: bool = False

    # Last evaluated dependency-graph update state.
    evaluated_cage_revision: int = 0

    _preview_dirty: bool = False
    _updating_parameters: bool = False

    @property
    def skew_image_name(self) -> str:
        return f"{self.target_name}_SKEW_IMAGE" if self.target_name is not None else "UNKOWN_SKEW_IMAGE"

    def begin(
        self,
        *,
        target_uuid: str,
        target_name: str,
        cage_name: str,
        cage_edit_mode: CageEditMode,
        uv_layer: str,
    ) -> None:
        self.active = True
        self.target_uuid = target_uuid
        self.target_name = target_name
        self.cage_name = cage_name
        self.gpu_dirty = True
        self.undo_suspended = False
        self.undo_refresh_pending = False
        self.cage_edit_mode = cage_edit_mode
        self.uv_layer = uv_layer
        self.session_id = uuid.uuid4().hex

    def mark_gpu_dirty(self) -> None:
        self.gpu_dirty = True

    def clear(self) -> None:
        self.active = False

        self.session_id = ""
        self.fingerprint = {}

        self.cage_edit_mode = CageEditMode.NONE

        self.target_uuid = None
        self.target_name = None
        self.cage_name = None
        self.cage_asset_setup = None
        self.cage_clipping_setup = None

        self.skew_texture = None
        self.udim_lookup_texture = None
        self.skew_image = None
        self.skew_image_datablock_name = None
        self.skew_texture_image_name = None
        self.skew_atlas_size = (1, 1)
        self.skew_lookup_size = (0, 0)
        self.skew_tile_mapping = {}
        self.skew_texture_dirty = False
        self.skew_refresh_timer_registered = False
        self.skew_last_update = 0.0
        self.uv_layer = None

        self.visibility.clear()
        self.skew_material_snapshots = []
        self.skew_material_name = None

        self.active_object_name = None
        self.active_object_mode = "OBJECT"

        self.temporary_collection = None
        self.temporary_collection_name = None
        self.owns_temporary_collection = False
        self.temporary_links.clear()

        self.source_object_names.clear()
        self.target_object_names.clear()

        self.draw_handler = None

        self.surface_shader = None
        self.wire_shader = None

        self.surface_batch = None
        self.wire_batch = None

        self.gpu_dirty = False
        self.undo_suspended = False
        self.undo_refresh_pending = False
        self.evaluated_cage_revision = 0

    def request_preview_refresh(self):
        self._preview_dirty = True

    def refresh_skew_remesher_parameters(
        self,
        source_info: CageSkewInfo,
        force: bool = False,
    ):
        """Make sure the UI property element binds propely to the material, modifier or geometry node element defined in
        the custom baker definition asset"""

        if not force:
            if not self._preview_dirty:
                return

            if self._updating_parameters:
                return

        LOG.debug("Refreshing Parameter")
        try:
            self._updating_parameters = True

            definition_skew = registry_definition.get_custom("SKEW_REMESHER")
            definition_cage = registry_definition.get_local("CAGE")

            if definition_skew is None:
                LOG.error("Definition SKEW_REMESHER not found")
                return

            if definition_cage is None:
                LOG.error("Definition CAGE not found")
                return

            if not self.active or self.target_uuid is None or self.cage_name is None:
                return

            cage = bpy.data.objects.get(self.cage_name)

            if cage is None:
                LOG.error("Cage not found")

            projection_target = self.cage_asset_setup.projection_target if self.cage_asset_setup is not None else None

            from ..parameter.parameter_applier import ParameterApplier
            from ..parameter.parameter_context import ParameterContext
            from ..services.parameter_service import ParameterService

            snapshot = ParameterService.snapshot_asset(definition_skew, source_info)

            context = ParameterContext(
                object=cage,
                is_dragging=bpy.context.scene.ubk_project.visualization.is_dragging,
            )

            setup = self.cage_asset_setup

            if setup is None:
                return

            if setup.sources is None:
                LOG.error("Source Objects are not registered properly")
                return

            ParameterApplier.apply(definition_skew, snapshot, context)

            if projection_target is not None:
                parameter_context = ParameterContext(
                    object=projection_target,
                    scene=bpy.context.scene,
                )

                ParameterApplier.apply_regular(definition_cage, snapshot, parameter_context)

        finally:
            self._updating_parameters = False
            self._preview_dirty = False

    def refresh_max_ray_distance_preview_parameters(
        self,
        value: float,
        force: bool = False,
    ):
        """Make sure the UI property element binds propely to the material, modifier or geometry node element defined in
        the custom baker definition asset"""

        if not force:
            if not self._preview_dirty:
                return

            if self._updating_parameters:
                return

        LOG.debug("Refreshing Parameter")
        try:
            self._updating_parameters = True

            definition = registry_definition.get_custom("BAKE_CLIPPING_PREVIEW")

            if definition is None:
                LOG.error("Definition BAKE_CLIPPING_PREVIEW not found")
                return

            if not self.active or self.target_uuid is None or self.cage_name is None:
                LOG.debug("Not active, no Target or not Cage")
                return

            from ..parameter.parameter_applier import ParameterApplier
            from ..parameter.parameter_context import ParameterContext
            from ..services.parameter_service import ParameterService

            source_info = SourcesInfo(
                max_ray_distance=value,
                shader="",
            )

            snapshot = ParameterService.snapshot_asset(definition, source_info)

            setup = self.cage_asset_setup
            if setup is None:
                LOG.debug("Cage Asset Setup not found")
                return

            if setup.sources is None:
                LOG.error("Source Objects are not registered properly")
                return

            materials = []

            for source in setup.sources:
                source_materials = [m.material for m in source.material_slots if m.material is not None]

                materials = list(set(materials + source_materials))

            parameter_context = ParameterContext(
                object=setup.projection_target,
                scene=bpy.context.scene,
                materials=materials,
            )

            ParameterApplier.apply(definition, snapshot, parameter_context)

        finally:
            self._updating_parameters = False
            self._preview_dirty = False

    def disable(self) -> None:
        from ..services.visualization_cage import CageVisualizationService

        CageVisualizationService.disable()

        self.active = False

    @contextmanager
    def suspend(self):
        suspension = VisualizationSuspension(self)

        suspension.capture()

        try:
            if suspension.was_enabled:
                LOG.debug("Suspend Visualization")
                self.disable()

            yield

        finally:
            suspension.restore()

    def do_suspend(self) -> VisualizationSuspension:
        suspension = VisualizationSuspension(self)

        suspension.capture()

        if suspension.was_enabled:
            LOG.debug("Suspend Visualization")
            self.disable()

        return suspension


class VisualizationSuspension:
    def __init__(
        self,
        runtime: CageVisualizationRuntime,
    ):
        self.runtime = runtime
        self.was_enabled = False
        self.target_uuid: str | None = None
        self.target_name: str | None = None
        self.cage_name: str | None = None
        self.uv_layer: str | None = None

    def capture(self):
        self.was_enabled = self.runtime.active
        self.target_uuid = self.runtime.target_uuid
        self.cage_name = self.runtime.cage_name
        self.uv_layer = self.runtime.uv_layer

    def restore(self):
        if not self.was_enabled or self.target_uuid is None:
            return

        LOG.debug("Restore Visualization")
        from ..core.controller import BakeController
        from ..services.visualization_cage import CageVisualizationService

        target_object = BakeController.get_target_object_from_uuid(self.target_uuid)

        if target_object is None:
            LOG.warning(f"Target Object not found {self.target_name} , Restore Visualization Cancelled")
            return

        CageVisualizationService.enable(target_object, self.runtime.cage_edit_mode)
