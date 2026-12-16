from __future__ import annotations

from bpy.props import BoolProperty, FloatProperty, IntProperty

from ..core.controller import BakeController
from ..services.cage_auto_fit import CageAutoFitService, CageFitParams
from .base import UBK_OT_Base


class UBK_OT_CageAutoFit(UBK_OT_Base):
    """Compute the cage extrusion and the UBK_OFFSET weights so the cage encloses the sources"""

    bl_idname = "ubk.cage_auto_fit"
    bl_label = "Auto Fit Cage"
    bl_options = {"REGISTER", "UNDO"}

    samples_level: IntProperty(
        name="Sampling", default=2, min=0, max=6, description="Samples per triangle (0 = corners only, 2 = 10 samples)"
    )
    margin_ratio: FloatProperty(
        name="Margin", default=0.001, min=0.0, max=1.0, description="Extra clearance, relative to the measured distance"
    )
    search_distance: FloatProperty(
        name="Search Distance",
        default=0.1,
        min=0.0,
        subtype="DISTANCE",
        description="Ignore sources farther than this above the target (0 = target diagonal)",
    )
    slope: FloatProperty(
        name="Max Slope",
        default=0.3,
        min=0.1,
        max=5.0,
        description="How fast the offset may change over the surface. Lower = smoother cage, but farther from the sources",
    )
    optimize_offset: BoolProperty(
        name="Optimize Offset Weights",
        default=True,
        description="Pull the cage closer where possible. Overwrites UBK_OFFSET",
    )
    verify: BoolProperty(
        name="Verify",
        default=False,
        description="Check the evaluated cage against the sources and widen the margin if needed",
    )
    fold_limit: FloatProperty(
        name="Fold Limit",
        default=0.5,
        min=0.0,
        max=1.0,
        description="Cap the offset in concave areas to this fraction of the distance where neighbouring "
        "offset points would cross. 0 = off",
    )
    occlusion: FloatProperty(
        name="Occlusion Limit",
        default=0.0,
        min=0.0,
        max=1.0,
        description="Limit the offset to this fraction of the free room measured above the cleared position "
        "with a cone of rays. 0 = off",
    )
    gap_share: FloatProperty(
        name="Separation",
        default=0.5,
        min=0.0,
        max=1.0,
        description="Fraction of the distance to the opposing surface (the other lip, the other wall of a groove) "
        "the cage may use. Where surfaces touch the cage collapses onto the target. 0 = off",
    )
    min_offset: FloatProperty(
        name="Min Offset",
        default=0.0,
        min=0.0,
        subtype="DISTANCE",
        description="Minimum cage offset in free areas (separation still wins near contacts)",
    )
    cone_angle: FloatProperty(name="Cone Angle", default=25.0, min=5.0, max=60.0)
    debug: BoolProperty(
        name="Debug Weights",
        default=False,
        description="Write UBK_DBG_CLEARANCE / UPPER / RESULT vertex groups to inspect the solver in Weight Paint",
    )

    @classmethod
    def poll(cls, context):
        target = BakeController.active_target_object(context)
        return (
            target is not None
            and target.object is not None
            and target.have_source
            and target.settings_cage.is_cage_generated
            and context.mode == "OBJECT"
        )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        col = self.layout.column()
        for name in (
            "samples_level",
            "margin_ratio",
            "search_distance",
            "slope",
            "occlusion",
            "cone_angle",
            "fold_limit",
            "gap_share",
            "min_offset",
            # "optimize_offset",
            # "verify",
            # "debug",
        ):
            col.prop(self, name)
        col.label(text="Existing UBK_OFFSET weights will be overwritten.", icon="INFO")

    def execute(self, context):
        target = BakeController.active_target_object(context)
        params = CageFitParams(
            samples_level=self.samples_level,
            margin_ratio=self.margin_ratio,
            search_distance=self.search_distance,
            slope=self.slope,
            fold_limit=self.fold_limit,
            occlusion=self.occlusion,
            cone_angle=self.cone_angle,
            optimize_offset=self.optimize_offset,
            verify=self.verify,
            gap_share=self.gap_share,
            min_offset=self.min_offset,
            debug=self.debug,
        )
        try:
            result = CageAutoFitService.fit(context, target, params)
        except Exception as exc:
            self.error(f"Cage auto fit failed: {exc}")
            return {"CANCELLED"}

        if result is None:
            self.warning("No source found above the target within the search distance")
            return {"CANCELLED"}

        if result.overlaps:
            self.warning(
                f"{result.overlaps} cage/source triangle pairs still intersect. This is expected where "
                "surfaces touch, because separation wins over clearance there."
            )
        self.info(
            f"Cage extrusion = {result.extrusion:.4f} ({result.used}/{result.samples} samples, "
            f"search {result.cap:.3f}, {result.lowered} vertices lowered, {result.conflicts} conflicts, "
            f"{result.passes} pass(es))"
        )
        return {"FINISHED"}


classes = (UBK_OT_CageAutoFit,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
