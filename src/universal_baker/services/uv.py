from __future__ import annotations

import math

from ..constant import LOG


class UVService:
    @staticmethod
    def is_valid_uv_layer(obj, uv_layer_name: str):
        mesh = obj.data

        if mesh is None:
            LOG.critical(f"Object {obj.name} doesn't have data", display_in_ui=True)
            return False

        uv_layer = obj.data.uv_layers.get(uv_layer_name)

        return uv_layer is not None

    @classmethod
    def detect_udim_tiles(cls, obj, uv_layer_name: str) -> tuple:
        tiles = set()

        if not cls.is_valid_uv_layer(obj, uv_layer_name):
            LOG.critical(f"Object {obj.name} doesn't have uv named {uv_layer_name}", display_in_ui=True)
            return tuple(tiles)

        mesh = obj.data

        uv_layer = obj.data.uv_layers.get(uv_layer_name)

        for loop in mesh.loops:
            uv = uv_layer.data[loop.index].uv

            tile = (
                math.floor(uv.x),
                math.floor(uv.y),
            )

            tiles.add(tile)

        return tuple(tiles)

    @staticmethod
    def tile_number(x, y) -> int:
        return 1001 + x + y * 10

    @classmethod
    def tile_numbers(cls, udim_tiles: tuple[tuple[int, int], ...]) -> set[int]:
        return set([cls.tile_number(*t) for t in udim_tiles])
