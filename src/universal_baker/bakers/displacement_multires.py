from __future__ import annotations

from ..core.registry_baker import registry_baker
from .multires import MultiresBaker


class DisplacementMultires(MultiresBaker):
    """Bake the Displacement from multires."""

    id = "DISPLACEMENT_MULTIRES"
    name = "Displacement Multires"
    description = "Bake Displacement from Multires"
    blender_bake_type = "DISPLACEMENT"


classes = (DisplacementMultires,)


def register():
    for c in classes:
        baker = c()
        baker.register_local()


def unregister():
    for c in classes:
        registry_baker.unregister(c.id)
