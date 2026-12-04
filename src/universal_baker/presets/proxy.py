from __future__ import annotations

import bpy


class PresetSettingsProxy:
    def __init__(self, settings):
        object.__setattr__(self, "_settings", settings)

    def __getattr__(self, name):
        return getattr(self._settings, name)

    def __setattr__(self, name, value):
        setattr(self._settings, name, value)


def get_preset_settings(context, target):
    project = context.scene.ubk_project

    if target == "GLOBAL":
        return project.settings_bake

    if target == "BAKER":
        from ..core.controller import BakeController

        baker = BakeController.active_baker(context)

        if baker is None:
            raise RuntimeError("No active Baker")

        return baker.settings

    if target == "PACKER":
        from ..core.controller import BakeController

        packer = BakeController.active_packer(context)

        if packer is None:
            raise RuntimeError("No active Baker")

        return packer.settings

    raise ValueError(f"Unknown settings target: {target}")


def get_bakers(context):
    from ..core.controller import BakeController

    acive_bake_group = BakeController.active_bake_group(context)

    if acive_bake_group is None:
        raise RuntimeError("No active Bake Group")

    return acive_bake_group.bakers


def get_preset_format_settings(context, target):
    if target == "GLOBAL":
        return bpy.data.node_groups["UBK_INTERNAL_DO_NOT_TOUCH"].nodes["Default"].format

    if target == "BAKER":
        from ..core.controller import BakeController

        baker = BakeController.active_baker(context)

        if baker is None:
            raise RuntimeError("No active Baker")

        return bpy.data.node_groups["UBK_INTERNAL_DO_NOT_TOUCH"].nodes[baker.name].format

    if target == "PACKER":
        from ..core.controller import BakeController

        packer = BakeController.active_packer(context)

        if packer is None:
            raise RuntimeError("No active Baker")

        return bpy.data.node_groups["UBK_INTERNAL_DO_NOT_TOUCH"].nodes[packer.name].format

    raise ValueError(f"Unknown settings target: {target}")


PRESET_DEFINES = [
    "from universal_baker.presets.proxy import PresetSettingsProxy",
    "from universal_baker.presets.proxy import get_preset_settings",
    "bpy._ubk_preset_settings = PresetSettingsProxy(get_preset_settings(bpy.context, bpy._ubk_preset_target))",
]
