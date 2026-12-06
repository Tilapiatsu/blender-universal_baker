from . import (
    albedo,
    diffuse,
    displacement_multires,
    displacement_vector_multires,
    normal,
    normal_multires,
    roughness,
)

modules = (
    diffuse,
    albedo,
    displacement_multires,
    displacement_vector_multires,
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
