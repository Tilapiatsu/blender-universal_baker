from . import baker_preset, renderer_preset

modules = (baker_preset, renderer_preset)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
