from __future__ import annotations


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

    if target == "ACTIVE_BAKER":
        from ..core.controller import BakeController

        baker = BakeController.active_baker(context)

        if baker is None:
            raise RuntimeError("No active Baker")

        return baker.settings

    raise ValueError(f"Unknown settings target: {target}")
