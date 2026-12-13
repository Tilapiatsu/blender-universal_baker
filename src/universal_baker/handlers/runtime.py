from __future__ import annotations

import bpy
from bpy.app.handlers import persistent

from ..services.project_synchronizer import ProjectSynchronizer
from ..services.visualization_cage import CageVisualizationService

suspension_bake = None
suspension_cage = None
visualization_mode = "NONE"
enabled_display = False
enabled_preview = False
enabled_cage = False


@persistent
def ubk_load_post(_dummy):
    ProjectSynchronizer.synchronize_blend_file()
    CageVisualizationService._reset_orphans()


@persistent
def ubk_undo_pre(*_args):
    from ..services.visualization_cage import CageVisualizationService

    CageVisualizationService._undo_redo_pre()


@persistent
def ubk_undo_post(*_args):
    from ..services.visualization_cage import CageVisualizationService

    CageVisualizationService._undo_redo_post()


_HOOKS = (
    ("undo_pre", ubk_undo_pre),
    ("undo_post", ubk_undo_post),
    ("redo_pre", ubk_undo_pre),
    ("redo_post", ubk_undo_post),
)


def register():
    if ubk_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(ubk_load_post)
    for name, fn in _HOOKS:
        handlers = getattr(bpy.app.handlers, name)
        if fn not in handlers:
            handlers.append(fn)


def unregister():
    while ubk_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(ubk_load_post)
    for name, fn in _HOOKS:
        handlers = getattr(bpy.app.handlers, name)
        while fn in handlers:
            handlers.remove(fn)
