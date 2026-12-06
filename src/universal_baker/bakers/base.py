from __future__ import annotations

from abc import ABC
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Any

import bpy

from ..constant import ICON_BAKER, LOG
from ..core.property_class_factory import ClassFactory
from ..core.registry_baker import registry_baker
from ..enum.image_colorspace import ImageColorSpace
from ..logger.blender import TaskProgress
from ..runtime.asset_setup import AssetSetup, BakerExecution
from ..runtime.bake_objects import BakeObjects
from ..runtime.bake_targets import BakeTargets
from ..runtime.color_management_info import ColorManagementInfo
from ..runtime.runtime_manager import RuntimeManager
from ..services.bake_material import BakeMaterialService
from ..services.data_removal import MaterialRemoval
from ..services.renderer import RendererService
from ..services.temp_object import TempObject
from ..services.visibility_override import VisibilityOverride

if TYPE_CHECKING:
    from ..parameter.metadata import ParameterMetadata
    from ..parameter.parameter_context import ParameterContext
    from ..runtime.context_bake import BakeContext
    from ..runtime.task import Task

LOG_SCOPE = "Baking"
REGISTERED_BAKER_PROPERTY_CLASSES = {}


def update_baker_property(self, context):
    # TODO: Need to optimize, and make sure only the modified property is updated -> Currently all the properties are
    # updated when one properties is modified

    from ..properties.update_guard import updates_suspended

    if updates_suspended():
        return

    from ..core.registry_definition import registry_definition

    definition = registry_definition.require(self.name)

    if definition is None:
        return

    bake_runtime = RuntimeManager.current(context)

    if bake_runtime is None:
        return

    if bake_runtime.bake_visualization.bake_targets is None:
        return

    from ..core.controller import BakeController
    from ..core.registry_baker import registry_baker

    active_baker = BakeController.active_baker(context)
    active_bake_group = BakeController.active_bake_group(context)

    if active_bake_group is None or active_baker is None:
        return

    from ..parameter.parameter_applier import ParameterApplier
    from ..parameter.parameter_context import ParameterContext

    baker = registry_baker[active_baker.baker]

    for o in bake_runtime.bake_visualization.bake_targets:
        for obj in o.bake_targets:
            if obj.type != "MESH":
                continue

            materials = [s.material for s in obj.material_slots if s is not None and s.material is not None]

            context = ParameterContext(
                object=obj,
                target_uuid=o.uuid,
                materials=materials,
                ui_prop=self,
                is_dragging=bpy.context.scene.ubk_project.visualization.is_dragging,
                value_function=baker.parameter_value,
                bake_targets=bake_runtime.bake_visualization.bake_targets,
            )

            ParameterApplier.apply_baker(definition, context)


class BakerBase(ABC):
    """Abstract baker interface.

    Every baker is responsible for preparing Blender,
    executing one bake, then restoring the scene.

    The executor knows nothing about AO, Curvature,
    Diffuse, etc.
    """

    id: str = ""
    name: str = ""
    description: str = ""
    icon: str = ICON_BAKER
    blender_bake_type = "DIFFUSE"
    accumulator_id = "ALPHA_OVER"
    is_custom: bool = False
    clear_preview_material: bool = True
    viewport_render_pass: str = "COMBINED"
    bake_colorspace: ImageColorSpace = ImageColorSpace.NON_COLOR
    image_colorspace: ImageColorSpace = ImageColorSpace.NON_COLOR
    color_management_info = ColorManagementInfo()
    previewable: bool = True
    use_multires: bool = False

    def poll(self, task: Task) -> bool:
        """Whether this baker can execute this task."""
        return True

    @property
    def parameters(self) -> tuple[ParameterMetadata, ...]:
        parameters: tuple[ParameterMetadata, ...] = ()
        return parameters

    @property
    def property_class_name(self) -> str:
        return f"UBK_{self.name.replace(' ', '')}Properties"

    @property
    def settings_name(self) -> str:
        return f"{self.name.lower().replace(' ', '_')}_settings"

    @classmethod
    def validate(cls, ctx: BakeContext, bake_target: str) -> bool:
        return True

    @contextmanager
    def prepare_execution(
        self,
        bake_objects: BakeObjects,
    ) -> Generator[BakerExecution, Any, Any]:

        material_setup = BakeMaterialService.prepare(
            targets=[bake_objects.target_object],
            sources=bake_objects.source_objects,
        )
        baker_setup = AssetSetup(material_setup=material_setup)

        hide_render = {}

        for s in bake_objects.baker_material_objects:
            hide_render[s] = s.hide_render

        try:
            yield BakerExecution(
                target=bake_objects.target_object,
                cage=bake_objects.cage_object,
                sources=bake_objects.source_objects,
                setup=baker_setup,
            )

        finally:
            for obj, render in hide_render.items():
                obj.hide_render = render

            material_setup.cleanup()

    @classmethod
    def _has_multires(cls, object: bpy.types.Object) -> bool:
        for m in object.modifiers:
            if m.type == "MULTIRES":
                return True

        return False

    def configure_preview(self, material: bpy.types.Material, objects: list[BakeTargets]) -> list[TempObject]:
        self.configure_preview_material(material)

        targets = []

        for o in objects:
            targets += o.bake_targets

        temp_objects = self.configure_preview_modifier(targets)
        return temp_objects

    def configure_preview_material(self, material: bpy.types.Material):
        material.use_nodes = True
        nodes = material.node_tree.nodes
        nodes.clear()

        output = nodes.new("ShaderNodeOutputMaterial")
        shader = nodes.new("ShaderNodeBsdfPrincipled")

        material.node_tree.links.new(
            shader.outputs["BSDF"],
            output.inputs["Surface"],
        )

        output.location.x = shader.location.x + 200

    def configure_preview_modifier(self, objects: list[bpy.types.Object]) -> list[TempObject]:
        temp_objects: list[TempObject] = []
        return temp_objects

    def parameter_value(self, value_name: str, context: ParameterContext) -> Any:
        return None

    def execute(self, ctx: BakeContext):
        """Prepare, bake and cleanup all at once."""
        LOG.info(f"{ctx.task!s}")

        try:
            visibility_overrides = self.get_visibility_overrides(ctx)
            ctx.destination.invalidate_previous_output(ctx)
            ctx.destination.prepare(ctx)
            self.prepare(ctx)

            with ExitStack() as stack:
                for vo in visibility_overrides:
                    stack.enter_context(vo)

                self.bake(ctx)

            yield TaskProgress(1.0, f"Baking {ctx.target.name}")

            self.composite(ctx)
            ctx.destination.finalize(ctx)

        finally:
            try:
                ctx.destination.cleanup(ctx)
            finally:
                self.cleanup(ctx)

        return "Baking Complete"

    def prepare(self, ctx: BakeContext) -> None:
        """Prepare Blender before baking."""
        LOG.debug("Preparing Scene ...")

        source_material = bpy.data.materials.new(name="UBK_SOURCE_MATERIAL")
        ctx.temp_materials.append(source_material.name)

        ctx.temp_objects = self.configure_preview(material=source_material, objects=ctx.all_bake_targets)

        self.apply_parameters(ctx)

    def revert_temp_objects(self, ctx: BakeContext):
        for t in ctx.temp_objects:
            t.cleanup()

    def get_visibility_overrides(self, ctx: BakeContext) -> list[VisibilityOverride]:
        """Get Visibility."""
        l: list[VisibilityOverride] = []
        return l

    def composite(self, ctx: BakeContext) -> None:
        """Composite the final image"""

    def bake(self, ctx: BakeContext) -> None:
        """Execute the bake."""
        LOG.debug("Baking ...")
        RendererService.execute(ctx)

    def cleanup(self, ctx: BakeContext) -> None:
        LOG.debug("Restoring ...")
        """Restore Blender."""
        self.revert_temp_objects(ctx)

        # NOTE: Remove TemporaryMaterials
        for m in ctx.temp_materials:
            mat = bpy.data.materials.get(m)
            if mat is None:
                continue

            MaterialRemoval.remove_material(mat)

    def apply_parameters(self, ctx: BakeContext):
        from ..core.registry_definition import registry_definition
        from ..parameter.parameter_applier import ParameterApplier
        from ..parameter.parameter_context import ParameterContext

        definition = registry_definition.get(self.id)
        if definition is None:
            LOG.error("Parameter definition not found")
            return

        state = ctx.task.baker_settings
        if state is None:
            LOG.error("Bake Settings not found")
            return

        LOG.debug("Applying baker parameters")
        for o in ctx.bake_targets:
            for bt in o.bake_targets:
                obj_materials = [o.material for o in bt.material_slots if o.material is not None]

                parameter_context = ParameterContext(
                    object=bt,
                    target_uuid=o.uuid,
                    materials=obj_materials,
                    scene=ctx.scene,
                    ui_prop=getattr(ctx.task.baker_settings, self.settings_name),
                    value_function=self.parameter_value,
                    bake_targets=ctx.all_bake_targets,
                )

                ParameterApplier.apply_baker(
                    definition,
                    parameter_context,
                )

    def register_local(self):
        from ..core.registry_definition import registry_definition
        from ..parameter.baker_local.metadata_loader import MetadataLoader as metadata_loader_local

        LOG.info(f"Registering Building Baker : {self.id}")
        self.register_property_class()
        registry_baker.register(self)

        registry_definition.register_local_lazy(
            identifier=self.id,
            definition_object=self,
            loader=metadata_loader_local.load_definition,
        )

    def register_property_class(self):
        c = ClassFactory(self.property_class_name, None, bpy.types.PropertyGroup)
        c.__annotations__["name"] = bpy.props.StringProperty(name="Baker ID", default=self.id)

        for p in self.parameters:
            LOG.info(f"Registering {self.id} Property : {p.identifier}")
            c.__annotations__[p.identifier] = p.blender_property(update_baker_property)

        from bpy.utils import register_class

        register_class(c)

        from ..parameters_definition.baker_settings import UBK_BakerSettings

        setattr(
            UBK_BakerSettings,
            self.settings_name,
            bpy.props.PointerProperty(type=c),
        )

        REGISTERED_BAKER_PROPERTY_CLASSES[self.id] = {
            "class": c,
            "property_name": self.settings_name,
        }

    def unregister_property_class(self):
        from bpy.utils import unregister_class

        from ..parameters_definition.baker_settings import UBK_BakerSettings

        entry = REGISTERED_BAKER_PROPERTY_CLASSES.pop(self.id, None)
        if entry is None:
            return

        property_name = entry["property_name"]
        property_class = entry["class"]

        if hasattr(UBK_BakerSettings, property_name):
            delattr(UBK_BakerSettings, property_name)

        unregister_class(property_class)
