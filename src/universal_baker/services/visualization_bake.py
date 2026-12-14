from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import bpy

from ..constant import LOG
from ..core.registry_baker import registry_baker
from ..enum.visualization import BakeVisualizationMode
from ..runtime.bake_targets import BakeTargets
from ..runtime.image_handle import ImageHandle
from ..runtime.runtime_visualization_bake import BakeVisualizationRuntime
from ..services.visibility_override import VisibilityOverride
from .material_display import DisplayMaterialService
from .material_override import MaterialOverrideService
from .preview_material import PreviewMaterialService
from .temp_collection import TempCollection
from .viewport import ViewportService

if TYPE_CHECKING:
    from ..bakers.base import BakerBase

TEMP_COLLECTION_NAME = "UBK_PREVIEW_VISUALIZATION"


def set_preview_enabled(value: bool, set_mode=False):
    from ..core.controller import BakeController

    project = BakeController.project(bpy.context)

    viz = project.visualization

    viz.refreshing = True
    viz.enabled_preview = value
    if set_mode:
        viz.mode = "PREVIEW"
    viz.refreshing = False


def set_display_enabled(value: bool, set_mode=False):
    from ..core.controller import BakeController

    project = BakeController.project(bpy.context)

    viz = project.visualization

    viz.refreshing = True
    viz.enabled_display = value
    if set_mode:
        viz.mode = "DISPLAY"
    viz.refreshing = False


def _resolve_display_color_attribute_name(bake_group, baker, scene) -> str:
    from ..output.output_tokens import resolve_color_attribute_name

    return resolve_color_attribute_name(bake_group, baker, scene)


def update_visualization(self, context):
    from ..core.controller import BakeController

    project = BakeController.project(context)

    viz = project.visualization

    if viz.refreshing:
        return

    if project is None:
        LOG.warning("Project not found")
        return

    bake_group = BakeController.active_bake_group(context)

    if bake_group is None:
        LOG.warning("Bake Group not found")
        return

    baker = BakeController.active_baker(context)

    if baker is None:
        LOG.warning("Baker not found")
        BakeVisualizationService.disable()

        return

    # possibly need to refresh only when preview or display is ON:
    # (viz.enabled_preview or viz.enabled_display) and
    if viz.baker_idx != bake_group.active_baker_index:
        viz.baker_idx = bake_group.active_baker_index
        producer = registry_baker[baker.baker]

        match BakeVisualizationService.mode():
            case BakeVisualizationMode.PREVIEW:
                if not producer.previewable:
                    BakeVisualizationService.disable()
                    viz.enabled_display = False
                    viz.enabled_preview = False
                    viz.mode = "NONE"
                    return

                data = PreviewData(
                    producer=producer,
                    bake_group_uuid=bake_group.uuid,
                    producer_uuid=baker.uuid,
                    bake_targets=bake_group.bake_targets,
                )
            case BakeVisualizationMode.DISPLAY:
                data = DisplayData(
                    bake_group_uuid=bake_group.uuid,
                    accumulated_uuid=baker.accumulated_uuid,
                    objects=[o.object for o in bake_group.target_objects],
                    producer=producer,
                    producer_uuid=baker.uuid,
                    color_attribute_name=(
                        _resolve_display_color_attribute_name(bake_group, baker, context.scene)
                        if bake_group.bake_target == "VERTEX_COLORS"
                        else None
                    ),
                )
            case BakeVisualizationMode.PREVIEW_CAGE:
                if BakeVisualizationService.projection_target() is None:
                    return
                data = PreviewData(
                    producer=producer,
                    bake_group_uuid=bake_group.uuid,
                    producer_uuid=baker.uuid,
                    mode=BakeVisualizationMode.PREVIEW_CAGE,
                    projection_target=BakeVisualizationService.projection_target(),
                    bake_targets=bake_group.bake_targets,
                )
            case _:
                return

        if not BakeVisualizationService.refresh(data):
            viz.enabled_display = False
            viz.enabled_preview = False
            viz.mode = "NONE"

        return

    elif not viz.enabled_preview and not viz.enabled_display:
        viz.mode = "NONE"
        BakeVisualizationService.disable()
        return

    producer = registry_baker[baker.baker]

    if viz.enabled_preview and viz.mode != "PREVIEW":
        LOG.debug("Enabling Preview")
        viz.refreshing = True
        viz.enabled_display = False
        viz.mode = "PREVIEW"

        data = PreviewData(
            producer=producer,
            bake_group_uuid=bake_group.uuid,
            producer_uuid=baker.uuid,
            bake_targets=bake_group.bake_targets,
        )

        BakeVisualizationService.enable_preview(data)

    elif viz.enabled_display and viz.mode != "DISPLAY":
        LOG.debug("Enabling Display")
        viz.refreshing = True
        viz.enabled_preview = False
        viz.mode = "DISPLAY"
        data = DisplayData(
            bake_group_uuid=bake_group.uuid,
            accumulated_uuid=baker.accumulated_uuid,
            objects=[o.object for o in bake_group.target_objects],
            producer=producer,
            producer_uuid=baker.uuid,
            color_attribute_name=(
                _resolve_display_color_attribute_name(bake_group, baker, context.scene)
                if bake_group.bake_target == "VERTEX_COLORS"
                else None
            ),
        )

        BakeVisualizationService.enable_display(data)

    viz.refreshing = False


@dataclass(slots=True, frozen=True)
class PreviewData:
    producer: BakerBase
    bake_group_uuid: str
    producer_uuid: str
    accumulated_uuid: str | None = None
    mode: BakeVisualizationMode = BakeVisualizationMode.PREVIEW
    projection_target: bpy.types.Object | None = None
    bake_targets: list[BakeTargets] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class DisplayData:
    bake_group_uuid: str
    accumulated_uuid: str | None
    objects: list[bpy.types.Object]
    producer: BakerBase
    producer_uuid: str | None = None
    color_attribute_name: str | None = None
    mode: BakeVisualizationMode = BakeVisualizationMode.DISPLAY
    # bake_group_objects: list[bpy.types.Object] = field(default_factory=list)


class BakeVisualizationService:
    _runtime: BakeVisualizationRuntime | None = None

    # ---------------------------------------------------------
    # State
    # ---------------------------------------------------------

    @classmethod
    def is_active(cls) -> bool:
        return cls._runtime is not None and cls._runtime.active

    @classmethod
    def mode(cls) -> BakeVisualizationMode | None:

        if cls._runtime is None:
            return None

        return cls._runtime.mode

    @classmethod
    def _ensure_runtime(cls):
        if cls._runtime is None:
            from ..runtime.runtime_manager import RuntimeManager

            runtime = RuntimeManager.current(bpy.context)
            cls._runtime = runtime.bake_visualization

    @classmethod
    def projection_target(cls) -> bpy.types.Object | None:
        cls._ensure_runtime()
        if cls._runtime is None:
            return

        return cls._runtime.projection_target

    # ---------------------------------------------------------
    # Preview
    # ---------------------------------------------------------

    @classmethod
    def enable_preview(cls, data: PreviewData):
        cls._ensure_runtime()
        if cls.is_active():
            cls.disable(set_display_property=False)

        cls._begin(data)

        # Cycles
        bpy.context.scene.render.engine = "CYCLES"

        ViewportService.set_rendered(data.producer.viewport_render_pass, data.producer.color_management_info)

    # ---------------------------------------------------------
    # Display
    # ---------------------------------------------------------

    @classmethod
    def _get_image(cls, bake_group_uuid: str, baker_uuid: str) -> bpy.types.Image | None:
        handle = cls._get_image_handle(bake_group_uuid, baker_uuid)

        if handle is None:
            return None

        image = handle.image()

        return image

    @staticmethod
    def _get_image_handle(bake_group_uuid: str, baker_uuid: str) -> ImageHandle | None:
        from ..runtime.runtime_manager import RuntimeManager

        runtime = RuntimeManager.current(bpy.context)

        handles = runtime.provider.get_producer_image(bake_group_uuid=bake_group_uuid, producer_uuid=baker_uuid)

        if handles is None:
            return

        if len(handles) > 1:
            LOG.warning(f"{len(handles)} handles found.")

        return handles[0]

    @classmethod
    def enable_display(cls, data: DisplayData):
        cls._ensure_runtime()

        if cls.is_active():
            cls.disable(set_display_property=False)

        cls._begin(data)

        if data.color_attribute_name is not None:
            cls._set_color_attribute_display(data)
            ViewportService.set_vertex_color()
        else:
            ViewportService.set_texture()

    @classmethod
    def _set_color_attribute_display(cls, data: DisplayData) -> None:
        if cls._runtime is None:
            return

        missing = []
        for obj in data.objects:
            if obj is None or obj.type != "MESH":
                continue

            attributes = obj.data.color_attributes
            previous = attributes.active_color
            cls._runtime.active_color_attributes[obj.name] = (
                previous.name if previous else None,
                attributes.active_color_index,
            )

            attribute = attributes.get(data.color_attribute_name)
            if attribute is None:
                missing.append(obj.name)
                continue

            try:
                attributes.active_color = attribute
            except (AttributeError, TypeError, ValueError):
                attributes.active_color_index = list(attributes).index(attribute)

        if missing:
            LOG.warning(
                f"Color attribute '{data.color_attribute_name}' is missing on: " + ", ".join(missing),
                display_in_ui=True,
            )

    # ---------------------------------------------------------
    # Disable
    # ---------------------------------------------------------

    @classmethod
    def disable(cls, set_display_property: bool = True):

        if not cls.is_active() or cls._runtime is None:
            return

        LOG.debug("Disabling Visualization")

        try:
            cls._revert_object_visibility()
            cls._cleanup_temp_collection()
            cls._revert_image_colorspace()

            MaterialOverrideService.restore(cls._runtime.material_snapshots)
            cls._restore_active_color_attributes()
            ViewportService.restore(cls._runtime)
            cls._runtime.revert_temp_objects()

        finally:
            cls._runtime.clear()
            PreviewMaterialService.clear()
            if set_display_property:
                from ..core.controller import BakeController

                project = BakeController.project(bpy.context)
                viz = project.visualization
                viz.refreshing = True
                viz.enabled_display = False
                viz.enabled_preview = False
                viz.mode = "NONE"
                viz.refreshing = False

    @classmethod
    def _restore_active_color_attributes(cls) -> None:
        if cls._runtime is None:
            return

        for object_name, (attribute_name, previous_index) in cls._runtime.active_color_attributes.items():
            obj = bpy.data.objects.get(object_name)
            if obj is None or obj.type != "MESH":
                continue

            attributes = obj.data.color_attributes
            attribute = attributes.get(attribute_name) if attribute_name else None
            if attribute is not None:
                try:
                    attributes.active_color = attribute
                    continue
                except (AttributeError, TypeError, ValueError):
                    attributes.active_color_index = list(attributes).index(attribute)
                    continue

            if len(attributes) == 0:
                continue
            attributes.active_color_index = min(previous_index, len(attributes) - 1)

    @classmethod
    def _revert_image_colorspace(cls):
        if not cls.is_active() or cls._runtime is None:
            return

        if cls._runtime.active_image_handle is not None:
            colorspace = cls._runtime.active_image_handle._output_settings.color.colorspace
            bake_group_uuid = cls._runtime.bake_group_uuid
            accumulated_uuid = cls._runtime.accumulated_uuid
            if bake_group_uuid is not None and accumulated_uuid is not None:
                image = cls._get_image(bake_group_uuid, accumulated_uuid)
                if image is not None and image.image is not None:
                    image.image.colorspace_settings.name = colorspace

    # ---------------------------------------------------------
    # Refresh
    # ---------------------------------------------------------

    @classmethod
    def refresh(cls, data: DisplayData | PreviewData) -> bool:

        if not cls.is_active():
            return False

        LOG.debug("Refresh Visualization")

        match cls.mode():
            case BakeVisualizationMode.PREVIEW:
                if not isinstance(data, PreviewData):
                    return False

                cls.disable(set_display_property=False)

                cls.enable_preview(data)

            case BakeVisualizationMode.PREVIEW_CAGE:
                if not isinstance(data, PreviewData):
                    return False

                cls.disable(set_display_property=False)

                cls.enable_preview(data)

            case BakeVisualizationMode.DISPLAY:
                if not isinstance(data, DisplayData):
                    return False

                cls.disable(set_display_property=False)

                if data.color_attribute_name is None:
                    if (
                        data.accumulated_uuid is None
                        or cls._get_image_handle(data.bake_group_uuid, data.accumulated_uuid) is None
                    ):
                        return False

                cls.enable_display(data)

        return True

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @classmethod
    def _begin(cls, data: PreviewData | DisplayData) -> None:
        # NOTE: Refresh all Collection Source before preview
        from ..core.controller import BakeController
        from ..services.project import ProjectService

        bake_group = BakeController.get_bake_group_from_uuid(data.bake_group_uuid)
        if bake_group is not None:
            for target in bake_group.target_objects:
                ProjectService.refresh_all_source_collection_objects(bpy.context, target)

        if cls._runtime is None:
            return

        # If another visualization is already active,
        # restore it first.

        if cls._runtime.active:
            cls.disable(set_display_property=False)

        # from ..services.visualization_cage import CageVisualizationService
        #
        # CageVisualizationService.disable()

        bake_targets = []
        if isinstance(data, PreviewData):
            for bt in data.bake_targets:
                bake_targets += [t.name for t in bt.bake_targets]

        cls._runtime.begin(
            mode=data.mode,
            producer=data.producer,
            bake_group_uuid=data.bake_group_uuid,
            producer_uuid=data.producer_uuid,
            accumulated_uuid=data.accumulated_uuid,
            objects=[o.name for o in data.objects] if isinstance(data, DisplayData) else [],
            projection_target=data.projection_target.name
            if isinstance(data, PreviewData) and data.projection_target is not None
            else None,
            bake_group_targets=bake_targets,
        )

        cls._capture_state(data)

    @classmethod
    def _capture_state(cls, data: PreviewData | DisplayData) -> None:
        LOG.debug("Capture State")
        if cls._runtime is None:
            return

        scenes = ViewportService.capture_state()

        for scene_name, scene_state in scenes.scenes.items():
            cls._runtime.set_scene_state(
                scene_name,
                scene_state,
            )

        if isinstance(data, PreviewData):
            cls._runtime.set_object_visibilities(cls._prepare_objects_preview_visibility([data.projection_target]))
            cls._runtime.set_temp_collection(cls._prepare_temp_collection())
            cls._create_temp_collection()

            if data.producer.clear_preview_material:
                source_material = bpy.data.materials.new(name="UBK_SOURCE_MATERIAL")
                temp_objects = data.producer.configure_preview(source_material, data.bake_targets)

                cls._runtime.set_temp_objects(temp_objects)

                bake_targets = cls._runtime.bake_targets if cls._runtime.bake_targets is not None else data.bake_targets
                bake_target_objects = []

                for bt in bake_targets:
                    bake_target_objects += bt.bake_targets

                if PreviewData.projection_target is None and data.mode == BakeVisualizationMode.PREVIEW_CAGE:
                    raise RuntimeError("Cage Projection Target is None")
                elif data.projection_target is not None and data.mode == BakeVisualizationMode.PREVIEW_CAGE:
                    mat_override_objects = [o for o in bake_target_objects if o != data.projection_target]
                else:
                    mat_override_objects = bake_target_objects

                snapshots = MaterialOverrideService.apply(mat_override_objects, source_material, inject=True)

                snapshots[0].temporary_material_names.append(source_material.name)

                cls._runtime.set_material_snapshots(snapshots)

            cls._set_object_visibility()
            cls._runtime.set_active_producer(data.producer)
            cls._runtime.refresh_baker_settings()

        else:
            cls._runtime.set_active_producer(data.producer)

            cls._runtime.set_object_visibilities(cls._prepare_objects_display_visibility())
            cls._set_object_visibility()

            if data.color_attribute_name is not None:
                return

            # Image display retains the existing material override workflow.
            material = DisplayMaterialService.get_or_create()
            cls._runtime.set_temp_collection(cls._prepare_temp_collection())
            cls._create_temp_collection()

            handle = cls._get_image_handle(data.bake_group_uuid, data.accumulated_uuid)
            if handle is None:
                return

            handle.reload()
            image = handle.image()

            if image is None or image.image is None:
                return

            DisplayMaterialService.set_image(material, image.image, data.producer.image_colorspace)

            cls._runtime.set_active_image_handle(handle)
            cls._runtime.set_material_snapshots(MaterialOverrideService.apply(data.objects, material))

    @classmethod
    def _prepare_temp_collection(cls) -> TempCollection:

        from ..core.controller import BakeController

        bake_group = BakeController.active_bake_group(bpy.context)
        if bake_group is None:
            raise RuntimeError("No active Bake Group")

        objects = []
        for target in bake_group.target_objects:
            if target.have_source:
                objects += target.source_object_list

            if target.object is None:
                continue

            objects.append(target.object)

        collection = TempCollection(TEMP_COLLECTION_NAME, objects)

        return collection

    @classmethod
    def _prepare_objects_preview_visibility(
        cls, overriden_objects: list[bpy.types.Object] | None = None
    ) -> list[VisibilityOverride]:

        from ..core.controller import BakeController

        overrides = []
        if overriden_objects is None:
            overriden_objects = []
        bake_group = BakeController.active_bake_group(bpy.context)
        if bake_group is None:
            raise RuntimeError("No active Bake Group")

        for target in bake_group.target_objects:
            if not target.have_source:
                visibility_override = VisibilityOverride(
                    target.object,
                    viewport=True,
                    show=True,
                    visible_camera=True,
                    visible_diffuse=True,
                    visible_glossy=True,
                    visible_transmission=True,
                    visible_volume_scatter=True,
                    visible_shadow=True,
                )
                overrides.append(visibility_override)
                overriden_objects.append(target.object)
                continue

            visibility_override = VisibilityOverride(target.object, viewport=False)
            overrides.append(visibility_override)
            overriden_objects.append(target.object)
            overriden_objects.append(target.settings_cage.cage_object)

            for source in target.source_object_list:
                visibility_override = VisibilityOverride(
                    source,
                    viewport=True,
                    show=True,
                    visible_camera=True,
                    visible_diffuse=True,
                    visible_glossy=True,
                    visible_transmission=True,
                    visible_volume_scatter=True,
                    visible_shadow=True,
                )
                overrides.append(visibility_override)
                overriden_objects.append(source)

        for o in bpy.context.scene.objects:
            if o in overriden_objects:
                continue

            visibility_override = VisibilityOverride(
                obj=o,
                viewport=False,
            )

            overrides.append(visibility_override)

        return overrides

    @classmethod
    def _prepare_objects_display_visibility(cls) -> list[VisibilityOverride]:

        from ..core.controller import BakeController

        overrides = []
        overriden_objects = []
        bake_group = BakeController.active_bake_group(bpy.context)
        if bake_group is None:
            raise RuntimeError("No active Bake Group")

        for target in bake_group.target_objects:
            visibility_override = VisibilityOverride(target.object, viewport=True, show=True)
            overrides.append(visibility_override)
            overriden_objects.append(target.object)

            for source in target.source_object_list:
                visibility_override = VisibilityOverride(source, viewport=False, show=False)
                overrides.append(visibility_override)
                overriden_objects.append(source)

        for o in bpy.context.scene.objects:
            if o in overriden_objects:
                continue

            visibility_override = VisibilityOverride(
                obj=o,
                viewport=False,
            )

            overrides.append(visibility_override)

        return overrides

    @classmethod
    def _set_object_visibility(cls):
        if cls._runtime is None:
            return

        for ov in cls._runtime.object_visibilities:
            ov.set_visibility()

    @classmethod
    def _revert_object_visibility(cls):
        if cls._runtime is None:
            return

        for ov in cls._runtime.object_visibilities:
            ov.revert_visibility()

    @classmethod
    def _create_temp_collection(cls):
        if cls._runtime is None or cls._runtime.temp_collection is None:
            return

        cls._runtime.temp_collection.create()

    @classmethod
    def _cleanup_temp_collection(cls):
        if cls._runtime is None or cls._runtime.temp_collection is None:
            return

        cls._runtime.temp_collection.cleanup()
