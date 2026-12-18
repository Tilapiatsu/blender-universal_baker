from __future__ import annotations

import os
import pprint
from pathlib import Path

import bpy
from bl_ui.utils import PresetPanel
from bpy.props import BoolProperty, StringProperty
from bpy.types import Menu, Operator, Panel

from ..constant import LOG, PRESET_VERSION
from ..properties.update_guard import suspend_updates

PRESET_SUBDIR = "ubk/bakers"

BAKER_PRESET_EXCLUDED_PROPERTIES = {
    "uuid",
    "enabled",
    "previewable",
    "images",
    "accumulated_image",
    "accumulated_producer_uuid",
    "has_image",
    "is_custom",
    "accumulated_uuid",
}


def validate_baker_preset(data):
    if not isinstance(data, list):
        raise ValueError("Invalid baker preset: expected a list")

    for index, baker_data in enumerate(data):
        if not isinstance(baker_data, dict):
            raise ValueError(f"Invalid baker data at index {index}")


def serialize_property_group(data, baker_name: str, in_baker_settings: bool = False):
    """Convert a Blender PropertyGroup into plain Python data."""

    # TODO: Need to limit serialization of properties to the one necesary by the baker

    result = {}

    for prop in data.bl_rna.properties:
        name = prop.identifier

        # Internal or non-persistent properties.
        if name == "rna_type":
            continue

        if name in BAKER_PRESET_EXCLUDED_PROPERTIES:
            continue

        if prop.is_readonly and prop.type not in ["POINTER", "COLLECTION"]:
            continue

        if hasattr(prop, "options") and "SKIP_SAVE" in prop.options:
            continue

        value = getattr(data, name)

        if prop.type in {"BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"}:
            if hasattr(prop, "is_array") and prop.is_array:
                result[name] = list(value)
            else:
                result[name] = value

        elif prop.type == "POINTER":
            if value is None:
                continue

            # Do not serialize references to Blender datablocks.
            if isinstance(value, bpy.types.ID):
                continue

            if in_baker_settings and baker_name != name:
                continue
            # Nested PropertyGroup.
            if name == "baker_settings":
                in_baker_settings = True

            result[name] = serialize_property_group(value, baker_name, in_baker_settings)

        elif prop.type == "COLLECTION":
            result[name] = [serialize_property_group(item, baker_name, in_baker_settings) for item in value]

    return result


def serialize_baker_collection(bakers):
    return [serialize_property_group(baker, f"{baker.baker.lower()}_settings") for baker in bakers]


def restore_property_group(data, values):
    """Restore serialized values into a Blender PropertyGroup."""

    with suspend_updates():
        for name, value in values.items():
            if name in ["baker"]:
                continue

            prop = data.bl_rna.properties.get(name)

            if prop is None:
                continue

            if prop.is_readonly and name != "name" and prop.type not in ["POINTER", "COLLECTION"]:
                continue

            if hasattr(prop, "options") and "SKIP_SAVE" in prop.options:
                continue

            if prop.type in {"BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"}:
                try:
                    setattr(data, name, value)
                except Exception:
                    import traceback

                    print("\n" + "=" * 80)
                    print("FAILED TO RESTORE PROPERTY")
                    print("Property group:", data.bl_rna.identifier)
                    print("Property:", name)
                    print("Property type:", prop.type)
                    print("Value:", repr(value))
                    print("Value type:", type(value))
                    print(traceback.format_exc())
                    print("=" * 80)

                    raise

            elif prop.type == "POINTER":
                try:
                    target = getattr(data, name)
                except Exception:
                    import traceback

                    print("\n" + "=" * 80)
                    print("FAILED TO RESTORE PROPERTY")
                    print("Property group:", data.bl_rna.identifier)
                    print("Property:", name)
                    print("Property type:", prop.type)
                    print("Value:", repr(value))
                    print("Value type:", type(value))
                    print(traceback.format_exc())
                    print("=" * 80)

                    raise

                if target is None:
                    continue

                if isinstance(target, bpy.types.ID):
                    continue

                restore_property_group(target, value)

            elif prop.type == "COLLECTION":
                collection = getattr(data, name)

                # Remove existing items.
                while len(collection):
                    collection.remove(len(collection) - 1)

                # Recreate items.
                for item_values in value:
                    item = collection.add()
                    restore_property_group(item, item_values)


def ensure_definition() -> None:
    from ..core.registry_baker import registry_baker
    from ..core.registry_definition import registry_definition

    for k in registry_baker:
        registry_definition.get(k)


def apply_baker_collection_preset(context, preset_data):
    from ..core.controller import BakeController

    project = context.scene.ubk_project
    group = project.bake_groups[project.active_bake_group_index]
    bakers = group.bakers

    validate_baker_preset(preset_data)

    # Remove existing bakers.
    while len(bakers):
        bakers.remove(len(bakers) - 1)

    # NOTE: Ensure Definition are loaded
    ensure_definition()

    # --------------------------------------------------
    # Pass 1: Create all bakers
    # --------------------------------------------------

    for data in preset_data:
        baker = bakers.add()
        baker = BakeController.initialize_baker(context, baker, data["baker"])

    # --------------------------------------------------
    # Pass 2: Restore properties
    # --------------------------------------------------
    for i, baker_data in enumerate(preset_data):
        restore_property_group(group.bakers[i], baker_data)

    # Reset active baker index.
    group.active_baker_index = 0

    return {"FINISHED"}


def get_preset_directory():
    return bpy.utils.user_resource(
        "SCRIPTS",
        path=f"presets/{PRESET_SUBDIR}",
        create=True,
    )


def save_baker_collection_preset(name, preset_data):
    directory = get_preset_directory()

    # Basic filename sanitization.
    filename = "".join(char for char in name if char.isalnum() or char in " _-").strip()

    if not filename:
        raise ValueError("Invalid preset name")

    filepath = os.path.join(
        directory,
        f"{filename}.py",
    )

    data_source = pprint.pformat(
        preset_data,
        indent=4,
        sort_dicts=False,
        width=100,
    )

    script = f"""\
import bpy

from universal_baker.presets.bakers import (
    apply_baker_collection_preset,
)

PRESET_VERSION = {PRESET_VERSION}
PRESET_DATA = {data_source}

apply_baker_collection_preset(
    bpy.context,
    PRESET_DATA,
)
"""

    LOG.debug(f"Write {filepath}")
    with open(filepath, "w", encoding="utf-8") as file:
        file.write(script)

    return filepath


def remove_baker_collection_preset(name: str):
    directory = get_preset_directory()
    filename = "".join(char for char in name if char.isalnum() or char in " _-").strip()

    if not filename:
        raise ValueError("Invalid preset name")

    filepath = os.path.join(
        directory,
        f"{filename}.py",
    )

    LOG.debug(f"Removing {filepath}")
    Path(filepath).unlink(missing_ok=True)


class UBK_OT_add_bakers_preset(Operator):
    bl_idname = "ubk.add_bakers_preset"
    bl_label = "Add Baker Collection Preset"

    name: StringProperty(
        name="Preset Name",
        default="New Baker Preset",
    )

    remove_name: BoolProperty(name="Remove Name", default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        self.name = self.name.replace("_", " ")

        if self.remove_name:
            try:
                remove_baker_collection_preset(self.name)
            except (OSError, ValueError) as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}

        else:
            project = context.scene.ubk_project
            group = project.bake_groups[project.active_bake_group_index]
            preset_data = serialize_baker_collection(group.bakers)

            try:
                save_baker_collection_preset(
                    self.name,
                    preset_data,
                )
            except (OSError, ValueError) as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}

            self.report(
                {"INFO"},
                f"Saved baker preset: {self.name}",
            )

        return {"FINISHED"}


class WM_MT_UBKBakersPresets(Menu):
    bl_label = "Bakers Presets"

    preset_operator = "script.execute_preset"
    preset_subdir = "ubk/bakers"

    draw = Menu.draw_preset


class UBK_PT_bakers_presets(PresetPanel, Panel):
    bl_label = "Baker Presets"

    preset_subdir = "ubk/bakers"
    preset_operator = "script.execute_preset"
    preset_add_operator = "ubk.add_bakers_preset"


classes = (
    WM_MT_UBKBakersPresets,
    UBK_OT_add_bakers_preset,
    UBK_PT_bakers_presets,
)


def register():
    from bpy.utils import register_class

    for cls in classes:
        register_class(cls)


def unregister():
    from bpy.utils import unregister_class

    for cls in reversed(classes):
        unregister_class(cls)
