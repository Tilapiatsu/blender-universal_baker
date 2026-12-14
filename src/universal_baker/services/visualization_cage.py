from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from mathutils import Color

from ..constant import (
    BAKE_CLIPPING_PREVIEW_ASSET_PATH,
    BAKE_PORTAL_PREVIEW_ASSET_PATH,
    BAKE_PROJECTION_CAGE_PATH,
    LOG,
)
from ..core.registry_baker import registry_baker
from ..enum.visualization import BakeVisualizationMode
from ..resources.asset_external import AssetExtrenal
from ..runtime.bake_objects import BakeObjects
from ..runtime.runtime_visualization_cage import (
    CageEditMode,
    CageVisualizationRuntime,
)
from .asset_external_setup import AssetExternalCageClippingSetup, AssetExternalCagePortalSetup
from .gpu_udim_atlas import GPUUdimAtlas
from .material_display import DisplayMaterialService
from .material_override import MaterialOverrideService
from .temp_collection import TempCollection
from .visibility_override import VisibilityOverride
from .visualization_bake import BakeVisualizationService, PreviewData

if TYPE_CHECKING:
    from ..properties.object import UBK_TargetObject

LOG_SCOPE = "Cage Visualization"
TEMP_COLLECTION_NAME = "UBK_CAGE_VISUALIZATION"
TMP_TAG = "ubk_tmp_session"
_disable_pending = False
_undo_refresh_timer_registered = False
_orphan_restore: dict | None = None  # names-only data used to repair the scene after an abandoned session


def _deferred_disable():
    global _disable_pending
    _disable_pending = False

    runtime = CageVisualizationService._runtime
    if runtime is None or not runtime.active:
        return

    cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None

    # The user (or _enter_mode) went back into a paint mode: nothing to do.
    if cage is not None and cage.mode != "OBJECT":
        return

    try:
        CageVisualizationService.disable()
    except Exception as exc:
        LOG.error(f"Failed to disable cage visualization: {exc}")

    return  # run once


def request_disable():
    global _disable_pending
    if _disable_pending:
        return
    _disable_pending = True
    bpy.app.timers.register(_deferred_disable, first_interval=0.0)


def _refreshing_dec(func):
    def wrapper(self, context):
        if self.refreshing:
            return
        self.refreshing = True
        func(self, context)
        self.refreshing = False

    return wrapper


def set_edit_cage(value: bool):
    from ..core.controller import BakeController

    project = BakeController.project(bpy.context)
    if project is None:
        return

    visualization = project.visualization

    visualization.cage_edit = value


def set_edit_skew(value: bool):
    from ..core.controller import BakeController

    project = BakeController.project(bpy.context)
    if project is None:
        return

    visualization = project.visualization

    visualization.skew_edit = value


def set_bake_preview(value: bool):
    from ..core.controller import BakeController

    project = BakeController.project(bpy.context)
    if project is None:
        return

    visualization = project.visualization

    visualization.preview_bake = value


def update_cage_color(self, context):
    CageVisualizationService._update_cage_color()
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


@_refreshing_dec
def update_edit_skew(self, context):
    from ..core.controller import BakeController

    target = BakeController.active_target_object(context)
    project = BakeController.project(context)

    skew_cage = project.visualization.skew_edit

    if skew_cage:
        if target is None:
            skew_cage = False
            return

        project.visualization.cage_edit = False

        if not CageVisualizationService.enable_skew_edit(target, project.visualization.preview_bake):
            skew_cage = False

    else:
        CageVisualizationService.disable()


@_refreshing_dec
def update_edit_cage(self, context):
    from ..core.controller import BakeController

    target = BakeController.active_target_object(context)
    project = BakeController.project(context)

    edit_cage = project.visualization.cage_edit

    if edit_cage:
        if target is None:
            edit_cage = False
            return

        project.visualization.skew_edit = False

        if not CageVisualizationService.enable_cage_edit(target, project.visualization.preview_bake):
            edit_cage = False

    else:
        CageVisualizationService.disable()


@_refreshing_dec
def update_preview_bake(self, context):
    from ..core.controller import BakeController

    target = BakeController.active_target_object(context)
    project = BakeController.project(context)

    preview_bake = project.visualization.preview_bake

    if preview_bake:
        if target is None:
            preview_bake = False
            return

        if not CageVisualizationService.enable_bake_preview(target):
            preview_bake = False

    else:
        CageVisualizationService.disable_bake_preview()


def update_active_target(self, context):
    from ..core.controller import BakeController

    project = BakeController.project(context)

    target = BakeController.active_target_object(context)

    if target is None:
        return

    previous_mode = "OBJECT"

    if bpy.context.mode != "OBJECT":
        previous_mode = bpy.context.mode

        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except RuntimeError:
            pass

    bpy.ops.object.select_all(action="DESELECT")
    target.object.select_set(True)

    if not target.have_source:
        CageVisualizationService.disable()
        return

    preview_bake = project.visualization.preview_bake

    if not CageVisualizationService.is_active():
        return

    CageVisualizationService.refresh(target, preview_bake)

    try:
        bpy.ops.object.mode_set(mode=previous_mode)
    except RuntimeError:
        pass


def update_active_source(self, context):
    from ..core.controller import BakeController

    source = BakeController.active_source_object(context)

    if source is None:
        return

    bpy.ops.object.select_all(action="DESELECT")
    if source.use_collection:
        return
    source.object.select_set(True)


def exit_weight_paint_callback(obj, mode):
    try:
        safe_obj = getattr(obj, mode)

        if safe_obj == "OBJECT":
            request_disable()

    except ReferenceError:
        return


class CageVisualizationError(RuntimeError):
    """Base exception for Cage Visualization errors."""


class CageVisualizationService:
    """
    Handles interactive visualization of a bake cage.

    Responsibilities:

        - acquire the cage
        - capture/restore visibility
        - show sources
        - hide targets
        - draw the cage through the GPU API
        - enter weight paint mode
        - refresh when the active target changes
        - restore Blender state on disable

    Collision detection is intentionally not part of MVP 1.
    """

    _runtime: CageVisualizationRuntime | None = None
    _cage_color: tuple[float, float, float, float] = (
        0.05,
        0.65,
        1.0,
        0.25,
    )

    # ---------------------------------------------------------
    # Configuration
    # ---------------------------------------------------------

    LINE_WIDTH = 2.0

    MSGBUS_OWNER = object()

    @classmethod
    def surface_color_skew(cls) -> tuple[float, float, float, float]:
        return (cls._cage_color[0], cls._cage_color[1], cls._cage_color[2], cls._cage_color[3] * 0.8)

    @classmethod
    def surface_color_corrected(cls) -> tuple[float, float, float, float]:
        return (cls._cage_color[2], cls._cage_color[0], cls._cage_color[1], cls._cage_color[3] * 0.8)

    @classmethod
    def surface_color_error(cls) -> tuple[float, float, float, float]:
        return (1.0, 0, 0, 0.9)

    @classmethod
    def wire_color(cls) -> tuple[float, float, float, float]:
        return cls._cage_color

    # ---------------------------------------------------------
    # Runtime
    # ---------------------------------------------------------

    @classmethod
    def _ensure_runtime(cls):
        if cls._runtime is None:
            from ..runtime.runtime_manager import RuntimeManager

            runtime = RuntimeManager.current(bpy.context)
            cls._runtime = runtime.cage_visualization

        return cls._runtime

    @classmethod
    def is_active(cls) -> bool:
        return cls._runtime is not None and cls._runtime.active

    @classmethod
    def runtime(cls) -> CageVisualizationRuntime | None:
        return cls._runtime

    # ---------------------------------------------------------
    # Enable
    # ---------------------------------------------------------
    # TODO: Need to create way to enable the cage display, while dragging, and hide it after releasing

    @classmethod
    def enable(
        cls,
        target: UBK_TargetObject,
        cage_edit_mode: CageEditMode,
        preview_bake: bool = False,
    ) -> bool:
        """
        Enable cage visualization for target.

        Returns False if the target cannot be visualized.
        """
        if cage_edit_mode == CageEditMode.NONE:
            return False

        if target is None or target.object is None:
            LOG.warning("Cannot visualize cage: target object is missing", display_in_ui=True)
            return False

        if not cls._target_uses_cage(target):
            LOG.debug(f"Cage visualization ignored for {target.object.name}: cage disabled", display_in_ui=True)
            return False

        if cls.is_active():
            cls.disable(disable_property=False)

        if not cls._check_valid_uv_layer(target):
            return False

        LOG.debug(f"Enabling Cage Visualization | {target.object.name}")
        from ..services.visualization_bake import BakeVisualizationService

        BakeVisualizationService.disable()

        runtime = cls._ensure_runtime()

        cage = cls._acquire_cage(target)

        if cage is None:
            LOG.warning(f"Unable to acquire cage for {target.object.name}")
            return False

        bake_objects = BakeObjects(
            target_object=target.object,
            target_original=target.object,
            cage_object=cage,
            is_cage_generated=True,
            source_objects=target.enabled_source_object_list,
        )

        asset_portal = AssetExtrenal(filepath=BAKE_PORTAL_PREVIEW_ASSET_PATH)
        asset_projection_cage = AssetExtrenal(filepath=BAKE_PROJECTION_CAGE_PATH)

        try:
            runtime.cage_asset_setup = AssetExternalCagePortalSetup.prepare(
                asset_portal,
                asset_projection_cage,
                bake_objects,
                target.uv_layer,
                target.settings_cage.cage_extrusion,
                target.settings_cage.skew_image,
            )

            if runtime.cage_asset_setup is None or runtime.cage_asset_setup.object_offset_edit is None:
                raise CageVisualizationError("Cage asset preparation did not produce an edit offset")

            runtime.cage_asset_setup.object_offset_edit.offset()

            runtime.begin(
                target_uuid=target.uuid,
                target_name=target.object.name,
                cage_name=cage.name,
                cage_edit_mode=cage_edit_mode,
                uv_layer=target.uv_layer,
            )

            cls._update_cage_color()
            cls._capture_cage_state(target, cage)
            cls._create_temporary_collection(
                [
                    runtime.cage_asset_setup.target,
                    cage,
                    runtime.cage_asset_setup.projection_target,
                    runtime.cage_asset_setup.projection_cage,
                ]
                + bake_objects.source_objects
            )
            cls._configure_visibility()
            cls._configure_cage(target, cage_edit_mode)
            cls._create_gpu_resources(cage, target.uv_layer, target.settings_cage.skew_image)
            cls._register_draw_handler()
            cls._register_depsgraph_handler(cage)
            cls._seal_session()

            if preview_bake:
                cls.enable_bake_preview(target)

            return True

        except Exception as exc:
            LOG.error(f"Failed to enable Cage Visualization: {exc}", display_in_ui=True)
            asset_setup = runtime.cage_asset_setup
            clipping_setup = runtime.cage_clipping_setup

            # disable() only performs teardown for an active runtime. If setup
            # failed before begin(), release the partially acquired resources
            # directly. AssetSetup cleanup is run in finally in either case.
            try:
                if runtime.active:
                    cls.disable(disable_property=False)
                else:
                    cls._remove_depsgraph_handler()
                    cls._remove_draw_handler()
                    cls._release_gpu_resources()
                    cls._cleanup_temporary_collection()
                    cls._restore_visibility()
            except Exception as cleanup_exc:
                LOG.error(
                    f"Cage visualization rollback failed: {cleanup_exc}",
                    display_in_ui=True,
                )
            finally:
                for setup in (clipping_setup, asset_setup):
                    if setup is None:
                        continue
                    try:
                        setup.cleanup()
                    except Exception as cleanup_exc:
                        LOG.error(
                            f"External asset rollback failed: {cleanup_exc}",
                            display_in_ui=True,
                        )
                runtime.clear()

            return False

    @classmethod
    def enable_cage_edit(cls, target: UBK_TargetObject, preview_bake: bool = False) -> bool:
        if not cls.enable(target, CageEditMode.EDIT, preview_bake):
            return False

        runtime = cls._ensure_runtime()
        cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None
        if cage is None:
            cls.disable(disable_property=False)
            return False

        try:
            cls._enter_mode(cage, "WEIGHT_PAINT")
            if cage.mode != "WEIGHT_PAINT":
                raise CageVisualizationError("Blender did not enter Weight Paint mode")
        except Exception as exc:
            LOG.error(f"Unable to enter cage Weight Paint mode: {exc}", display_in_ui=True)
            cls.disable(disable_property=False)
            return False

        return True

    @classmethod
    def _disable_cage_edit(cls):
        pass

    @classmethod
    def _configure_cage(cls, target: UBK_TargetObject, cage_edit_mode: CageEditMode) -> None:
        from .cage_object import CageObjectService

        CageObjectService._apply_modifier_parameters(target, cage_edit_mode)

    @classmethod
    def enable_bake_preview(cls, target: UBK_TargetObject) -> None:
        # ISSUE: In bake preview mode, the proper view transform is not loaded correctly
        # ISSUE: In Bake preview switching baker updates the preview properly, but selecting the selected baker again
        # disable the preview and I want to prevent that
        # ISSUE: Sometime Crash when ctrl + z in bake preview mode

        # ISSUE: Enable Bake Preview is currently broken only in Edit Cage mode. Edit Skew is fine

        from ..core.controller import BakeController

        bake_group = BakeController.active_bake_group(bpy.context)

        if bake_group is None:
            LOG.warning("Bake Group not found")
            return

        active_baker = BakeController.active_baker(bpy.context)

        if active_baker is None:
            return

        producer = registry_baker[active_baker.baker]

        runtime = cls._ensure_runtime()
        if (
            runtime.cage_asset_setup is None
            or runtime.cage_asset_setup.object_offset_edit is None
            or runtime.cage_asset_setup.object_offset_preview is None
        ):
            raise ReferenceError("Projection Target is None")

        runtime.cage_asset_setup.object_offset_edit.revert()
        runtime.cage_asset_setup.object_offset_preview.offset()

        data = PreviewData(
            producer=producer,
            bake_group_uuid=bake_group.uuid,
            producer_uuid=active_baker.uuid,
            mode=BakeVisualizationMode.PREVIEW_CAGE,
            projection_target=runtime.cage_asset_setup.projection_target,
            bake_targets=bake_group.bake_targets,
        )

        LOG.info("Enabling Bake Preview")
        BakeVisualizationService.enable_preview(data)

        cage = runtime.cage_asset_setup.cage

        if cage is None:
            LOG.error("Cage not found")
            return

        asset_clipping = AssetExtrenal(filepath=BAKE_CLIPPING_PREVIEW_ASSET_PATH)

        bake_objects = BakeObjects(
            target_object=target.object,
            target_original=target.object,
            cage_object=cage,
            is_cage_generated=True,
            source_objects=target.enabled_source_object_list,
        )
        runtime.cage_clipping_setup = AssetExternalCageClippingSetup.prepare(
            asset_clipping,
            bake_objects,
            target.settings_cage.max_ray_distance,
        )

        cls._seal_session()

        if cls._resolve_runtime_skew_image() is not None:
            cls._link_skew_image_to_material(cage)

    @classmethod
    def enable_skew_edit(cls, target: UBK_TargetObject, preview_bake: bool = False) -> bool:
        if not cls._check_valid_uv_layer(target):
            return False

        # Always resolve the image before building the visualization. The
        # correction-enabled flag is not a reliable indication that its RNA
        # pointer survived undo/redo or a previous edit session. Acquisition
        # reuses the named datablock when it already exists.
        try:
            skew_image = cls._acquire_skew_image(target)
        except Exception as exc:
            LOG.error(f"Unable to acquire a valid skew image: {exc}", display_in_ui=True)
            return False

        skew_image_name = skew_image.name

        if not cls.enable(target, CageEditMode.SKEW, preview_bake):
            return False

        runtime = cls._ensure_runtime()
        # enable() initializes/clears runtime state. Establish the persistent
        # image identity only after that lifecycle boundary.
        skew_image = bpy.data.images.get(skew_image_name)
        if skew_image is None:
            LOG.error("Skew image datablock disappeared during cage setup", display_in_ui=True)
            cls.disable(disable_property=False)
            return False
        target.settings_cage.skew_image = skew_image
        skew_image.use_fake_user = True
        runtime.skew_image_datablock_name = skew_image.name
        cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None
        if cage is None:
            cls.disable(disable_property=False)
            return False

        try:
            cls._link_skew_image_to_material(cage)
            cls._set_skew_image_active()
            cls._display_skew_image()
            cls._enter_mode(cage, "TEXTURE_PAINT")
            if cage.mode != "TEXTURE_PAINT":
                raise CageVisualizationError("Blender did not enter Texture Paint mode")
            bpy.context.tool_settings.image_paint.unified_paint_settings.color = Color((1, 1, 1))
            bpy.context.tool_settings.image_paint.unified_paint_settings.secondary_color = Color((0, 0, 0))
        except Exception as exc:
            LOG.error(f"Unable to enter cage Texture Paint mode: {exc}", display_in_ui=True)
            cls.disable(disable_property=False)
            return False

        return True

    @classmethod
    def _disable_skew_edit(cls):
        runtime = cls._ensure_runtime()

        MaterialOverrideService.restore(runtime.skew_material_snapshots)

        # NOTE: Skew image have to be packed or it wont be saved
        # TODO: Image also have to be saved before the file is saved
        image = cls._resolve_runtime_skew_image()
        if image is not None:
            if "<UDIM>" in (image.filepath_raw or image.filepath):
                image.source = "TILED"
            image.pack()
            image.save()

    @classmethod
    def clear_skew_image(cls, target: UBK_TargetObject):
        target.settings_cage.skew_image = None

        image = cls._resolve_runtime_skew_image()

        if image is not None:
            bpy.data.images.remove(image)

    @staticmethod
    def _check_valid_uv_layer(target: UBK_TargetObject) -> bool:
        if not target.is_uv_layer_valid:
            LOG.critical(f"{target.object.name} doesn't have a uv layer named {target.uv_layer}", display_in_ui=True)
            set_edit_cage(False)
            set_edit_skew(False)
            set_bake_preview(False)

            return False

        return True

    # ---------------------------------------------------------
    # Skew
    # ---------------------------------------------------------
    @staticmethod
    def _get_skew_image_name(target: UBK_TargetObject) -> str:
        from .skew_image import SkewImageService

        return SkewImageService.image_name(target)

    @classmethod
    def _acquire_skew_image(cls, target_object: UBK_TargetObject) -> bpy.types.Image | None:
        from .skew_image import SkewImageService

        return SkewImageService.acquire(target_object)

    @classmethod
    def _link_skew_image_to_material(cls, cage: bpy.types.Object) -> bpy.types.Image:
        runtime = cls._ensure_runtime()
        image_name = runtime.skew_image_datablock_name or runtime.skew_image_name

        image = bpy.data.images.get(image_name)

        if image is None:
            LOG.error(f"Skew Image {image_name} is not created properly")
            raise ReferenceError(f"Skew Image {image_name} is not created properly")

        material = DisplayMaterialService.get_or_create()
        runtime.skew_material_name = material.name

        runtime.skew_material_snapshots = MaterialOverrideService.apply([cage], material)

        runtime.skew_image_datablock_name = image.name
        runtime.skew_image = None
        DisplayMaterialService.set_image(material, image, colorspace="Non-Color")
        LOG.debug(f"Image {image.name} Linked to Material {material.name}")

        return image

    @classmethod
    def _resolve_runtime_skew_image(cls) -> bpy.types.Image | None:
        """Resolve the skew image from bpy.data instead of retaining an RNA ref."""
        runtime = cls._runtime
        if runtime is None:
            return None

        name = runtime.skew_image_datablock_name
        if not name:
            # The target name is a deterministic fallback. This also covers
            # the interval between runtime.begin() and explicit image binding.
            name = runtime.skew_image_name

        if not name:
            try:
                if runtime.skew_image is not None:
                    name = runtime.skew_image.name
            except ReferenceError:
                name = None

        runtime.skew_image = None
        if not name:
            return None

        image = bpy.data.images.get(name)
        if image is not None:
            return image

        # Last-resort recovery from the active target's settings pointer. Never
        # retain that RNA wrapper: store its current datablock name instead.
        try:
            from ..core.controller import BakeController

            target = BakeController.get_target_object_from_uuid(runtime.target_uuid)
            candidate = target.settings_cage.skew_image if target is not None else None
            if candidate is not None:
                candidate_name = candidate.name
                image = bpy.data.images.get(candidate_name)
                if image is not None:
                    runtime.skew_image_datablock_name = image.name
                    return image

        except (ReferenceError, RuntimeError):
            pass
        return None

    @classmethod
    def _restore_skew_image_after_undo(cls) -> bool:
        """Rebind the skew image after Blender has rebuilt IDs during undo."""
        runtime = cls._runtime
        if runtime is None or runtime.cage_edit_mode != CageEditMode.SKEW:
            return True

        from ..core.controller import BakeController

        target = BakeController.get_target_object_from_uuid(runtime.target_uuid)
        if target is None:
            LOG.error("Unable to restore skew image: active target no longer exists")
            return False

        image = cls._resolve_runtime_skew_image()
        if image is None:
            try:
                cls._acquire_skew_image(target)
            except Exception as exc:
                LOG.error(f"Unable to reacquire skew image after undo: {exc}")
                return False

            image = target.settings_cage.skew_image
            if image is None:
                return False

        try:
            image.use_fake_user = True
            # Undo may have reverted the pointer assignment even when the ID
            # itself survived thanks to its fake user. Rebind the property.
            if target.settings_cage.skew_image != image:
                target.settings_cage.skew_image = image
            runtime.skew_image_datablock_name = image.name
            runtime.skew_image = None

            # Rebind the existing display material without taking a second
            # material snapshot (which would snapshot our own override).
            material = bpy.data.materials.get(runtime.skew_material_name) if runtime.skew_material_name else None
            if material is not None:
                DisplayMaterialService.set_image(material, image, colorspace="Non-Color")
            return True
        except (ReferenceError, RuntimeError) as exc:
            LOG.error(f"Unable to rebind skew image after undo: {exc}")
            return False

    @classmethod
    def _set_skew_image_active(cls):
        pass

    @classmethod
    def _display_skew_image(cls):
        pass

    @classmethod
    def _enter_mode(
        cls,
        cage: bpy.types.Object,
        mode: str,
    ):
        # The actual cage object must be active even though
        # the GPU visualization is what the user sees.

        if bpy.context.mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except RuntimeError:
                pass

        bpy.ops.object.select_all(action="DESELECT")

        cage.hide_set(False)
        cage.select_set(True)

        bpy.context.view_layer.objects.active = cage

        try:
            bpy.ops.object.mode_set(mode=mode)
            cage.hide_set(True)
            runtime = cls._ensure_runtime()
            if runtime is None:
                return
            # bpy.context.scene.tool_settings.image_paint.mode = "IMAGE"
            # bpy.context.scene.tool_settings.image_paint.canvas = runtime.skew_image

        except RuntimeError as exc:
            LOG.warning(f"Unable to enter Texture Paint mode for cage {cage.name}: {exc}")

    # ---------------------------------------------------------
    # Disable
    # ---------------------------------------------------------

    @classmethod
    def disable(cls, disable_property=True, disable_bake_preview=True) -> None:
        """
        Disable cage visualization and restore Blender state.

        This method is intentionally idempotent.
        """
        runtime = cls._runtime

        if runtime is None or not runtime.active:
            return

        match runtime.cage_edit_mode:
            case CageEditMode.EDIT:
                cls._disable_cage_edit()
            case CageEditMode.SKEW:
                cls._disable_skew_edit()
            case _:
                pass

        LOG.debug("Disabling Cage Visualization")

        try:
            cls._revert_cage_configuration()
            if disable_bake_preview:
                cls.disable_bake_preview()
            cls._remove_depsgraph_handler()
            cls._remove_draw_handler()
            cls._release_gpu_resources()
            cls._restore_mode_and_active_object()
            cls._restore_visibility()
            cls._cleanup_temporary_collection()
            cls._cleanup_cage_asset_setup()

        except Exception:
            raise CageVisualizationError("Failed while restoring Cage Visualization")

        finally:
            # Handler cleanup must not depend on the success of the restoration
            # steps above. In particular, never leave undo callbacks attached to
            # a runtime that has already been cleared.
            for cleanup in (
                cls._remove_depsgraph_handler,
                cls._remove_draw_handler,
            ):
                try:
                    cleanup()
                except Exception as cleanup_exc:
                    LOG.error(f"Cage handler cleanup failed: {cleanup_exc}")

            cls._safe(cls._scavenge_tagged)
            runtime.clear()

            if disable_property:
                set_edit_cage(False)
                set_edit_skew(False)
                set_bake_preview(False)

    @classmethod
    def _revert_cage_configuration(cls) -> None:
        runtime = cls._runtime
        if runtime is None or not runtime.active:
            return

        if runtime.target_uuid is None:
            return

        from ..core.controller import BakeController

        target = BakeController.get_target_object_from_uuid(runtime.target_uuid)

        if target is None:
            return

        from .cage_object import CageObjectService

        CageObjectService._apply_modifier_parameters(target, CageEditMode.NONE)

    @classmethod
    def disable_bake_preview(
        cls,
    ) -> None:
        runtime = cls._runtime
        if runtime is None or not runtime.active:
            return

        if (
            runtime.cage_asset_setup is None
            or runtime.cage_asset_setup.object_offset_edit is None
            or runtime.cage_asset_setup.object_offset_preview is None
        ):
            raise ReferenceError("Projection Target is None")

        runtime.cage_asset_setup.object_offset_preview.revert()
        runtime.cage_asset_setup.object_offset_edit.offset()

        BakeVisualizationService.disable()

        cls._cleanup_cage_clipping_setup()

    # ---------------------------------------------------------
    # Refresh
    # ---------------------------------------------------------
    @classmethod
    def refresh(cls, target: UBK_TargetObject | None, preview_bake: bool = False) -> bool:
        """
        Refresh the cage visualization for a new active target.

        If the new target does not use a cage, visualization is
        disabled.
        """
        runtime = cls._ensure_runtime()
        edit_mode = runtime.cage_edit_mode

        if not cls.is_active():
            if target is None:
                return False

            return cls.enable(target, runtime.cage_edit_mode, preview_bake)

        if target is None:
            cls.disable_bake_preview()
            cls.disable()
            return False

        if not cls._target_uses_cage(target):
            cls.disable_bake_preview()
            cls.disable()
            return False

        if runtime.target_uuid == target.uuid:
            return True

        LOG.debug(f"Refreshing Cage Visualization | {runtime.target_name} -> {target.object.name}")

        cls.disable(disable_property=target.settings_cage.cage_mode == "OBJECT", disable_bake_preview=preview_bake)

        if target.settings_cage.cage_mode == "GENERATED":
            match edit_mode:
                case CageEditMode.EDIT:
                    cls.enable_cage_edit(target, preview_bake)
                case CageEditMode.SKEW:
                    cls.enable_skew_edit(target, preview_bake)
                case _:
                    pass

        return True

    # ---------------------------------------------------------
    # Target
    # ---------------------------------------------------------

    @classmethod
    def _target_uses_cage(
        cls,
        target: UBK_TargetObject,
    ) -> bool:

        settings = target.settings_cage

        if settings is None:
            return False

        return settings.cage_mode != "NONE"

    @classmethod
    def _acquire_cage(
        cls,
        target: UBK_TargetObject,
    ) -> bpy.types.Object | None:
        """
        Delegate cage creation/retrieval entirely to CageObjectService.
        """

        from .cage_object import CageObjectService

        return CageObjectService.acquire(target)

    # ---------------------------------------------------------
    # State Capture
    # ---------------------------------------------------------

    @classmethod
    def _capture_cage_state(
        cls,
        target,
        cage: bpy.types.Object,
    ) -> None:
        runtime = cls._ensure_runtime()

        active_object = bpy.context.view_layer.objects.active

        if active_object is not None:
            runtime.active_object_name = active_object.name
            runtime.active_object_mode = active_object.mode

        runtime.target_object_names.clear()
        runtime.source_object_names.clear()

        from ..core.controller import BakeController

        active_bake_group = BakeController.active_bake_group(bpy.context)
        if active_bake_group is None:
            raise CageVisualizationError("No active Bake group found")
            return

        target_objects = [o.object for o in active_bake_group.target_objects if o.enabled and o.object is not None]

        # Capture target objects.
        for obj in target_objects:
            if obj is None:
                continue

            runtime.target_object_names.append(obj.name)

        # Capture sources.
        for source in target.source_object_list:
            if source is None:
                continue

            runtime.source_object_names.append(source.name)

    @classmethod
    def _get_group_targets(
        cls,
        target: UBK_TargetObject,
    ):

        from ..core.controller import BakeController

        group = BakeController.active_bake_group(bpy.context)

        if group is None:
            return [target]

        return group.target_objects

    # ---------------------------------------------------------
    # Visibility
    # ---------------------------------------------------------

    @classmethod
    def _configure_visibility(cls) -> None:
        runtime = cls._ensure_runtime()

        # The temporary collection is the visibility boundary for
        # visualization objects.
        collection = cls._get_temporary_collection()

        if collection is not None:
            collection.hide_viewport = False

        # Show sources.
        for name in runtime.source_object_names:
            obj = bpy.data.objects.get(name)

            if obj is None:
                continue

            vo = VisibilityOverride(
                obj=obj,
                show=True,
                viewport=True,
            )

            runtime.visibility[obj.name] = vo

            vo.set_visibility()

        # Hide all target objects.
        for name in runtime.target_object_names:
            obj = bpy.data.objects.get(name)

            if obj is None:
                continue

            vo = VisibilityOverride(
                obj=obj,
                show=False,
                viewport=False,
            )
            runtime.visibility[obj.name] = vo

            vo.set_visibility()

        # Cage must be visible and selectable for weight paint.
        if runtime.cage_name:
            cage = bpy.data.objects.get(runtime.cage_name)

            if cage is not None:
                vo = VisibilityOverride(
                    obj=cage,
                    show=True,
                    viewport=True,
                )

                runtime.visibility[cage.name] = vo

                vo.set_visibility()

    @classmethod
    def _restore_visibility(cls) -> None:
        runtime = cls._ensure_runtime()

        for override in runtime.visibility.values():
            override.revert_visibility()

    # ---------------------------------------------------------
    # Temporary Collection
    # ---------------------------------------------------------
    #
    @classmethod
    def _create_temporary_collection(cls, objects: list[bpy.types.Object]) -> bpy.types.Collection:
        runtime = cls._ensure_runtime()

        runtime.temporary_collection = TempCollection(TEMP_COLLECTION_NAME, objects=objects)
        runtime.temporary_collection.create()

        return runtime.temporary_collection.collection

    @classmethod
    def _get_temporary_collection(cls) -> bpy.types.Collection | None:
        runtime = cls._ensure_runtime()

        if not runtime.temporary_collection_name:
            return None

        return bpy.data.collections.get(runtime.temporary_collection_name)

    @classmethod
    def _cleanup_temporary_collection(cls) -> None:
        runtime = cls._ensure_runtime()

        if runtime.temporary_collection is None:
            return

        runtime.temporary_collection.cleanup()

    @classmethod
    def _cleanup_cage_asset_setup(cls):
        runtime = cls._ensure_runtime()
        if runtime.cage_asset_setup is not None:
            runtime.cage_asset_setup.cleanup()

    @classmethod
    def _cleanup_cage_clipping_setup(cls):
        runtime = cls._ensure_runtime()
        if runtime.cage_clipping_setup is not None:
            runtime.cage_clipping_setup.cleanup()

    # ---------------------------------------------------------
    # GPU
    # ---------------------------------------------------------
    @classmethod
    def _ensure_shaders(cls, runtime):
        if runtime.surface_shader is None:
            runtime.surface_shader = cls._build_surface_shader()  # your existing shader_info code
        if runtime.wire_shader is None:
            runtime.wire_shader = gpu.shader.from_builtin("UNIFORM_COLOR")

    @classmethod
    def _build_surface_shader(cls):
        # Create the shader to draw the texture.
        vert_out = gpu.types.GPUStageInterfaceInfo("cage_shader")
        vert_out.smooth("VEC2", "uvInterp")
        vert_out.smooth("VEC4", "v_color_skew")
        vert_out.smooth("VEC4", "v_color_corrected")
        vert_out.smooth("VEC4", "v_color_error")

        shader_info = gpu.types.GPUShaderCreateInfo()
        shader_info.push_constant("MAT4", "viewProjectionMatrix")
        shader_info.push_constant("VEC4", "color_skew")
        shader_info.push_constant("VEC4", "color_corrected")
        shader_info.push_constant("VEC2", "atlas_resolution")
        shader_info.push_constant("VEC2", "lookup_resolution")

        shader_info.sampler(0, "FLOAT_2D", "skew_image")
        shader_info.sampler(1, "FLOAT_2D", "udim_lookup")
        shader_info.vertex_in(0, "VEC3", "position")
        shader_info.vertex_in(1, "VEC2", "uv")
        shader_info.vertex_out(vert_out)
        shader_info.fragment_out(0, "VEC4", "FragColor")

        shader_info.vertex_source(
            """void main(){  
                uvInterp = uv;  
                v_color_skew = color_skew;
                v_color_corrected = color_corrected;
                gl_Position = viewProjectionMatrix * vec4(position, 1.0);
            }"""
        )

        shader_info.fragment_source(
            """void main(){  
                vec2 tile_coord = floor(uvInterp);
                vec2 local_uv = fract(uvInterp);

                float skew_value = 0.0;

                // Check original UDIM coordinates.
                if (
                    tile_coord.x >= 0.0 &&
                    tile_coord.x < 10.0 &&
                    tile_coord.y >= 0.0 &&
                    tile_coord.y < lookup_resolution.y
                )
                {
                    // Sample the center of the corresponding lookup texel.
                    vec2 lookup_uv = (
                        tile_coord + vec2(0.5)
                    ) / lookup_resolution;

                    vec4 tile_info = texture(
                        udim_lookup,
                        lookup_uv
                    );

                    // Missing tiles have zero width and height.
                    if (tile_info.z > 0.0 && tile_info.w > 0.0)
                    {
                        vec2 tile_origin = tile_info.xy;
                        vec2 tile_size = tile_info.zw;

                        // Clamp inside the individual tile.
                        vec2 half_texel = 0.5 / tile_size;

                        local_uv = clamp(
                            local_uv,
                            half_texel,
                            vec2(1.0) - half_texel
                        );

                        // Convert local tile UV to atlas UV.
                        vec2 atlas_uv = (
                            tile_origin + local_uv * tile_size
                        ) / atlas_resolution;

                        skew_value = texture(
                            skew_image,
                            atlas_uv
                        ).r;
                    }
                }

                FragColor = mix(
                    v_color_skew,
                    v_color_corrected,
                    skew_value
                );
            }"""
        )

        return gpu.shader.create_from_info(shader_info)

    @classmethod
    def _create_gpu_resources(cls, cage, uv_layer, skew_image):
        runtime = cls._ensure_runtime()
        cls._release_gpu_batches()
        cls._ensure_shaders(runtime)

        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated_cage = cage.evaluated_get(depsgraph)
        mesh = None
        try:
            mesh = evaluated_cage.to_mesh()
            if mesh is None:
                return
            mesh.calc_loop_triangles()

            n_verts, n_loops = len(mesh.vertices), len(mesh.loops)
            n_tris, n_edges = len(mesh.loop_triangles), len(mesh.edges)

            co = np.empty(n_verts * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)

            loop_vert = np.empty(n_loops, dtype=np.int32)
            mesh.loops.foreach_get("vertex_index", loop_vert)

            uv = np.empty(n_loops * 2, dtype=np.float32)
            mesh.uv_layers[uv_layer].uv.foreach_get("vector", uv)
            uv = uv.reshape(-1, 2)

            tri_loops = np.empty(n_tris * 3, dtype=np.uint32)
            mesh.loop_triangles.foreach_get("loops", tri_loops)

            edges = np.empty(n_edges * 2, dtype=np.uint32)
            mesh.edges.foreach_get("vertices", edges)

            # One vertex per loop (position + uv), triangles are just indices.
            runtime.surface_batch = batch_for_shader(
                runtime.surface_shader,
                "TRIS",
                {"position": np.ascontiguousarray(co[loop_vert]), "uv": uv},
                indices=tri_loops.reshape(-1, 3),
            )
            # Wire shares the plain vertex positions.
            runtime.wire_batch = batch_for_shader(
                runtime.wire_shader,
                "LINES",
                {"pos": co},
                indices=edges.reshape(-1, 2),
            )
            cls._update_skew_texture(runtime, skew_image)
        finally:
            if mesh is not None:
                evaluated_cage.to_mesh_clear()
        runtime.gpu_dirty = False

    @classmethod
    def _release_gpu_batches(cls) -> None:
        runtime = cls._ensure_runtime()

        runtime.surface_batch = None
        runtime.wire_batch = None

    @classmethod
    def _release_gpu_resources(cls) -> None:
        runtime = cls._ensure_runtime()

        cls._release_gpu_batches()

        runtime.skew_image = None
        runtime.skew_texture_image_name = None
        runtime.skew_texture = None
        runtime.udim_lookup_texture = None
        runtime.skew_atlas_size = (1, 1)
        runtime.skew_lookup_size = (0, 0)
        runtime.skew_tile_mapping = {}

        runtime.surface_shader = None
        runtime.wire_shader = None

    @classmethod
    def _update_cage_color(cls) -> None:
        from ..core.controller import BakeController

        project = BakeController.project(bpy.context)
        if project is None:
            return

        # Copy: cage_color is a live view on scene memory, which undo frees.
        cls._cage_color = tuple(float(c) for c in project.visualization.cage_color)

    @classmethod
    def _refresh_cage_color(cls) -> None:
        runtime = cls._ensure_runtime()
        cage = bpy.data.objects.get(runtime.cage_name)

        if cage is None or runtime.uv_layer is None:
            return

        cls._remove_draw_handler()
        # cls._release_gpu_resources()

        cls._update_cage_color()

        cls._create_gpu_resources(cage, runtime.uv_layer, cls._resolve_runtime_skew_image())
        cls._register_draw_handler()

    @classmethod
    def _update_skew_texture(
        cls,
        runtime: CageVisualizationRuntime,
        image: bpy.types.Image | None,
        force: bool = False,
    ) -> None:
        # Undo/redo may invalidate an Image wrapper while leaving the ID
        # available. Resolve by name and never dereference a stale wrapper.
        image_name = None
        if image is not None:
            try:
                image_name = image.name
                if bpy.data.images.get(image_name) is not image:
                    image = bpy.data.images.get(image_name)
            except ReferenceError:
                image = None

        if image is None and runtime.skew_image_datablock_name:
            image = bpy.data.images.get(runtime.skew_image_datablock_name)

        if image is None:
            runtime.skew_texture = None
            runtime.skew_image = None
            runtime.skew_texture_image_name = None
            runtime.udim_lookup_texture = None
            runtime.skew_tile_mapping = {}
            return

        image_name = image.name
        runtime.skew_image_datablock_name = image_name
        runtime.skew_image = None

        # Reuse the texture when the same datablock is already assigned.
        if not force and runtime.skew_texture_image_name == image_name and runtime.skew_texture is not None:
            return

        # Drop the previous pair together. The shader requires both samplers;
        # retaining only one after a failed rebuild would leave an invalid pair.
        runtime.skew_texture = None
        runtime.udim_lookup_texture = None
        runtime.skew_texture_image_name = None

        temp_data = None

        try:
            if image.source == "TILED":
                from .skew_image import SkewImageService

                SkewImageService.ensure_loaded(image)

                # Persist the latest paint before the disk-backed atlas reads it.
                try:
                    image.save()
                except RuntimeError as exc:
                    LOG.warning(f"Could not save skew image before GPU refresh: {exc}")

                (
                    runtime.skew_texture,
                    runtime.udim_lookup_texture,
                    runtime.skew_atlas_size,
                    runtime.skew_lookup_size,
                    runtime.skew_tile_mapping,
                ) = GPUUdimAtlas.create_udim_atlas(image)

            else:
                if not image.has_data:
                    image.reload()
                if not image.has_data:
                    raise RuntimeError(f"Skew image '{image.name}' has no loaded pixel data")
                runtime.skew_texture = gpu.texture.from_image(image)
                runtime.udim_lookup_texture, runtime.skew_lookup_size = GPUUdimAtlas.create_single_tile_lookup(
                    tuple(image.size[:])
                )
                runtime.skew_atlas_size = tuple(image.size[:])
                runtime.skew_tile_mapping = {}

            if runtime.skew_texture is None or runtime.udim_lookup_texture is None:
                raise RuntimeError("Skew texture resources were not created completely")

            runtime.skew_texture_image_name = image_name

        except Exception:
            # Never let the draw callback bind a half-created sampler pair.
            runtime.skew_texture = None
            runtime.udim_lookup_texture = None
            runtime.skew_texture_image_name = None
            runtime.skew_tile_mapping = {}
            runtime.skew_atlas_size = (1, 1)
            runtime.skew_lookup_size = (0, 0)
            raise

        finally:
            # Always clean up, even if atlas construction fails.
            if temp_data is not None:
                cls._cleanup_temp_skew_image(temp_data[0], temp_data[1])

        runtime.skew_image = None

    # ---------------------------------------------------------
    # Draw Handler
    # ---------------------------------------------------------

    @classmethod
    def _register_draw_handler(cls) -> None:
        runtime = cls._ensure_runtime()

        if runtime.draw_handler is not None:
            return

        runtime.draw_handler = bpy.types.SpaceView3D.draw_handler_add(
            cls._draw,
            (),
            "WINDOW",
            "POST_VIEW",
        )

    @classmethod
    def _remove_draw_handler(cls) -> None:
        runtime = cls._runtime

        if runtime is None:
            return

        handler = runtime.draw_handler

        if handler is None:
            return

        try:
            bpy.types.SpaceView3D.draw_handler_remove(
                handler,
                "WINDOW",
            )

        except Exception:
            raise CageVisualizationError("Failed to remove cage draw handler")

        finally:
            runtime.draw_handler = None

    @classmethod
    def _draw(cls) -> None:
        runtime = cls._ensure_runtime()

        if not runtime.active or runtime.undo_suspended:
            return

        cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None

        if cage is None or runtime.uv_layer is None:
            return

        # The cage's modifiers / evaluated geometry changed.
        if runtime.gpu_dirty:
            cls._create_gpu_resources(cage, runtime.uv_layer, cls._resolve_runtime_skew_image())

        if runtime.skew_texture_dirty:
            cls._refresh_skew_texture()

        if runtime.surface_batch is None:
            return

        # Skew mode requires a complete texture/lookup pair. If an image was
        # removed by undo, or GPU allocation failed, skip this draw instead
        # of passing None to GPUShader.uniform_sampler().
        if runtime.cage_edit_mode == CageEditMode.SKEW:
            image = cls._resolve_runtime_skew_image()
            if image is None:
                return
            if runtime.skew_texture is None or runtime.udim_lookup_texture is None:
                try:
                    cls._update_skew_texture(runtime, image, force=True)
                except Exception as exc:
                    LOG.warning(f"Unable to rebuild skew GPU textures: {exc}")
                    return
                if runtime.skew_texture is None or runtime.udim_lookup_texture is None:
                    return

        gpu.state.blend_set("ALPHA")

        # IMPORTANT:
        # Use the depth buffer so the cage behaves like a real
        # surface instead of being drawn through everything.
        if runtime.cage_edit_mode is None or runtime.cage_edit_mode == CageEditMode.EDIT:
            gpu.state.depth_test_set("LESS_EQUAL")
            gpu.state.depth_mask_set(False)
        else:
            gpu.state.depth_test_set("ALWAYS")
            gpu.state.depth_mask_set(False)
            gpu.state.face_culling_set("BACK")

        gpu.matrix.push()

        try:
            gpu.matrix.multiply_matrix(cage.matrix_world)
            mvp_matrix = bpy.context.region_data.perspective_matrix @ cage.matrix_world
            runtime.surface_shader.bind()
            if runtime.cage_edit_mode == CageEditMode.SKEW:
                # Both resources are guaranteed non-None by the guard above.
                runtime.surface_shader.uniform_sampler("skew_image", runtime.skew_texture)
                runtime.surface_shader.uniform_sampler("udim_lookup", runtime.udim_lookup_texture)
            runtime.surface_shader.uniform_float("viewProjectionMatrix", mvp_matrix)
            runtime.surface_shader.uniform_float("color_skew", cls.surface_color_skew())
            runtime.surface_shader.uniform_float("color_corrected", cls.surface_color_corrected())
            runtime.surface_shader.uniform_float("atlas_resolution", runtime.skew_atlas_size)
            runtime.surface_shader.uniform_float("lookup_resolution", runtime.skew_lookup_size)

            runtime.surface_batch.draw(runtime.surface_shader)

            if runtime.wire_batch is not None:
                gpu.state.depth_test_set("LESS_EQUAL")
                gpu.state.depth_mask_set(False)
                gpu.state.line_width_set(1.5)
                runtime.wire_shader.bind()
                runtime.wire_shader.uniform_float("color", cls.wire_color())
                runtime.wire_batch.draw(runtime.wire_shader)

        finally:
            gpu.matrix.pop()

            gpu.state.line_width_set(1.0)
            gpu.state.depth_mask_set(True)
            gpu.state.depth_test_set("LESS_EQUAL")
            gpu.state.blend_set("NONE")
            gpu.state.face_culling_set("NONE")

    @classmethod
    def _refresh_skew_texture(cls):
        runtime = cls._ensure_runtime()

        image = cls._resolve_runtime_skew_image()
        if image is None:
            runtime.skew_texture_dirty = False
            return

        runtime.skew_texture_dirty = False
        try:
            cls._update_skew_texture(runtime, image, force=True)
        except Exception as exc:
            runtime.skew_texture = None
            runtime.udim_lookup_texture = None
            runtime.skew_texture_image_name = None
            LOG.warning(f"Unable to refresh skew GPU textures: {exc}")

    @classmethod
    def _export_skew_image_temp(cls, image):
        image.pack()
        temp_dir = Path(tempfile.mkdtemp(prefix="ubk_skew_"))
        temp_pattern = temp_dir / "skew.<UDIM>.png"
        temp_image = image.copy()

        try:
            temp_image.filepath_raw = str(temp_pattern)
            temp_image.file_format = "PNG"

            temp_image.save()

            return temp_dir, temp_image, str(temp_pattern)

        except Exception:
            bpy.data.images.remove(temp_image)
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise

    @classmethod
    def _cleanup_temp_skew_image(cls, temp_dir, temp_image):

        if temp_image is not None:
            bpy.data.images.remove(temp_image)

        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    # ---------------------------------------------------------
    # Mode / Active Object restoration
    # ---------------------------------------------------------

    @classmethod
    def _restore_mode_and_active_object(cls) -> None:
        runtime = cls._runtime

        if runtime is None:
            return

        try:
            # Always leave Weight Paint first.
            if bpy.context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")

        except RuntimeError:
            pass

        # Restore selection.
        bpy.ops.object.select_all(action="DESELECT")

        active_name = runtime.active_object_name

        if active_name is None:
            bpy.context.view_layer.objects.active = None
            return

        obj = bpy.data.objects.get(active_name)

        if obj is None:
            bpy.context.view_layer.objects.active = None
            return

        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj

        # Restore the previous mode where possible.
        previous_mode = runtime.active_object_mode

        if previous_mode != "OBJECT" and previous_mode in {
            "EDIT_MESH",
            "SCULPT",
            "VERTEX_PAINT",
            "WEIGHT_PAINT",
            "TEXTURE_PAINT",
        }:
            try:
                bpy.ops.object.mode_set(mode=previous_mode)
            except RuntimeError:
                LOG.debug(f"Unable to restore mode {previous_mode}")

    @classmethod
    def depsgraph_update_post(cls, scene, depsgraph) -> None:
        runtime = cls._ensure_runtime()

        if not runtime.active:
            cls._remove_depsgraph_handler()
            return

        if runtime.undo_suspended:
            return

        if runtime.cage_name is None:
            LOG.warning("Cage is unknown")
            cls._remove_depsgraph_handler()
            return

        cage = bpy.data.objects.get(runtime.cage_name)

        if cage is None:
            LOG.warning("Cage is None")
            cls.disable()
            return

        for update in depsgraph.updates:
            updated_id = update.id
            if updated_id.name == cage.name:
                runtime.mark_gpu_dirty()

            elif (
                runtime.skew_image_datablock_name
                and getattr(updated_id, "name", None) == runtime.skew_image_datablock_name
            ):
                runtime.skew_texture_dirty = True
                runtime.skew_last_update = time.monotonic()
                if not runtime.skew_refresh_timer_registered:
                    runtime.skew_refresh_timer_registered = True

                    bpy.app.timers.register(
                        cls._skew_refresh_timer,
                        first_interval=0.1,
                    )

    @classmethod
    def _skew_refresh_timer(cls):
        runtime = cls._runtime

        if runtime is None or not runtime.active:
            return None

        # Wait until the paint stroke has stopped generating updates.
        elapsed = time.monotonic() - runtime.skew_last_update

        if elapsed < 0.4:
            return 0.1

        runtime.skew_refresh_timer_registered = False
        runtime.skew_texture_dirty = True

        # Request a viewport redraw.
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()

        return None

    @classmethod
    def subscribe_to(cls, obj, data_path, callback):
        # Get a rna subscription link from the object
        subscribe_to = obj.path_resolve(data_path, False)

        # Effectively subscribe to the rna path from the object
        bpy.msgbus.subscribe_rna(
            key=subscribe_to,
            owner=cls.MSGBUS_OWNER,
            args=(
                obj,
                data_path,
            ),
            notify=callback,
        )

    # ---------------------------------------------------------
    # Undo / redo GPU lifecycle
    # ---------------------------------------------------------

    @classmethod
    def _undo_redo_pre(cls, *_args) -> None:
        """Stop drawing before Blender replaces mesh/evaluated data."""
        runtime = cls._runtime
        if runtime is None or not runtime.active:
            return

        runtime.undo_suspended = True
        runtime.undo_refresh_pending = True

        # A draw callback must never retain batches built from pre-undo data.
        try:
            cls._remove_draw_handler()
        except Exception as exc:
            LOG.warning(f"Unable to suspend cage draw handler before undo/redo: {exc}")

        runtime.surface_batch = None
        runtime.wire_batch = None
        runtime.surface_shader = None
        runtime.wire_shader = None
        runtime.skew_texture = None
        runtime.udim_lookup_texture = None
        runtime.skew_image = None
        runtime.skew_texture_image_name = None
        runtime.skew_texture_dirty = False
        runtime.gpu_dirty = True

    @classmethod
    def _undo_redo_post(cls, *_args) -> None:
        """Always reconcile, even when no session is active (redo can bring one back)."""
        global _undo_refresh_timer_registered
        if _undo_refresh_timer_registered:
            return
        _undo_refresh_timer_registered = True
        bpy.app.timers.register(cls._undo_refresh_timer, first_interval=0.1)

    @classmethod
    def _undo_refresh_timer(cls):
        global _undo_refresh_timer_registered
        _undo_refresh_timer_registered = False

        runtime = cls._runtime
        if runtime is None or not runtime.active:
            cls._reset_orphans()
            return

        problem = cls._session_problem(runtime)
        if problem is not None:
            cls._abandon_session(problem)
            return

        if not runtime.undo_refresh_pending:
            return

        runtime.undo_refresh_pending = False
        runtime.undo_suspended = False
        runtime.gpu_dirty = True

        try:
            # Re-register drawing only after the restored object is available.
            # The next draw callback rebuilds shaders, textures and batches in
            # a valid viewport draw context.
            cls._update_cage_color()
            cls._register_draw_handler()
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
        except Exception as exc:
            runtime.undo_suspended = True
            LOG.error(f"Failed to resume cage visualization after undo/redo: {exc}")

        return

    # NOTE: https://blender.stackexchange.com/questions/21408/know-when-edit-mode-is-entered-by-script-python
    @classmethod
    def _register_depsgraph_handler(cls, cage: bpy.types.Object) -> None:
        if cls.depsgraph_update_post not in bpy.app.handlers.depsgraph_update_post:
            LOG.debug("Registering depsgraph handler")
            cls.subscribe_to(cage, "mode", exit_weight_paint_callback)
            bpy.app.handlers.depsgraph_update_post.append(cls.depsgraph_update_post)

    @classmethod
    def _remove_depsgraph_handler(cls) -> None:
        LOG.debug("Clear Message Bus on Cage")
        bpy.msgbus.clear_by_owner(cls.MSGBUS_OWNER)

        handler = cls.depsgraph_update_post

        if handler in bpy.app.handlers.depsgraph_update_post:
            LOG.debug("Unregistering depsgraph handler")
            bpy.app.handlers.depsgraph_update_post.remove(handler)

    # ---------------------------------------------------------
    # Session integrity (undo / redo safety)
    # ---------------------------------------------------------

    @staticmethod
    def _safe(step) -> None:
        try:
            step()
        except Exception as exc:
            LOG.warning(f"Cage cleanup step failed: {exc}")

    @classmethod
    def _seal_session(cls) -> None:
        """Tag every temporary datablock and record the identity of every ID the runtime keeps."""
        runtime = cls._ensure_runtime()
        tagged: list[tuple[str, bpy.types.ID]] = []
        kept: list[tuple[str, bpy.types.ID]] = []

        for setup in (runtime.cage_asset_setup, runtime.cage_clipping_setup):
            if setup is None:
                continue
            tagged += [("objects", o) for o in setup.temporary_objects]
            tagged += [("materials", m) for m in setup.temporary_materials]
            tagged += [("node_groups", g) for g in setup.temporary_node_group]
            refs = (setup.target, setup.cage, setup.projection_cage, setup.projection_target, *(setup.sources or []))
            kept += [("objects", o) for o in refs if o is not None]

        collection = bpy.data.collections.get(TEMP_COLLECTION_NAME)
        if collection is not None:
            tagged.append(("collections", collection))
        cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None
        if cage is not None:
            kept.append(("objects", cage))

        runtime.fingerprint.clear()

        def usable(idb) -> bool:
            if idb is None:
                return False
            try:
                idb.name  # raises ReferenceError for a removed datablock
            except ReferenceError:
                return False
            return True

        tagged = [(kind, idb) for kind, idb in tagged if usable(idb)]
        kept = [(kind, idb) for kind, idb in kept if usable(idb)]

        for _kind, idb in tagged:
            try:
                idb[TMP_TAG] = runtime.session_id  # survives undo/redo and file save
            except (ReferenceError, TypeError) as exc:
                LOG.warning(f"Could not tag temporary datablock '{idb.name}': {exc}")

        for kind, idb in tagged + kept:
            runtime.fingerprint[(kind, idb.name)] = idb.as_pointer()

        LOG.debug(f"Cage session sealed: {len(runtime.fingerprint)} datablocks fingerprinted")

    @classmethod
    def _session_problem(cls, runtime) -> str | None:
        """Why the session cannot continue after undo/redo, or None if it is intact. Plain data only."""
        from ..core.controller import BakeController

        project = BakeController.project(bpy.context)
        if project is None:
            return "no project"

        vis = project.visualization
        mode = runtime.cage_edit_mode
        if vis.skew_edit != (mode == CageEditMode.SKEW) or vis.cage_edit != (mode == CageEditMode.EDIT):
            return "visualization flags no longer match the session"

        for (kind, name), pointer in runtime.fingerprint.items():
            idb = getattr(bpy.data, kind).get(name)

            if idb is None:
                return f"{kind} '{name}' no longer exists"
            if idb.as_pointer() != pointer:
                return f"{kind} '{name}' was rebuilt by undo"

        cage = bpy.data.objects.get(runtime.cage_name) if runtime.cage_name else None
        if cage is None:
            return "cage object no longer exists"

        expected = {CageEditMode.SKEW: "TEXTURE_PAINT", CageEditMode.EDIT: "WEIGHT_PAINT"}.get(mode)

        if expected is not None and cage.mode != expected:
            return f"cage is no longer in {expected} mode"

        return None

    @staticmethod
    def _scavenge_tagged() -> int:
        """Remove temporary datablocks by tag. Never uses stored Python references."""
        removed = 0
        for kind in ("objects", "collections", "materials", "node_groups"):
            collection = getattr(bpy.data, kind)
            for idb in [i for i in collection if i.get(TMP_TAG) is not None]:
                try:
                    collection.remove(idb)
                    removed += 1
                except (ReferenceError, RuntimeError) as exc:
                    LOG.warning(f"Could not remove temporary {kind} entry: {exc}")
        return removed

    @staticmethod
    def _has_tagged_data() -> bool:
        return any(
            i.get(TMP_TAG) is not None
            for kind in ("objects", "collections", "materials", "node_groups")
            for i in getattr(bpy.data, kind)
        )

    @staticmethod
    def _reset_flags() -> None:
        from ..core.controller import BakeController

        project = BakeController.project(bpy.context)
        if project is None:
            return
        vis = project.visualization
        vis.refreshing = True  # silences update_edit_* so nothing re-enters disable()
        try:
            vis.cage_edit = False
            vis.skew_edit = False
        finally:
            vis.refreshing = False

    @classmethod
    def _repair_scene(cls, info: dict | None) -> None:
        """Name-based restoration of what the session changed (visibility, materials, active object)."""
        if info:
            for override in info["visibility"].values():
                cls._safe(override.revert_visibility)
            cls._safe(lambda: MaterialOverrideService.restore(info["materials"]))
            obj = bpy.data.objects.get(info["active_name"]) if info["active_name"] else None
            if obj is not None:
                bpy.context.view_layer.objects.active = obj

        active = bpy.context.view_layer.objects.active
        if active is not None and active.mode != "OBJECT":
            cls._safe(lambda: bpy.ops.object.mode_set(mode="OBJECT"))

    @classmethod
    def _abandon_session(cls, reason: str) -> None:
        """Drop a session whose Blender data was replaced by undo/redo, without touching stale references."""
        global _orphan_restore
        runtime = cls._ensure_runtime()

        LOG.warning(f"Cage session abandoned after undo/redo: {reason}")

        # 1. Stop everything that could call back into pre-undo data.
        for step in (cls._remove_depsgraph_handler, cls._remove_draw_handler, cls._release_gpu_resources):
            cls._safe(step)

        # 2. Forget every datablock wrapper from before the undo. They are never used again.
        runtime.cage_asset_setup = None
        runtime.cage_clipping_setup = None

        # 3. Name-based repair, then remove temporary data by tag.
        _orphan_restore = {
            "visibility": dict(runtime.visibility),
            "materials": list(runtime.skew_material_snapshots),
            "active_name": runtime.active_object_name,
        }
        cls._repair_scene(_orphan_restore)
        cls._scavenge_tagged()

        runtime.clear()
        cls._reset_flags()

    @classmethod
    def _reset_orphans(cls) -> None:
        """Runtime is inactive: clean up what a redo (or a file load) brought back."""
        from ..core.controller import BakeController

        project = BakeController.project(bpy.context)
        flags_on = project is not None and (project.visualization.skew_edit or project.visualization.cage_edit)
        if not flags_on and not cls._has_tagged_data():
            return

        LOG.warning("Orphaned cage session data found; cleaning up")
        cls._repair_scene(_orphan_restore)
        cls._scavenge_tagged()
        cls._reset_flags()
