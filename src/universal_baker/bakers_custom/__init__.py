from . import (
    ambient_occlusion,
    color_attribute,
    curvature,
    displacement,
    id,
    normal_world_space,
    position,
    thickness,
    uv,
)

modules = (
    ambient_occlusion,
    color_attribute,
    curvature,
    normal_world_space,
    position,
    thickness,
    id,
    uv,
    displacement,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
