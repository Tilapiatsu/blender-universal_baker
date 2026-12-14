from __future__ import annotations

from uuid import uuid4

import bpy

from ..constant import LOG
from ..core.registry_accumulator import registry_accumulator
from ..core.registry_baker import registry_baker
from ..core.registry_masker import registry_masker
from ..core.registry_packer import registry_packer
from ..enum.bake_target import BakeTarget
from ..enum.channels import Channel
from ..enum.image_layout import ImageLayout
from ..factories.settings_bake import BakeSettingsResolver
from ..factories.settings_cage import CageSettingsResolver
from ..factories.settings_output import OutputContextResolver, UvOwnershipOutputContextResolver
from ..factories.settings_pack import PackSettingsResolver
from ..resources.ownership import OwnershipDatas
from ..resources.uv import UVLayout
from ..runtime import color_management_info
from ..runtime.bake_targets import BakeTargets
from ..runtime.job import Job
from ..runtime.label_set import LabelSet
from ..runtime.settings_accumulate import AccumulateSettings
from ..runtime.task_accumulate import AccumulateTask
from ..runtime.task_bake import BakeTask
from ..runtime.task_mask_buffer import MaskBufferTask
from ..runtime.task_ownership_mask import UvOwnershipTask
from ..runtime.task_pack import PackingChannel, PackingTask
from ..runtime.tile_set import TileSet
from ..runtime.uv_ownership_mask import UvOwnershipMask
from ..services.project import ProjectService
from ..services.uv import UVService


class ExecutionPlanner:
    """Converts the project into executable bake tasks."""

    def build_job(
        self,
        project,
        register_bakers: bool = False,
        register_packers: bool = False,
        # Indexes == -1 means to create task for all. If indexes >= 0, only processed the inputed index
        group_index: int = -1,
        baker_index: int = -1,
        target_index: int = -1,
        packer_index: int = -1,
    ) -> Job:
        from .controller import BakeController

        bg_objects = []
        all_bake_targets = []
        # NOTE: First loop to register background Objects
        for grp_idx, group in enumerate(project.bake_groups):
            if group_index == -1:
                if not group.enabled:
                    continue
            elif group_index >= 0 and grp_idx == group_index:
                pass
            else:
                continue

            active_targets = [obj for obj in group.target_objects if obj.enabled and obj.object is not None]

            for obj in active_targets:
                if obj.have_source:
                    ProjectService.refresh_all_source_collection_objects(bpy.context, obj)
                    bg_objects += obj.enabled_source_object_list
                else:
                    bg_objects.append(obj.object)

                all_bake_targets.append(
                    BakeTargets(
                        uuid=obj.uuid,
                        target=obj.object,
                        sources=obj.enabled_source_object_list,
                    )
                )

        job = Job()

        # NOTE: Second Loop to actually build the job
        for grp_idx, group in enumerate(project.bake_groups):
            if group_index == -1:
                if not group.enabled:
                    continue
            elif group_index >= 0 and grp_idx == group_index:
                pass
            else:
                continue

            active_targets = [obj for obj in group.target_objects if obj.enabled and obj.object is not None]
            bake_targets = [
                obj
                for idx, obj in enumerate(group.target_objects)
                if ((target_index == -1 and obj.enabled) or target_index == idx) and obj.object is not None
            ]

            has_multiple_targets = len(active_targets) > 1

            # TODO: Need to be able to load a collection as a background object ( containing lights, meshes, or anything
            # that could affect the result ). The collection need to be plugged as a baker parameter, and will be
            # loaded on top of everything else in the scene

            # Image baking needs UV layouts, UDIM detection and (when multiple
            # targets share an image) UV ownership. Color-attribute baking is
            # object-local and deliberately bypasses this entire branch.
            is_image_target = group.bake_target == BakeTarget.IMAGE_TEXTURES.value

            job.scene_prepare.bake_to_image = is_image_target

            object_tiles = {}
            group_tiles = ()
            ownership_task = None

            # Scene preparation is required for both destinations. Do this
            # independently from UV discovery so color-attribute baking also
            # gets evaluated targets, cages and source visibility setup.
            for obj in bake_targets:
                job.scene_prepare.add_target_object(obj)

            if is_image_target:
                # Store UDIM UV information.
                for obj in bake_targets:
                    udim_tiles = UVService.detect_udim_tiles(obj.object, obj.uv_layer)
                    if not udim_tiles:
                        LOG.critical(
                            f"{obj.object.name} has no valid UV layout for image baking.",
                            display_in_ui=True,
                        )
                        return job

                    LOG.info(f"{len(udim_tiles)} UDIM tile(s) detected for {obj.object.name}:")
                    LOG.info(f"{udim_tiles}")
                    for u in udim_tiles:
                        LOG.info(str(UVService.tile_number(u[0], u[1])))

                    group_tiles = tuple(set(group_tiles).union(set(udim_tiles)))
                    object_tiles[obj.object.name] = udim_tiles

                uv_layout = UVLayout(
                    image_layout=ImageLayout.UDIM if group.detect_udim else ImageLayout.SINGLE,
                    udim_tiles=group_tiles,
                )

                if has_multiple_targets:
                    ownership_datas = OwnershipDatas()
                    for obj in active_targets:
                        ownership_datas.add(name=obj.object.name, uuid=obj.uuid, uv_layer=obj.uv_layer)

                    output_context = UvOwnershipOutputContextResolver.resolve(
                        group=group,
                        scene=bpy.context.scene,
                        global_settings=project.settings_bake,
                        baker_index=baker_index,
                    )

                    ownership_mask = UvOwnershipMask(
                        labels=LabelSet(),
                        resolution=(
                            output_context.output_settings.path.width,
                            output_context.output_settings.path.height,
                        ),
                    )

                    ownership_task = UvOwnershipTask(
                        uuid=str(uuid4()),
                        name="UVOwnership",
                        scope=LOG.scope("UV Ownership", ui_channel="uv_ownership", parent=job.scope),
                        enabled=True,
                        output_context=output_context,
                        color_management_info=color_management_info.ColorManagementInfo(),
                        bake_group_uuid=group.uuid,
                        uv_layout=uv_layout,
                        result=TileSet(),
                        ownership_datas=ownership_datas,
                        ownership_mask=ownership_mask,
                    )

                    job.add_task(ownership_task)

            for bk_idx, baker in enumerate(group.bakers):
                if not register_bakers:
                    continue

                if baker_index == -1:
                    if not baker.enabled:
                        continue
                elif baker_index >= 0 and bk_idx == baker_index:
                    pass
                else:
                    continue

                settings = BakeSettingsResolver.resolve(
                    project.settings_bake,
                    baker.settings if baker.override_settings else None,
                )

                output_context = OutputContextResolver.resolve(
                    group_name=group.name,
                    baker=baker,
                    scene=bpy.context.scene,
                    global_settings=project.settings_bake,
                    override_settings=baker.settings if baker.override_settings else None,
                )

                for trt_idx, obj in enumerate(bake_targets):
                    if is_image_target:
                        if obj.object.name not in object_tiles:
                            LOG.critical(f"{obj.object.name} has invalid UVs.", display_in_ui=True)
                            continue

                        uv_layout = UVLayout(
                            image_layout=ImageLayout.UDIM if group.detect_udim else ImageLayout.SINGLE,
                            udim_tiles=object_tiles[obj.object.name],
                        )
                    else:
                        # BakeTask supports a missing UV layout for destinations
                        # that write directly to mesh data.
                        uv_layout = None

                    obj.ensure_cage_object()

                    settings_cage = CageSettingsResolver.resolve(obj.settings_cage)
                    baker_producer = registry_baker[baker.baker]

                    task = BakeTask(
                        name=baker.name,
                        scope=LOG.scope(f"Baking {obj.object.name}", ui_channel="bake", parent=job.scope),
                        bake_group_uuid=group.uuid,
                        uuid=str(uuid4()),
                        baker_uuid=baker.uuid,
                        enabled=True,
                        bake_targets=all_bake_targets,
                        output_context=output_context,
                        color_management_info=baker_producer.color_management_info,
                        target_object_uuid=obj.uuid,
                        sources=obj.enabled_source_object_list,
                        bg_objects=bg_objects,
                        producer=baker_producer,
                        settings=settings,
                        image_name=baker.name,
                        has_multiple_targets=has_multiple_targets,
                        uv_layer=obj.uv_layer if is_image_target else None,
                        uv_layout=uv_layout,
                        result=TileSet(),
                        settings_cage=settings_cage,
                    )

                    job.add_task(task)

                    if is_image_target and len(bake_targets) > 1:
                        assert ownership_task is not None
                        masker_producer = registry_masker["APPLY_MASK"]

                        task = MaskBufferTask(
                            uv_ownership_task=ownership_task,
                            scope=LOG.scope(f"Masking {obj.object.name}", ui_channel="mask", parent=job.scope),
                            uuid=str(uuid4()),
                            baker_uuid=baker.uuid,
                            target_object_uuid=obj.uuid,
                            name="Apply Mask",
                            enabled=True,
                            output_context=output_context,
                            color_management_info=masker_producer.color_management_info,
                            bake_group_uuid=group.uuid,
                            uv_layout=uv_layout,
                            has_multiple_targets=has_multiple_targets,
                            producer=masker_producer,
                            result=TileSet(),
                        )

                        job.add_task(task)

                if not is_image_target or not has_multiple_targets:
                    continue

                uv_layout = UVLayout(
                    image_layout=ImageLayout.UDIM if group.detect_udim else ImageLayout.SINGLE,
                    udim_tiles=group_tiles,
                )

                settings_accumulator = AccumulateSettings(baker_uuid=baker.uuid)

                accumulator_producer = registry_accumulator[registry_baker[baker.baker].accumulator_id]

                task = AccumulateTask(
                    name=baker.name,
                    scope=LOG.scope(f"Accumulate {baker.name}", ui_channel="accumulate", parent=job.scope),
                    uuid=str(uuid4()),
                    enabled=True,
                    output_context=output_context,
                    color_management_info=accumulator_producer.color_management_info,
                    bake_group_uuid=group.uuid,
                    baker_name=baker.baker,
                    baker_uuid=baker.uuid,
                    producer=accumulator_producer,
                    image_name=baker.name,
                    settings=settings_accumulator,
                    uv_layout=uv_layout,
                    result=TileSet(),
                )
                job.add_task(task)

            # Packing is currently an image-only operation. A color-attribute
            # bake group has no image outputs for packers to consume.
            if not register_packers:
                continue

            if not is_image_target:
                if group.packers:
                    LOG.warning(
                        f"Skipping packers in '{group.name}': packing is currently available only for image destinations.",
                        display_in_ui=True,
                    )
                continue

            uv_layout = UVLayout(
                image_layout=ImageLayout.UDIM if group.detect_udim else ImageLayout.SINGLE,
                udim_tiles=group_tiles,
            )

            for pk_idx, packer in enumerate(group.packers):
                if packer_index == -1:
                    if not packer.enabled:
                        continue
                elif packer_index >= 0 and pk_idx == packer_index:
                    pass
                else:
                    continue

                red_baker = BakeController.get_baker_from_uuid(packer.mappings[0].source_map_uuid)
                green_baker = BakeController.get_baker_from_uuid(packer.mappings[1].source_map_uuid)
                blue_baker = BakeController.get_baker_from_uuid(packer.mappings[2].source_map_uuid)
                alpha_baker = BakeController.get_baker_from_uuid(packer.mappings[3].source_map_uuid)

                red = PackingChannel(
                    enabled=packer.mappings[0].enabled,
                    source_map_uuid=packer.mappings[0].source_map_uuid,
                    source_map_name=red_baker.baker if red_baker else "NONE",
                    source_channel=Channel(packer.mappings[0].source_channel),
                    destination_channel=Channel(packer.mappings[0].destination_channel),
                )
                green = PackingChannel(
                    enabled=packer.mappings[1].enabled,
                    source_map_uuid=packer.mappings[1].source_map_uuid,
                    source_map_name=green_baker.baker if green_baker else "NONE",
                    source_channel=Channel(packer.mappings[1].source_channel),
                    destination_channel=Channel(packer.mappings[1].destination_channel),
                )
                blue = PackingChannel(
                    enabled=packer.mappings[2].enabled,
                    source_map_uuid=packer.mappings[2].source_map_uuid,
                    source_map_name=blue_baker.baker if blue_baker else "NONE",
                    source_channel=Channel(packer.mappings[2].source_channel),
                    destination_channel=Channel(packer.mappings[2].destination_channel),
                )
                alpha = PackingChannel(
                    enabled=packer.mappings[3].enabled,
                    source_map_uuid=packer.mappings[3].source_map_uuid,
                    source_map_name=alpha_baker.baker if alpha_baker else "NONE",
                    source_channel=Channel(packer.mappings[3].source_channel),
                    destination_channel=Channel(packer.mappings[3].destination_channel),
                )

                pack_settings = PackSettingsResolver.resolve(
                    project.settings_bake,
                    packer.settings if packer.override_settings else None,
                )

                output_context = OutputContextResolver.resolve(
                    group_name=group.name,
                    scene=bpy.context.scene,
                    global_settings=project.settings_bake,
                    packer=packer,
                    override_settings=packer.settings if packer.override_settings else None,
                )

                packer_produer = registry_packer[packer.packer]
                task = PackingTask(
                    name=packer.name,
                    scope=LOG.scope(f"Packing {packer.image_name}", ui_channel="pack", parent=job.scope),
                    uuid=str(uuid4()),
                    bake_group_uuid=group.uuid,
                    enabled=True,
                    output_context=output_context,
                    color_management_info=packer_produer.color_management_info,
                    producer=packer_produer,
                    image_name=packer.image_name,
                    settings=pack_settings,
                    red=red,
                    green=green,
                    blue=blue,
                    alpha=alpha,
                    uv_layout=uv_layout,
                    result=TileSet(),
                )
                job.add_task(task)

        LOG.info(str(job))
        return job
