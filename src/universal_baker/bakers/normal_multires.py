from __future__ import annotations

from ..core.registry_baker import registry_baker
from .multires import MultiresBaker


class NormalMultires(MultiresBaker):
    """Bake the Normal from multires."""

    id = "NORMAL_MULTIRES"
    name = "Normal Multires"
    description = "Bake Normal from Multires"
    blender_bake_type = "NORMALS"


classes = (NormalMultires,)


def register():
    for c in classes:
        baker = c()
        baker.register_local()


def unregister():
    for c in classes:
        registry_baker.unregister(c.id)
