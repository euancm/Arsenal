bl_info = {
    "name": "Stalker 2 Arsenal",
    "author": "euanm.com, based on OneClickRig by Artem Poletsky",
    "version": (1, 3, 0),
    "blender": (5, 2, 2),
    "location": "View3D > Sidebar > STALKER 2",
    "description": "Create STALKER 2 weapons with Rigify, CFG editing and incremental export/import",
    "warning": "",
    "wiki_url": "",
    "category": "Rigging",
}

if "bpy" in locals():
    import importlib
    importlib.reload(notifications)
    importlib.reload(generate_metarig)
    importlib.reload(convert_to_rigify)
    importlib.reload(retarget_animation)
    importlib.reload(panel)
    importlib.reload(mapping_editor)
    importlib.reload(animation)
    importlib.reload(stalker2_animation_importer)
    importlib.reload(import_weapon)
    importlib.reload(export_skeleton)
    importlib.reload(export_static_mesh)
    importlib.reload(export_animation)
    importlib.reload(export_unreal)
    if "recipe_events" in locals():
        importlib.reload(recipe_events)
    else:
        from . import recipe_events
    if "animation_variants" in locals():
        importlib.reload(animation_variants)
        if "animation_families" in locals():
            importlib.reload(animation_families)
        else:
            from . import animation_families
        if hasattr(variant_editor, 'recipe_timeline_ui'):
            importlib.reload(variant_editor.recipe_timeline_ui)
        else:
            from . import recipe_timeline_ui
        if hasattr(variant_editor, 'recipe_sidebar'):
            importlib.reload(variant_editor.recipe_sidebar)
        else:
            from . import recipe_sidebar
        importlib.reload(variant_editor)
    else:
        from . import animation_variants, animation_families, variant_editor
    importlib.reload(weapon_presets)
    if "weapon_upgrades" in locals():
        importlib.reload(weapon_upgrades)
    else:
        from . import weapon_upgrades
    if "distribution_compose" in locals():
        importlib.reload(distribution_compose)
    else:
        from . import distribution_compose
    if "weapon_distribution" in locals():
        importlib.reload(weapon_distribution)
    else:
        from . import weapon_distribution
    if "weapon_references" in locals():
        importlib.reload(weapon_references)
    else:
        from . import weapon_references
    if "upgrade_editor" in locals():
        importlib.reload(upgrade_editor)
    else:
        from . import upgrade_editor
    importlib.reload(weapon_cfg)
    if "unreal_import" in locals():
        importlib.reload(unreal_import)
    else:
        from . import unreal_import
    if "weapon_sockets" in locals():
        importlib.reload(weapon_sockets)
    else:
        from . import weapon_sockets
    if "inventory_images" in locals():
        importlib.reload(inventory_images)
    else:
        from . import inventory_images
    importlib.reload(debug_report)
    importlib.reload(setup_panel)
else:
    from . import notifications
    from . import generate_metarig
    from . import convert_to_rigify
    from . import retarget_animation
    from . import panel
    from . import mapping_editor
    from . import animation
    from . import stalker2_animation_importer
    from . import import_weapon
    from . import export_skeleton
    from . import export_static_mesh
    from . import export_animation
    from . import export_unreal
    from . import recipe_events
    from . import animation_variants, animation_families, variant_editor
    from . import weapon_presets
    from . import weapon_upgrades
    from . import distribution_compose
    from . import weapon_distribution
    from . import weapon_references
    from . import upgrade_editor
    from . import weapon_cfg
    from . import unreal_import
    from . import weapon_sockets
    from . import inventory_images
    from . import debug_report
    from . import setup_panel
import bpy

classes = (
    stalker2_animation_importer.STALKER2_AnimationImporterProperties,
    *setup_panel.CLASSES,
    *import_weapon.CLASSES,
    stalker2_animation_importer.STALKER2_PT_animation_importer_help,
    stalker2_animation_importer.STALKER2_OT_create_base_skeleton,
    stalker2_animation_importer.STALKER2_OT_scan_animations,
    stalker2_animation_importer.STALKER2_OT_import_animations,
    stalker2_animation_importer.STALKER2_OT_import_weapon,
    stalker2_animation_importer.STALKER2_PT_animation_importer,
    generate_metarig.GenerateMetarigOperator,
    convert_to_rigify.ConvertToRigifyByMappingOperator,
    retarget_animation.RetargetAnimationOperator,
    animation.AddKeyFrameOperator,
    animation.CopyGripOperator,
    animation.BakeAnimationOperator,
    panel.ARSENAL_PT_MainPanel,
    mapping_editor.MappingEntry,
    mapping_editor.GenerateMappingGuessOperator,
    mapping_editor.GenerateWeaponMappingGuessOperator,
    mapping_editor.SnapWeaponRigOperator,
    mapping_editor.CreateMappingOperator,
    mapping_editor.ARSENAL_PT_BoneMappingsPanel,
    mapping_editor.ARSENAL_IU_Props,
    mapping_editor.MappingRemoveEntryOperator,
    mapping_editor.MappingAddEntryOperator,
    mapping_editor.SaveMappingOperator,
    mapping_editor.RemoveMappingOperator,
    mapping_editor.AddPrefixOperator,
    *animation_variants.CLASSES,
    *animation_families.CLASSES,
    *variant_editor.CLASSES,
    *export_animation.CLASSES,
    *export_unreal.CLASSES,
    *weapon_cfg.CLASSES,
    *weapon_sockets.CLASSES,
    *inventory_images.CLASSES,
    *debug_report.CLASSES,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.stalker2_animation_importer = bpy.props.PointerProperty(
        type = stalker2_animation_importer.STALKER2_AnimationImporterProperties
    )
    bpy.types.Scene.arsenal_export = bpy.props.PointerProperty(type = export_animation.ARSENAL_ExportProps)
    bpy.types.Scene.arsenal_cfg = bpy.props.PointerProperty(type = weapon_cfg.ARSENAL_WeaponCfg)
    bpy.types.Scene.arsenal_setup = bpy.props.PointerProperty(type = setup_panel.ARSENAL_SetupProps)
    bpy.types.Scene.arsenal_inventory = bpy.props.PointerProperty(type=inventory_images.ARSENAL_InventoryProps)
    bpy.types.Scene.arsenal_sockets = bpy.props.PointerProperty(type=weapon_sockets.ARSENAL_SocketState)
    bpy.types.Scene.arsenal_variants = bpy.props.PointerProperty(type=animation_variants.ARSENAL_VariantState)
    bpy.types.Scene.arsenal_families = bpy.props.PointerProperty(type=animation_families.ARSENAL_FamilyState)
    bpy.types.Object.arsenal_socket_id = bpy.props.StringProperty()

    bpy.types.Scene.arsenal_ui = bpy.props.PointerProperty(type = mapping_editor.ARSENAL_IU_Props)
    animation_variants.register_handlers()
    animation_families.register_handlers()

def unregister():
    inventory_images.cancel_thumbnail_refresh()
    animation_families.unregister_handlers()
    animation_variants.unregister_handlers()
    del bpy.types.Scene.arsenal_families
    del bpy.types.Scene.arsenal_variants
    del bpy.types.Scene.stalker2_animation_importer
    del bpy.types.Scene.arsenal_export
    del bpy.types.Scene.arsenal_cfg
    del bpy.types.Scene.arsenal_setup
    del bpy.types.Scene.arsenal_inventory
    del bpy.types.Scene.arsenal_sockets
    del bpy.types.Object.arsenal_socket_id
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    del bpy.types.Scene.arsenal_ui

if __name__ == "__main__":
    register()
