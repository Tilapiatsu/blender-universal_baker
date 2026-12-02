from . import (
    baker,
    baking,
)

modules = (
    baker,
    baking,
    # renderer_preset,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
