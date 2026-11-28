from __future__ import annotations

from ..constant import LOG
from ..core.registry_baker import registry_baker
from ..core.registry_executor import registry_executor
from ..logger.scopes.task_scope import TaskScope
from ..logger.scopes.task_status import ScopeState
from ..logger_bake_middleware.bake_summary import EventCategory
from ..runtime.bake_targets import BakeTargets
from ..runtime.context import ExecutionContext
from ..runtime.context_bake import BakeContext
from ..runtime.session import ExecutionSession
from ..runtime.task_bake import BakeTask
from .execution_target import ExecutionTarget
from .executor_base import TaskExecutor


class BakeExecutorInternal(TaskExecutor):
    """
    Executes a Job inside the current Blender instance.
    """

    id: str = "BAKE"

    def __init__(self):
        self._cancel_requested = False

    def execute_task(self, session: ExecutionSession, execution: ExecutionTarget, task: BakeTask) -> TaskScope:
        with LOG.scope(
            task.baker_name,
            object=task.object_name,
            scope_id=1,
            baker=task.producer.name,
            width=task.output_context.output_settings.path.width,
            height=task.output_context.output_settings.path.height,
        ) as scope:
            LOG.info(
                self.init_task_message(session),
                scope_state=ScopeState.ENTER,
                category=EventCategory.MASK,
                display_in_ui=True,
            )

            ctx = BakeContext(
                session=session,
                task=task,
                baker=registry_baker[task.baker_id],
            )

            bake_objects = session.bake_objects.get(task.target_object_uuid)

            if bake_objects is None:
                raise ValueError("Target object not found")

            # NOTE: Prepare the target in case of CustomBaker
            with task.producer.prepare_execution(bake_objects) as bake_target:
                ctx.target = bake_target.target
                ctx.sources = bake_target.sources
                ctx.cage = bake_target.cage
                ctx.bake_targets = [
                    BakeTargets(
                        uuid=ctx.task.target_object_uuid,
                        target=ctx.target,
                        sources=ctx.sources,
                    )
                ]

                execution.execute(
                    session=session,
                    task=task,
                    context=ctx,
                )

        return scope

    def before_job(self, session: ExecutionSession) -> None:
        """
        Hook called before the first task.
        """
        pass

    def after_job(self, session: ExecutionSession) -> None:
        """
        Hook called after the last task.
        """

    def before_task(self, ctx: ExecutionContext) -> None:
        """
        Hook called before every task.
        """
        pass

    def after_task(self, ctx: ExecutionContext) -> None:
        """
        Hook called after every task.
        """
        pass

    def cancel(self) -> None:
        self._cancel_requested = True

    @property
    def cancelled(self) -> bool:
        return self._cancel_requested


classes = (BakeExecutorInternal,)


def register():
    for c in classes:
        registry_executor.register(c())


def unregister():
    for c in classes:
        registry_executor.unregister(c.id)
