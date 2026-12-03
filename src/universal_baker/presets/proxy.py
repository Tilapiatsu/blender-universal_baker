from __future__ import annotations


class PresetSettingsProxy:
    """Expose one settings object while writing to multiple targets."""

    def __init__(self, source=None, targets=None):
        object.__setattr__(self, "_source", source)
        object.__setattr__(self, "_targets", list(targets or []))

    def __getattr__(self, name):
        source = object.__getattribute__(self, "_source")

        if source is None:
            raise AttributeError(f"No source settings configured for {name!r}")

        return getattr(source, name)

    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return

        for target in object.__getattribute__(self, "_targets"):
            setattr(target, name, value)


def get_preset_settings(context, source):
    project = context.scene.ubk_project

    if source == "GLOBAL":
        return project.settings_bake

    if source == "OVERRIDE":
        group = project.bake_groups[project.active_bake_group_index]
        baker = group.bakers[group.active_baker_index]
        return baker.settings

    raise ValueError(f"Unknown preset source: {source}")


def get_preset_targets(context):
    from ..core.controller import BakeController

    project = context.scene.ubk_project

    targets = [project.settings_bake]

    group = BakeController.active_bake_group(context)
    baker = BakeController.active_baker(context)

    if baker is not None:
        targets.append(baker.settings)

    return targets
