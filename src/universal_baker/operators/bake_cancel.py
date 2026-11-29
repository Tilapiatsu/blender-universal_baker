from __future__ import annotations

from ..constant import LOG
from ..core.controller import BakeController
from ..runtime.job import Job
from .base import UBK_OT_Base


class UBK_OT_BakeCancel(UBK_OT_Base):
    """Cancel current bake job."""

    bl_idname = "ubk.bake_cancel"
    bl_label = "Cancel Bake"
    bl_description = "Cancel all current bake tasks"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context) -> bool:
        return BakeController.is_executor_running()

    def execute(self, context):
        cancelled = BakeController.cancel_current_executor()
        if cancelled:
            self.info("Job Cancelled successfully.")
            return {"FINISHED"}
        else:
            self.warning("No Job is running")
            return {"CANCELLED"}


classes = (UBK_OT_BakeCancel,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
