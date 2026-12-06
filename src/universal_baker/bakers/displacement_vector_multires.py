from __future__ import annotations

from ..core.registry_baker import registry_baker
from .multires import MultiresBaker


class DisplacementVectorMultires(MultiresBaker):
    """Bake the Displacement from multires."""

    id = "DISPLACEMENT_VECTOR_MULTIRES"
    name = "Vector Displacement Multires"
    description = "Bake Vector Displacement from Multires"
    blender_bake_type = "VECTOR_DISPLACEMENT"


classes = (DisplacementVectorMultires,)


def register():
    for c in classes:
        baker = c()
        baker.register_local()


def unregister():
    for c in classes:
        registry_baker.unregister(c.id)
