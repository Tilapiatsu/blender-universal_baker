from __future__ import annotations

from ..constant import LOG
from .base import UBK_OT_Base


class UBK_OT_BakeCancel(UBK_OT_Base):
    """Cancel current bake job."""

    bl_idname = "ubk.clear_logs"
    bl_label = "Clear Logs"
    bl_description = "Clear all logs from UI"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context) -> bool:
        return len(LOG.ui_sinks) > 0

    def execute(self, context):
        LOG.clear_ui_sinks()
        self.info("Job Logs Cleared successfully.")
        return {"FINISHED"}


classes = (UBK_OT_BakeCancel,)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
