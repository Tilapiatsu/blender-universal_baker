from . import (
    bake_all,
    bake_and_pack_all,
    bake_cancel,
    bake_group,
    bake_map,
    bake_target,
    baker_add,
    baker_library_add,
    baker_library_refresh,
    baker_library_remove,
    baker_remove,
    cage_auto_fit,
    custom_baker_refresh,
    find_target_source_pair,
    group_add,
    group_remove,
    log_clear,
    pack_all,
    pack_mapping_fix,
    pack_selected,
    packer_add,
    packer_remove,
    skew_correction_remove,
    source_collection_object_add,
    source_collection_object_refresh,
    source_object_add,
    source_object_remove,
    target_object_add,
    target_object_remove,
)

modules = (
    source_collection_object_add,
    source_collection_object_refresh,
    source_object_add,
    source_object_remove,
    target_object_add,
    target_object_remove,
    log_clear,
    cage_auto_fit,
    group_add,
    group_remove,
    baker_add,
    baker_remove,
    bake_all,
    bake_and_pack_all,
    bake_group,
    bake_map,
    bake_target,
    packer_add,
    packer_remove,
    bake_cancel,
    find_target_source_pair,
    pack_all,
    pack_selected,
    pack_mapping_fix,
    baker_library_add,
    baker_library_remove,
    baker_library_refresh,
    skew_correction_remove,
    custom_baker_refresh,
)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
