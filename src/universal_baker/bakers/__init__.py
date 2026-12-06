from . import (
    albedo,
    diffuse,
    normal,
    normal_multires,
    roughness,
)

modules = (
    diffuse,
    albedo,
    normal,
    normal_multires,
    roughness,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
