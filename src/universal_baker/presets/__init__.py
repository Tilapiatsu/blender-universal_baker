from . import (
    baker,
    baking,
    output,
    sampling,
)

modules = (
    baker,
    baking,
    sampling,
    output,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
