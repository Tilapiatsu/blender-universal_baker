from . import (
    baker,
    baking,
    sampling,
)

modules = (
    baker,
    baking,
    sampling,
    # renderer,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
