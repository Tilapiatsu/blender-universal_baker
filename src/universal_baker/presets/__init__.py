from . import (
    baker_preset,
    baking_preset,
)

modules = (
    baker_preset,
    baking_preset,
    # renderer_preset,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
