from __future__ import annotations

from pathlib import Path, PurePosixPath

import bpy

from ..constant import LOG, UBK_SUBFOLDER_SKEW
from ..core.output_resolver import OutputResolver
from .uv import UVService

SKEW_TILE_SIZE = 1024
SKEW_COLORSPACE = "Non-Color"
TMP_IMAGE_NAME = "__UBK_SKEW_TMP__"


class SkewImageError(RuntimeError):
    pass


class SkewImageService:
    """Always returns a valid TILED skew image, created on disk if needed or loaded from it."""

    @staticmethod
    def image_name(target) -> str:
        return f"{target.object.name}_SKEW_IMAGE" if target.object is not None else "UNKOWN_SKEW_IMAGE"

    @classmethod
    def acquire(cls, target) -> bpy.types.Image:
        tiles = UVService.detect_udim_tiles(target.object, target.uv_layer)
        if not tiles:
            raise SkewImageError(f"No UV tiles found on {target.object.name} ({target.uv_layer})")
        required = sorted(UVService.tile_numbers(tiles))

        name = cls.image_name(target)
        pattern = cls._pattern_path(name)
        image = bpy.data.images.get(name)

        # 1. Already a valid tiled image: never touch it (it may hold unsaved paint).
        if image is not None and cls._is_valid(image, required):
            return cls._finalize(image, pattern, target)

        # 2. Tiled image that only lacks some tiles: add them in place.
        if image is not None and image.source == "TILED" and len(image.tiles) > 0:
            existing = {t.number for t in image.tiles}
            for number in required:
                if number not in existing:
                    cls._ensure_tile_file(cls._tile_path(pattern, number))
                    image.tiles.new(number)
            if cls._is_valid(image, required):
                return cls._finalize(image, pattern, target)

        # 3. Anything else (old FILE + <UDIM>, no data, ...): rebuild from disk.
        return cls._finalize(cls._rebuild(name, pattern, required), pattern, target)

    # ------------------------------------------------------------------ build

    @classmethod
    def _rebuild(cls, name: str, pattern: Path, required: list[int]) -> bpy.types.Image:
        old = bpy.data.images.get(name)
        if old is not None:
            bpy.data.images.remove(old)

        for number in required:
            cls._ensure_tile_file(cls._tile_path(pattern, number))

        # Load ONE concrete tile (like the Open operator), never the tokenized path.
        image = bpy.data.images.load(str(cls._tile_path(pattern, required[0])), check_existing=False)
        image.name = name
        image.source = "TILED"
        image.filepath = str(pattern)  # tokenized: Blender substitutes the tile number

        existing = {t.number for t in image.tiles}
        for number in required:
            if number not in existing:
                image.tiles.new(number)

        if 1001 not in required:  # every image starts with a 1001 tile
            default = next((t for t in image.tiles if t.number == 1001), None)
            if default is not None and len(image.tiles) > 1:
                image.tiles.remove(default)

        image.colorspace_settings.name = SKEW_COLORSPACE
        image.reload()

        if not cls._is_valid(image, required):
            bad = [(t.number, str(cls._tile_path(pattern, t.number))) for t in image.tiles if t.size[0] == 0]
            raise SkewImageError(f"Skew image '{name}' could not be loaded. Unreadable tiles: {bad}")

        LOG.debug(f"Skew image rebuilt: {name} tiles={required}")
        return image

    @staticmethod
    def _ensure_tile_file(path: Path) -> None:
        if path.exists() and path.stat().st_size > 0:
            return

        LOG.debug(f"Creating blank skew tile: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)

        stale = bpy.data.images.get(TMP_IMAGE_NAME)
        if stale is not None:
            bpy.data.images.remove(stale)

        tmp = bpy.data.images.new(TMP_IMAGE_NAME, SKEW_TILE_SIZE, SKEW_TILE_SIZE, alpha=False, is_data=True)
        try:
            tmp.colorspace_settings.name = SKEW_COLORSPACE
            tmp.generated_color = (0.0, 0.0, 0.0, 1.0)
            tmp.file_format = "PNG"
            tmp.filepath_raw = str(path)
            tmp.save()
        finally:
            bpy.data.images.remove(tmp)

        if not path.exists():
            raise SkewImageError(f"Could not write skew tile: {path}")

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _is_valid(image: bpy.types.Image, required: list[int]) -> bool:
        if image.source != "TILED":
            return False
        tiles = {t.number: t for t in image.tiles}
        return all(n in tiles and tiles[n].size[0] > 0 and tiles[n].size[1] > 0 for n in required)

    @staticmethod
    def _finalize(image: bpy.types.Image, pattern: Path, target) -> bpy.types.Image:
        image.colorspace_settings.name = SKEW_COLORSPACE
        image.use_fake_user = True
        if image.filepath_raw != str(pattern):
            image.filepath_raw = str(pattern)  # no reload: only where future saves go
        target.settings_cage.skew_image = image
        return image

    @staticmethod
    def _pattern_path(image_name: str) -> Path:
        template = str(PurePosixPath("//") / UBK_SUBFOLDER_SKEW / f"{image_name}.<UDIM>.png")
        path = Path(OutputResolver.resolve_directory(template, resolve_relative=True))
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _tile_path(pattern: Path, number: int) -> Path:
        return pattern.with_name(pattern.name.replace("<UDIM>", str(number)))

    @staticmethod
    def loaded_tiles(image: bpy.types.Image) -> list[int]:
        return [t.number for t in image.tiles if t.size[0] > 0 and t.size[1] > 0]

    @classmethod
    def ensure_loaded(cls, image: bpy.types.Image) -> None:
        if image.source != "TILED":
            raise SkewImageError(f"Skew image '{image.name}' is not a tiled image")
        if not cls.loaded_tiles(image):
            image.reload()
        if not cls.loaded_tiles(image):
            raise SkewImageError(f"Skew image '{image.name}' has no loaded UDIM tile")
