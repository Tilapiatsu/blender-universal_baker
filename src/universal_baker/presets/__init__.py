from . import (
    baker,
    bakers,
    baking,
    output,
    sampling,
)

modules = (
    baker,
    bakers,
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
