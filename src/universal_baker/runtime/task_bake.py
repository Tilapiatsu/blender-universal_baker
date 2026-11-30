from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import bpy

if TYPE_CHECKING:
    from ..bakers.base import BakerBase
    from ..parameters_definition.baker_settings import UBK_BakerSettings
    from ..properties.object import UBK_TargetObject
    from ..runtime.color_management_info import ColorManagementInfo
    from .output_context import OutputContext

from ..constant import LOG, UBK_SUBFOLDER_OBJECT_BUFFER
from ..core.output_resolver import OutputResolver
from ..logger.scopes.task_status import ScopeState
from ..logger_bake_middleware.bake_summary import BakeStatus, EventCategory
from ..runtime.bake_targets import BakeTargets
from ..runtime.settings_bake import BakeSettings
from ..runtime.settings_cage import CageSettings
from .task import OutputTask


@dataclass(slots=True, frozen=True)
class BakeTask(OutputTask):
    output_context: OutputContext
    color_management_info: ColorManagementInfo

    baker_uuid: str
    target_object_uuid: str
    sources: list[bpy.types.Object]
    bg_objects: list[bpy.types.Object]
    producer: BakerBase
    settings: BakeSettings
    settings_cage: CageSettings
    image_name: str
    uv_layer: str | None
    bake_targets: list[BakeTargets]
    id: str = "BAKE"

    has_multiple_targets: bool = False

    @property
    def baker_settings(self) -> UBK_BakerSettings | None:
        from ..core.controller import BakeController

        baker = BakeController.get_baker_from_uuid(self.baker_uuid)

        if baker is None:
            return None

        return baker.baker_settings

    @property
    def target(self) -> UBK_TargetObject:
        from ..core.controller import BakeController

        target = BakeController.get_target_object_from_uuid(self.target_object_uuid)

        if target is None:
            raise AttributeError

        assert target is not None

        return target

    @property
    def object_name(self) -> str:
        return self.target.object.name

    @property
    def baker_id(self) -> str:
        return self.producer.id

    @property
    def output_name(self) -> str:
        return f"{self.object_name}_{self.image_name.replace(' ', '_')}"

    @property
    def baker_name(self) -> str:
        return self.producer.name

    @property
    def selected_to_active(self) -> bool:
        return len(self.sources) > 0

    @property
    def absolute_filepath(self) -> Path:
        if self.uv_layout is None:
            raise RuntimeError("A color-attribute bake task has no image filepath")

        file_output = OutputResolver.resolve(
            self.output_context,
            self.uv_layout.image_layout,
            self.object_name if self.has_multiple_targets else None,
            UBK_SUBFOLDER_OBJECT_BUFFER if self.has_multiple_targets else None,
        )

        return file_output.absolute_path

    @property
    def use_cage(self) -> bool:
        return len(self.sources) > 0

    def __repr__(self) -> str:
        result = f"BAKER_{self.baker_id} | {self.object_name:100} "
        return result

    def notify_finished(self, time_elapsed: float) -> None:
        LOG.info(
            message=f"{self.baker_id.capitalize()} succeeded",
            category=EventCategory.BAKE,
            scope_state=ScopeState.EXIT,
            scope_duration=time_elapsed,
            data={
                "status": BakeStatus.SUCCESS,
                "object": self.object_name,
                "image": self.image_name,
            },
            display_in_ui=True,
        )

    def notify_failed(self, time_elapsed: float, error: str) -> None:
        LOG.error(
            message=f"{self.baker_id.capitalize()} failed",
            category=EventCategory.BAKE,
            scope_state=ScopeState.EXIT,
            scope_duration=time_elapsed,
            data={
                "status": BakeStatus.FAIL,
                "object": self.object_name,
                "image": self.image_name,
            },
            display_in_ui=True,
        )
        LOG.error(
            message=error,
            category=EventCategory.BAKE,
            data={
                "status": BakeStatus.FAIL,
            },
            display_in_ui=True,
        )
