"""Inventory preview regression tests, using disposable synthetic weapon geometry.

blender --background --factory-startup --python-exit-code 1 --python test_inventory_images.py
No external weapon project is required or saved. Real Eevee renders run in a temporary directory.
"""
import os
import ast
import json
from pathlib import Path
from contextlib import nullcontext
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stalker2_arsenal as addon
from stalker2_arsenal import inventory_images as inventory, import_weapon, weapon_cfg, export_unreal


class TextureCacheTests(unittest.TestCase):
    def test_reticle_cache_keeps_manifest_and_skips_atlas_until_pixels_change(self):
        from stalker2_arsenal import scope_reticles
        from stalker2_arsenal.animation_cache import AssetCache
        image = bpy.data.images.new('CachedReticle', 2, 2, alpha=True)
        try:
            with tempfile.TemporaryDirectory() as folder:
                image.pixels.foreach_set([0.2, 0.3, 0.4, 1.0] * 4)
                settings = SimpleNamespace(reticle_image=image, reticle_custom_colours=False)
                item = {'settings': settings, 'kind': 'scope', 'name': 'scope',
                        'object': SimpleNamespace(name='scope')}
                info = {'output_root': folder, 'mesh_name': 'test', 'template': 'udp',
                        'attachments': [item], 'asset_cache': AssetCache(folder)}
                with patch.object(scope_reticles, 'mark_slot', return_value='scope_mark'), \
                        patch.object(scope_reticles, 'build_atlas', wraps=scope_reticles.build_atlas) as build:
                    first = scope_reticles.export_reticles(info, folder, export_unreal.relative)
                    second = scope_reticles.export_reticles(info, folder, export_unreal.relative)
                    self.assertEqual(first, second)
                    self.assertEqual(build.call_count, 1)
                    image.pixels[0] = 0.8
                    scope_reticles.export_reticles(info, folder, export_unreal.relative)
                    self.assertEqual(build.call_count, 2)
        finally:
            bpy.data.images.remove(image)

    def test_file_texture_uses_unsaved_and_packed_pixels_instead_of_old_png(self):
        from stalker2_arsenal.animation_cache import AssetCache
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, 'source.png')
            target = os.path.join(folder, 'target.png')
            generated = bpy.data.images.new('TextureSource', 2, 2, alpha=True)
            generated.pixels.foreach_set([0.2, 0.3, 0.4, 1.0] * 4)
            export_unreal.write_texture(generated, source)
            bpy.data.images.remove(generated)
            image = bpy.data.images.load(source, check_existing=False)
            try:
                cache = AssetCache(folder)
                export_unreal.write_texture(image, target, cache=cache)
                original = Path(target).read_bytes()
                self.assertEqual(original, Path(source).read_bytes())
                image.pixels[0] = 0.9
                self.assertTrue(image.is_dirty)
                export_unreal.write_texture(image, target, cache=cache)
                self.assertNotEqual(original, Path(target).read_bytes())
                image.pack()
                image.pixels[0] = 0.5
                export_unreal.write_texture(image, target, cache=cache)
                packed = Path(target).read_bytes()
                stamp = os.stat(target).st_mtime_ns
                export_unreal.write_texture(image, target, cache=cache)
                self.assertEqual(stamp, os.stat(target).st_mtime_ns)
                self.assertEqual(packed, Path(target).read_bytes())
            finally:
                bpy.data.images.remove(image)

    def test_generated_pixels_missing_and_replaced_outputs(self):
        from stalker2_arsenal.animation_cache import AssetCache
        image = bpy.data.images.new('CachePixels', 2, 2, alpha=True)
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, 'image.png')
                cache = AssetCache(folder)
                image.pixels.foreach_set([0.2, 0.3, 0.4, 1.0] * 4)
                export_unreal.write_texture(image, path, cache=cache)
                first = Path(path).read_bytes()
                stamp = os.stat(path).st_mtime_ns
                cache.save()
                cache = AssetCache(folder)
                export_unreal.write_texture(image, path, cache=cache)
                self.assertEqual(os.stat(path).st_mtime_ns, stamp)
                image.pixels[0] = 0.8
                export_unreal.write_texture(image, path, cache=cache)
                changed = Path(path).read_bytes()
                self.assertNotEqual(first, changed)
                Path(path).write_bytes(b'damaged')
                export_unreal.write_texture(image, path, cache=cache)
                self.assertEqual(Path(path).read_bytes(), changed)
                os.remove(path)
                export_unreal.write_texture(image, path, cache=cache)
                self.assertEqual(Path(path).read_bytes(), changed)
                export_unreal.write_texture(image, path, cache=cache, force=True)
        finally:
            bpy.data.images.remove(image)


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        addon.register()

    @classmethod
    def tearDownClass(cls):
        addon.unregister()

    def setUp(self):
        self.original_scene = bpy.context.window.scene
        self.existing = {
            name: set(getattr(bpy.data, name)) for name in
            ('scenes', 'objects', 'collections', 'meshes', 'armatures', 'actions', 'cameras', 'lights',
             'worlds', 'node_groups', 'images', 'textures', 'materials')
        }
        self.source = bpy.data.scenes.new('Test Weapon Scene')
        bpy.context.window.scene = self.source
        self.source.frame_set(37)
        self.source.render.resolution_x = 333
        self.source.render.resolution_y = 222
        data = bpy.data.armatures.new('Test Weapon Armature')
        self.rig = bpy.data.objects.new('Test Weapon Rig', data)
        self.source.collection.objects.link(self.rig)
        self.rig[import_weapon.RIG_MARKER] = True
        bpy.context.view_layer.objects.active = self.rig
        self.rig.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        for index, name in enumerate(('Weapon', 'jnt_magazine', 'jnt_bullet')):
            bone = data.edit_bones.new(name)
            bone.head = (0, 0, index)
            bone.tail = (0, 1, index)
        bpy.ops.object.mode_set(mode='OBJECT')
        collection = data.collections.new('Weapon')
        for bone in data.bones:
            collection.assign(bone)
        self.body = self.mesh('Weapon Body', 'Weapon', (0, 0, 0))
        self.full = self.mesh('Test_mag_full', 'jnt_magazine', (0, 0, -1))
        self.empty = self.mesh('Test_mag_empty', 'jnt_magazine', (0, 0, -1))
        self.extended = self.mesh('Test_mag_extended_full', 'jnt_magazine', (0, 0, -2))
        self.extended_empty = self.mesh('Test_mag_extended_empty', 'jnt_magazine', (0, 0, -2))
        self.bullet = self.mesh('Bullet', 'jnt_bullet', (0, 0, 1))
        self.player = self.mesh('Player Model', None, (4, 0, 0))
        self.silencer = self.mesh('SM_silen_1', 'Weapon', (0, 3, 0))
        self.laser = self.mesh('SM_laser_1', 'Weapon', (0, 2, 0))
        cfg = self.source.arsenal_cfg
        for name, full, empty, preinstalled in (
                ('Default', self.full, self.empty, True),
                ('Extended', self.extended, self.extended_empty, False)):
            item = cfg.magazines.add()
            item.name = name
            item.full_object = full
            item.empty_object = empty
            item.preinstalled = preinstalled
        self.source.arsenal_ui.weapon_rig = self.rig
        bone = self.rig.pose.bones['jnt_magazine']
        bone.keyframe_insert('location', frame=1)
        self.rig.animation_data.action.name = 'idle'
        from stalker2_arsenal import export_animation
        self.idle_rig = patch.object(export_animation, 'find_export_rig', return_value=(self.rig, self.rig))
        self.idle_rig.start()
        self.addCleanup(self.idle_rig.stop)
        mapping = [(bone.name, bone.name, 'rot_loc') for bone in data.bones]
        mapper = patch.object(export_animation, 'resolve_animation_mapping', return_value=(mapping, []))
        mapper.start()
        self.addCleanup(mapper.stop)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        inventory.cancel_thumbnail_refresh()
        bpy.context.window.scene = self.original_scene
        for name, existing in self.existing.items():
            blocks = getattr(bpy.data, name)
            for block in list(blocks):
                if block not in existing and not (name == 'images' and block.type == 'RENDER_RESULT'):
                    blocks.remove(block, do_unlink=True)

    def mesh(self, name, bone, location):
        data = bpy.data.meshes.new(name)
        mesh = bmesh.new()
        bmesh.ops.create_cube(mesh, size=1)
        mesh.to_mesh(data)
        mesh.free()
        obj = bpy.data.objects.new(name, data)
        self.source.collection.objects.link(obj)
        obj.location = location
        if bone:
            obj.parent = self.rig
            group = obj.vertex_groups.new(name=bone)
            group.add(list(range(len(data.vertices))), 1, 'REPLACE')
            modifier = obj.modifiers.new('Weapon Deform', 'ARMATURE')
            modifier.object = self.rig
        return obj

    def mount(self, socket):
        marker = bpy.data.objects.new(socket, None)
        self.source.collection.objects.link(marker)
        marker.parent, marker.parent_type, marker.parent_bone = self.rig, 'BONE', 'Weapon'
        entry = self.source.arsenal_sockets.entries.add()
        entry.socket_name, entry.marker = socket, marker

    def test_template_is_asset_free_and_links_are_correct(self):
        dependencies = {name: set(getattr(bpy.data, name)) for name in
                        ('meshes', 'materials', 'images', 'armatures', 'actions', 'texts')}
        with bpy.data.libraries.load(inventory.TEMPLATE, link=False) as (_available, loaded):
            loaded.scenes = [inventory.SCENE_NAME]
        scene = loaded.scenes[0]
        self.assertEqual(len(scene.objects), 7)
        self.assertEqual({obj.type for obj in scene.objects}, {'CAMERA', 'LIGHT'})
        self.assertEqual(len([o for o in scene.objects if o.name.startswith('Sun_Arsenal')]), 4)
        self.assertTrue(scene.render.film_transparent)
        self.assertEqual(scene.render.image_settings.color_mode, 'RGBA')
        self.assertEqual([layer.name for layer in scene.view_layers], [inventory.LAYER_NAME])
        self.assertIn('ShaderNodeTexSky', {n.bl_idname for n in scene.world.node_tree.nodes})
        for node in scene.compositing_node_group.nodes:
            if node.type == 'R_LAYERS':
                self.assertEqual(node.scene, scene)
                self.assertEqual(node.layer, inventory.LAYER_NAME)
        self.assertFalse(scene.camera.data.background_images)
        self.assertEqual({obj.name for obj in scene.objects if obj.type == 'CAMERA'},
                         {f'Camera_ArsenalInventory_{role}' for role in inventory.CAMERAS.values()})
        for obj in scene.objects:
            if obj.type == 'CAMERA':
                self.assertEqual(obj.data.clip_start, 1.0)
        for name, before in dependencies.items():
            self.assertEqual(set(getattr(bpy.data, name)), before, name)
        trees = [scene.compositing_node_group]
        checked = set()
        while trees:
            tree = trees.pop()
            if tree in checked:
                continue
            checked.add(tree)
            for node in tree.nodes:
                self.assertNotEqual(node.type, 'OUTPUT_FILE')
                if node.type == 'GROUP' and node.node_tree:
                    trees.append(node.node_tree)

    def test_scene_creation_is_isolated_and_idempotent(self):
        before = set(self.source.objects)
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory
        self.assertEqual(state.source_scene, self.source)
        self.assertEqual(self.source.arsenal_inventory.render_scene, scene)
        self.assertEqual(set(self.source.objects), before)
        self.assertEqual(self.source.frame_current, 37)
        self.assertEqual(self.source.render.resolution_x, 333)
        self.assertEqual(bpy.context.scene, self.source)
        self.assertNotIn(self.player, scene.objects.values())
        self.assertNotIn(self.rig, scene.objects.values())
        geometry = list(state.geometry.objects)
        self.assertEqual({o.get('arsenal_inventory_source') for o in geometry},
                         {self.body, self.full, self.empty, self.extended, self.extended_empty})
        for obj in geometry:
            self.assertIsNot(obj.data, obj['arsenal_inventory_source'].data)
            self.assertIsNone(obj.parent)
            self.assertFalse(any(m.type == 'ARMATURE' for m in obj.modifiers))
        camera = scene.camera
        camera.location.x += 3
        position = camera.location.copy()
        self.assertEqual(inventory.ensure_scene(bpy.context, self.source), scene)
        self.assertEqual(camera.location, position)
        visible = {obj['arsenal_inventory_source'] for obj in geometry if not obj.hide_render}
        self.assertEqual(visible, {self.body, self.full})

    def test_creation_preserves_all_authored_camera_settings_without_fitting(self):
        with bpy.data.libraries.load(inventory.TEMPLATE, link=False) as (_available, loaded):
            loaded.scenes = [inventory.SCENE_NAME]
        template = loaded.scenes[0]
        template.view_layers[inventory.LAYER_NAME].update()
        scene = inventory.ensure_scene(bpy.context, self.source)
        for family, role in inventory.CAMERAS.items():
            expected = inventory.template_camera(template, role)
            actual = getattr(scene.arsenal_inventory, f'{family}_camera')
            self.assertEqual(actual.matrix_world, expected.matrix_world)
            for prop in expected.data.bl_rna.properties:
                if prop.identifier == 'show_background_images':
                    continue
                if prop.type in {'BOOLEAN', 'INT', 'FLOAT', 'STRING', 'ENUM'} \
                        and prop.identifier not in bpy.types.ID.bl_rna.properties:
                    a, b = getattr(actual.data, prop.identifier), getattr(expected.data, prop.identifier)
                    is_array = getattr(prop, 'is_array', False)
                    if family == 'upgrade' and prop.identifier == 'clip_end':
                        self.assertEqual(a, 80000.0)
                        continue
                    self.assertEqual(tuple(a) if is_array else a, tuple(b) if is_array else b,
                                     (family, prop.identifier))
        self.assertEqual(scene.arsenal_inventory.camera_layout, inventory.CAMERA_LAYOUT)

    def test_existing_studio_preserves_custom_lighting_and_camera_settings(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        sun = next(obj.data for obj in scene.objects if obj.type == 'LIGHT')
        background = next(node for node in scene.world.node_tree.nodes if node.type == 'BACKGROUND')
        sun.energy = 17
        background.inputs['Strength'].default_value = 0.37
        scene.arsenal_inventory.upgrade_camera.data.clip_end = 12345
        with patch.object(inventory, 'apply_studio_settings') as reset:
            inventory.ensure_scene(bpy.context, self.source)
            inventory.sync_geometry(bpy.context, self.source)
        reset.assert_not_called()
        self.assertEqual(sun.energy, 17)
        self.assertAlmostEqual(background.inputs['Strength'].default_value, 0.37)
        self.assertEqual(scene.arsenal_inventory.upgrade_camera.data.clip_end, 12345)
        bpy.data.scenes.remove(self.source.arsenal_inventory.upgrade_render_scene)
        upgrade = inventory.ensure_scene(bpy.context, self.source, 'upgrade')
        self.assertEqual(upgrade.arsenal_inventory.upgrade_camera.data.clip_end, 12345)
        self.assertEqual(sun.energy, 17)
        self.assertAlmostEqual(background.inputs['Strength'].default_value, 0.37)

    def test_upgrade_studio_has_independent_geometry_lighting_world_and_compositor(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        upgrade = inventory.ensure_scene(bpy.context, self.source, 'upgrade')
        self.assertEqual(upgrade, self.source.arsenal_inventory.upgrade_render_scene)
        self.assertNotEqual(scene, upgrade)
        self.assertNotEqual(scene.world, upgrade.world)
        self.assertNotEqual(scene.compositing_node_group, upgrade.compositing_node_group)
        self.assertTrue(set(scene.objects).isdisjoint(upgrade.objects))
        self.assertEqual(upgrade.camera, upgrade.arsenal_inventory.upgrade_camera)
        self.assertEqual((upgrade.render.resolution_x, upgrade.render.resolution_y), (1940, 800))
        light = next(obj for obj in upgrade.objects if obj.type == 'LIGHT')
        light.data.energy = 19
        self.assertFalse(any(obj.data == light.data for obj in scene.objects if obj.type == 'LIGHT'))
        inventory.ensure_scene(bpy.context, self.source)
        self.assertEqual(light.data.energy, 19)
        inventory.sync_geometry(bpy.context, self.source, family='upgrade')
        self.assertTrue(upgrade.arsenal_inventory.geometry.objects)

    def test_new_studios_preview_idle_geometry_and_light_their_own_camera_side(self):
        bone = self.rig.pose.bones['jnt_magazine']
        bone.location.x = 4
        bone.keyframe_insert('location', frame=1)
        for family in ('inventory', 'upgrade'):
            scene = inventory.ensure_scene(bpy.context, self.source, family)
            clone = next(obj for obj in scene.arsenal_inventory.geometry.objects
                         if obj['arsenal_inventory_source'] == self.full)
            self.assertAlmostEqual(clone.data.vertices[0].co.x - self.full.data.vertices[0].co.x, 4)
            key = next(obj for obj in scene.objects if obj.type == 'LIGHT')
            toward_camera = scene.camera.matrix_world.to_quaternion() @ Vector((0, 0, 1))
            toward_light = key.matrix_world.to_quaternion() @ Vector((0, 0, 1))
            self.assertGreater(toward_camera.dot(toward_light), 0.7)
        self.assertEqual(self.source.frame_current, 37)

    def test_initial_import_creates_studio_without_idle_but_render_requires_idle(self):
        bpy.data.actions.remove(self.rig.animation_data.action)
        scene = inventory.ensure_scene(bpy.context, self.source)
        self.assertIsNotNone(scene.world)
        self.assertTrue(scene.arsenal_inventory.geometry.objects)
        with self.assertRaisesRegex(RuntimeError, 'one retargeted idle'):
            inventory.render_preview(bpy.context, self.source, 'inventory')

    def test_sync_updates_mesh_without_changing_production_pose_or_camera(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        self.body.data.vertices[0].co.x += 2
        self.rig.pose.bones['Weapon'].location.y = 5
        camera_matrix = scene.camera.matrix_world.copy()
        inventory.sync_geometry(bpy.context, self.source)
        clone = next(obj for obj in scene.arsenal_inventory.geometry.objects
                     if obj['arsenal_inventory_source'] == self.body)
        self.assertEqual(clone.data.vertices[0].co, self.body.data.vertices[0].co)
        self.assertEqual(self.rig.pose.bones['Weapon'].location.y, 5)
        self.assertEqual(scene.camera.matrix_world, camera_matrix)
        self.assertEqual(self.source.frame_current, 37)
        self.assertTrue(self.body.modifiers)

    def test_shared_camera_fit_contains_body_and_longest_magazine(self):
        self.extended.location.z = -5
        bpy.context.view_layer.update()
        scene = inventory.ensure_scene(bpy.context, self.source)
        clipping = {family: (getattr(scene.arsenal_inventory, f'{family}_camera').data.clip_start,
                            getattr(scene.arsenal_inventory, f'{family}_camera').data.clip_end)
                    for family in inventory.CAMERAS}
        inventory.fit_cameras(scene)
        for family, expected in clipping.items():
            camera = getattr(scene.arsenal_inventory, f'{family}_camera')
            self.assertEqual((camera.data.clip_start, camera.data.clip_end), expected)
        objects = [obj for obj in scene.arsenal_inventory.geometry.objects
                   if obj['arsenal_inventory_source'] in (self.body, self.full, self.extended)]
        for family in ('inventory', 'upgrade', 'standalone'):
            scene.render.resolution_x, scene.render.resolution_y = inventory.SIZES[family]
            camera = getattr(scene.arsenal_inventory, f'{family}_camera')
            for obj in objects:
                if family == 'standalone' and obj['arsenal_inventory_source'] == self.body:
                    continue
                for corner in obj.bound_box:
                    pixel = world_to_camera_view(scene, camera, obj.matrix_world @ Vector(corner))
                    self.assertGreater(pixel.z, 0)
                    self.assertGreaterEqual(pixel.x, 0)
                    self.assertLessEqual(pixel.x, 1)
                    self.assertGreaterEqual(pixel.y, 0)
                    self.assertLessEqual(pixel.y, 1)

    def test_separate_production_scenes_do_not_share_render_settings(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        other = self.source.copy()
        other.arsenal_inventory.render_scene = None
        other.arsenal_inventory.upgrade_render_scene = None
        second = inventory.ensure_scene(bpy.context, other)
        self.assertNotEqual(second, scene)
        self.assertNotEqual(second.camera.data, scene.camera.data)
        self.assertNotEqual(second.world, scene.world)
        self.assertNotEqual(second.compositing_node_group, scene.compositing_node_group)
        self.assertEqual(second.arsenal_inventory.source_scene, other)

    def test_preview_plan_follows_preinstalled_magazine_and_image_pointers(self):
        with self.assertRaisesRegex(RuntimeError, 'Preinstalled'):
            inventory.image_target(self.source, 0, 'standalone')
        with self.assertRaisesRegex(RuntimeError, 'Select'):
            inventory.image_target(self.source, 4, 'inventory')
        target, prop = inventory.image_target(self.source, 1, 'standalone')
        self.assertEqual(target, self.source.arsenal_cfg.magazines[1])
        self.assertEqual(prop, 'standalone_image')
        image = bpy.data.images.new('Magazine Preview', width=8, height=8)
        target.standalone_image = image
        self.source.arsenal_cfg.magazines.move(1, 0)
        self.assertEqual(self.source.arsenal_cfg.magazines[0].standalone_image, image)

    def test_preinstalled_parts_are_visible_in_assembly_but_remain_separate_icon_layers(self):
        cfg = self.source.arsenal_cfg
        item = cfg.attachments.add()
        item.name, item.mesh_object, item.preinstalled = 'DefaultPart', self.silencer, True
        self.mount(item.socket)
        scene = inventory.ensure_scene(bpy.context, self.source)
        inventory.default_view(scene)
        visible = {obj.get('arsenal_inventory_source') for obj in scene.arsenal_inventory.geometry.objects
                   if not obj.hide_render}
        self.assertIn(self.silencer, visible)
        self.assertIn(self.full, visible)
        self.assertNotIn(self.extended, visible)
        info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'parts': [],
                'player_sid': 'GunTest_Player', 'magazines': weapon_cfg.collect_magazines(cfg, []),
                'attachments': [{'settings': item, 'name': item.name, 'sid': 'GunTest_AttachDefaultPart',
                                 'kind': item.kind, 'socket': item.socket, 'preinstalled': True}]}
        text = weapon_cfg.general_setup(info)
        self.assertEqual(text.count('bHiddenInInventory = false'), 1)
        self.assertEqual(text.count('bHiddenInInventory = true'), 1)

    def test_reference_magazine_weapon_layers_ignore_legacy_opt_in_and_keep_owner_item(self):
        cfg = self.source.arsenal_cfg
        magazine = cfg.magazines[0]
        magazine.use_existing, magazine.existing_sid = True, 'GunViper_MagDefault'
        magazine.weapon_image_layers = False
        target, prop = inventory.image_target(self.source, 0, 'inventory')
        self.assertEqual((target, prop), (magazine, 'inventory_image'))
        with self.assertRaisesRegex(RuntimeError, 'standalone'):
            inventory.image_target(self.source, 0, 'standalone')
        magazine.inventory_image = bpy.data.images.new('Referenced magazine layer', width=258, height=128, alpha=True)
        magazine.upgrade_image = bpy.data.images.new('Referenced magazine upgrade', width=1940, height=800, alpha=True)
        info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                'player_sid': 'GunTest_Player', 'parts': [], 'output_root': r'C:\unused',
                'magazines': weapon_cfg.collect_magazines(cfg, [])}
        with patch.object(export_unreal, 'write_texture') as write:
            entries = inventory.export_images(info)
        self.assertEqual(len(entries), 2)
        self.assertEqual((entries[0]['sid'], entries[0]['family']), ('GunViper_MagDefault', 'inventory'))
        self.assertEqual(write.call_count, 2)
        self.assertEqual(inventory.check_export_images(info), [])
        reference = weapon_cfg.image_reference(info, magazine, 'inventory', 'MagDefault')
        self.assertIn('WeaponSpecificIcon = ' + reference, weapon_cfg.general_setup(info))
        self.assertNotIn('SID = GunViper_MagDefault', weapon_cfg.attach_prototypes(info))

    def test_reference_magazine_requires_both_weapon_layers_before_export(self):
        cfg = self.source.arsenal_cfg
        magazine = cfg.magazines[1]
        magazine.use_existing, magazine.existing_sid = True, 'SharedMagazine30'
        info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test',
                'magazines': weapon_cfg.collect_magazines(cfg, [])}
        problems = inventory.check_export_images(info)
        self.assertTrue(any('MagExtended inventory' in message for message in problems))
        self.assertTrue(any('MagExtended upgrade' in message for message in problems))
        magazine.inventory_image = bpy.data.images.new('Mag layer', width=258, height=128, alpha=True)
        problems = inventory.check_export_images(info)
        self.assertFalse(any('MagExtended inventory' in message for message in problems))
        self.assertTrue(any('MagExtended upgrade' in message for message in problems))
        magazine.upgrade_image = bpy.data.images.new('Mag upgrade', width=1940, height=800, alpha=True)
        self.assertEqual(inventory.check_export_images(info), [])

    def test_idle_image_snapshot_is_used_even_when_legacy_setting_is_off(self):
        from stalker2_arsenal import export_animation
        scene = inventory.ensure_scene(bpy.context, self.source)
        bone = self.rig.pose.bones['jnt_magazine']
        bone.location.y = -5
        bone.keyframe_insert('location', frame=1)
        self.rig.animation_data.action.name = 'idle'
        self.source.arsenal_inventory.use_idle_pose = False
        bpy.context.view_layer.update()
        expected = self.full.matrix_world @ self.full.data.vertices[0].co + Vector((0, -5, 0))
        with patch.object(export_animation, 'find_export_rig', return_value=(self.rig, self.rig)):
            inventory.sync_geometry(bpy.context, self.source, objects=[self.body, self.full],
                                    joints={'Weapon': 'Weapon', 'jnt_magazine': 'jnt_magazine'})
        clone = next(obj for obj in scene.arsenal_inventory.geometry.objects
                     if obj.get('arsenal_inventory_source') == self.full)
        self.assertLess((clone.matrix_world @ clone.data.vertices[0].co - expected).length, 1e-5)
        self.assertEqual(self.source.frame_current, 37)

    def test_thumbnail_shows_current_pixels_at_large_preview_resolution(self):
        image = bpy.data.images.new('Edited preview', width=648, height=258, alpha=True)
        image.pixels[:] = [1, 0, 0, 1] * (648 * 258)
        image.pack()
        image.pixels[:] = [0, 1, 0, 0.5] * (648 * 258)
        expected = list(image.pixels[:4])
        before = set(bpy.data.images)
        inventory.update_thumbnail(image)
        preview = image.preview_ensure()
        self.assertGreaterEqual(preview.image_size[0], 512)
        self.assertAlmostEqual(preview.image_size[0] / preview.image_size[1], 648 / 258, delta=0.02)
        for actual, value in zip(preview.image_pixels_float[:4], expected):
            self.assertAlmostEqual(actual, value, delta=1 / 255)
        self.assertEqual(list(image.pixels[:4]), expected)
        self.assertEqual(tuple(image.size), (648, 258))
        self.assertEqual(set(bpy.data.images), before)

    def test_png_copies_use_each_full_resolution_target_without_changing_originals(self):
        cfg = self.source.arsenal_cfg
        attachment = cfg.attachments.add()
        attachment.name, attachment.kind = 'Custom', 'scope'
        cfg.upgrades.add().name = 'Custom Upgrade'
        cfg.allow_silencer = True
        cases = [
            ({'family': 'inventory'}, cfg, 'inventory_image', (648, 258)),
            ({'family': 'upgrade'}, cfg, 'upgrade_image', (1940, 800)),
            ({'family': 'standalone', 'magazine_index': 1}, cfg.magazines[1], 'standalone_image', (262, 128)),
            ({'family': 'inventory', 'attachment_index': 0}, cfg.attachments[0], 'inventory_image', (648, 258)),
            ({'family': 'upgrade', 'stock_attachment': 'silencer'}, cfg.stock_silencer_images,
             'upgrade_image', (1940, 800)),
            ({'family': 'upgrade', 'upgrade_index': 0}, cfg.upgrades[0], 'image', (120, 80)),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for index, (selection, target, prop, size) in enumerate(cases):
                with self.subTest(selection=selection):
                    image = bpy.data.images.new('Packed source', width=size[0], height=size[1], alpha=True)
                    image.pixels[:] = [1, 0, 0, 1] * (size[0] * size[1])
                    image.pack()
                    packed = bytes(image.packed_file.data)
                    image.pixels[:] = [0, 1, 0, 0.5] * (size[0] * size[1])
                    image.file_format = 'TARGA'
                    setattr(target, prop, image)
                    state = (image.filepath, image.source, image.file_format, image.is_dirty)
                    expected = list(image.pixels[:4])
                    path = os.path.join(folder, f'copy_{index}.png')
                    options = dict(family='inventory', magazine_index=-1, attachment_index=-1,
                                   stock_attachment='NONE', upgrade_index=-1, open_after_save=False)
                    options.update(selection)
                    self.assertEqual(bpy.ops.arsenal.inventory_image_save(
                        filepath=path[:-4] if index == 0 else path, **options), {'FINISHED'})
                    saved = bpy.data.images.load(path, check_existing=False)
                    self.assertEqual(tuple(saved.size), size)
                    self.assertEqual(saved.channels, 4)
                    self.assertEqual(Path(path).read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
                    for actual, value in zip(saved.pixels[:4], expected):
                        self.assertAlmostEqual(actual, value, delta=1 / 255)
                    self.assertEqual((image.filepath, image.source, image.file_format, image.is_dirty), state)
                    self.assertEqual(bytes(image.packed_file.data), packed)
                    self.assertEqual(list(image.pixels[:4]), expected)
                    self.assertEqual(getattr(target, prop), image)

    def test_png_copy_opens_only_the_saved_copy_and_reports_open_failure(self):
        cfg = self.source.arsenal_cfg
        cfg.inventory_image = bpy.data.images.new('External edit', width=8, height=4, alpha=True)
        preferences = bpy.context.preferences.filepaths
        previous = preferences.image_editor
        self.addCleanup(setattr, preferences, 'image_editor', previous)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'edit.png')
            for editor in ('', r'C:\ArsenalTestEditor.exe'):
                preferences.image_editor = editor
                with patch.object(bpy.ops, 'wm') as wm, patch.object(bpy.ops, 'image') as images:
                    default_open, external_open = wm.path_open, images.external_edit
                    default_open.return_value = external_open.return_value = {'FINISHED'}
                    self.assertEqual(bpy.ops.arsenal.inventory_image_save(
                        filepath=path, family='inventory', open_after_save=True), {'FINISHED'})
                (external_open if editor else default_open).assert_called_once_with(filepath=path)
                (default_open if editor else external_open).assert_not_called()
                self.assertTrue(os.path.isfile(path))
            with patch.object(bpy.ops, 'image') as images, patch.object(inventory, 'report') as report:
                images.external_edit.return_value = {'CANCELLED'}
                self.assertEqual(bpy.ops.arsenal.inventory_image_save(
                    filepath=path, family='inventory', open_after_save=True), {'CANCELLED'})
            self.assertTrue(os.path.isfile(path))
            self.assertIn('saved to', report.call_args.args[2])
            self.assertIn('opening it failed', report.call_args.args[2])

    def test_png_copy_rejects_missing_image_and_destination_and_restores_format_on_write_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(inventory, 'report') as report:
                self.assertEqual(bpy.ops.arsenal.inventory_image_save(
                    filepath=os.path.join(folder, 'missing.png'), family='inventory'), {'CANCELLED'})
                self.assertIn('Render or select', report.call_args.args[2])
                self.assertEqual(os.listdir(folder), [])
            image = bpy.data.images.new('Write failure', width=8, height=4, alpha=True)
            image.file_format = 'TARGA'
            self.source.arsenal_cfg.inventory_image = image
            blocked = os.path.join(folder, 'not_a_directory')
            Path(blocked).write_text('Not a directory')
            with patch.object(inventory, 'report') as report, patch.object(bpy.ops, 'wm') as wm:
                for path in ('', os.path.join(blocked, 'copy.png')):
                    self.assertEqual(bpy.ops.arsenal.inventory_image_save(
                        filepath=path, family='inventory', open_after_save=True), {'CANCELLED'})
                    self.assertEqual(image.file_format, 'TARGA')
                self.assertEqual(report.call_args.args[1], {'ERROR'})
                wm.path_open.assert_not_called()

    def test_preview_button_targets_the_displayed_image_and_refreshes_old_thumbnails(self):
        image = bpy.data.images.new('Old thumbnail', width=648, height=258, alpha=True)
        image.preview_ensure().image_size = (128, 51)

        class Layout:
            def __init__(self):
                self.buttons = []

            def row(self, **kwargs):
                return self

            def template_icon(self, **kwargs):
                pass

            def label(self, **kwargs):
                pass

            def operator(self, name, **kwargs):
                properties = SimpleNamespace()
                self.buttons.append((name, properties))
                return properties

        layout = Layout()
        area = next(area for area in bpy.context.screen.areas if area.type == 'PROPERTIES')
        region = next(region for region in area.regions if region.type == 'WINDOW')
        with bpy.context.temp_override(area=area, region=region), patch.object(
                inventory, 'update_thumbnail',
                side_effect=AttributeError('Writing to ID classes in this context is not allowed')) as refresh:
            inventory.draw_image_preview(layout, bpy.context, image, family='upgrade',
                                         magazine_index=1, attachment_index=2, stock_attachment='silencer',
                                         upgrade_index=3)
            refresh.assert_not_called()
        self.assertEqual(tuple(image.preview_ensure().image_size), (128, 51))
        self.assertTrue(bpy.app.timers.is_registered(inventory.refresh_thumbnails))
        bpy.app.timers.unregister(inventory.refresh_thumbnails)
        inventory.refresh_thumbnails()
        self.assertGreaterEqual(image.preview_ensure().image_size[0], 512)
        self.assertEqual(len(layout.buttons), 1)
        name, props = layout.buttons[0]
        self.assertEqual(name, 'arsenal.inventory_image_view')
        self.assertEqual((props.family, props.magazine_index, props.attachment_index,
                          props.stock_attachment, props.upgrade_index),
                         ('upgrade', 1, 2, 'silencer', 3))

    def test_image_cards_share_a_compact_row_and_keep_standalone_below(self):
        image = bpy.data.images.new('Compact card image', width=648, height=258, alpha=True)
        attachment = self.source.arsenal_cfg.attachments.add()
        attachment.use_existing = False
        attachment.technician_only = False
        for attachment_index, families in ((-1, ('inventory', 'upgrade')),
                                           (0, ('inventory', 'upgrade', 'standalone'))):
            with self.subTest(attachment_index=attachment_index):
                for family in families:
                    target, prop = inventory.image_target(self.source, -1, family, attachment_index)
                    setattr(target, prop, image)
                layout = Mock()
                with patch.object(inventory, 'draw_image_preview') as preview:
                    inventory.draw_images(layout, bpy.context, attachment_index=attachment_index)
                layout.row.assert_called_once_with()
                self.assertEqual(layout.row.return_value.box.call_count, 2)
                self.assertEqual(layout.box.call_count, int('standalone' in families))
                self.assertEqual([call.args[3] for call in preview.call_args_list], list(families))
                self.assertTrue(all(call.args[2] == image for call in preview.call_args_list))

    def test_deferred_thumbnail_refresh_coalesces_requests_and_handles_renamed_or_removed_images(self):
        image = bpy.data.images.new('Pending preview', width=648, height=258, alpha=True)
        removed = bpy.data.images.new('Removed preview', width=648, height=258, alpha=True)
        with patch.object(bpy.app.timers, 'register', wraps=bpy.app.timers.register) as register:
            inventory.request_thumbnail_refresh(image)
            inventory.request_thumbnail_refresh(image)
            inventory.request_thumbnail_refresh(removed)
        register.assert_called_once()
        image.name = 'Renamed before refresh'
        bpy.data.images.remove(removed)
        bpy.app.timers.unregister(inventory.refresh_thumbnails)
        inventory.refresh_thumbnails()
        self.assertGreaterEqual(image.preview_ensure().image_size[0], 512)
        self.assertEqual(inventory._thumbnail_images, set())

    def test_cancelling_thumbnail_refresh_clears_the_timer_and_pending_images(self):
        image = bpy.data.images.new('Pending preview', width=648, height=258, alpha=True)
        inventory.request_thumbnail_refresh(image)
        inventory.cancel_thumbnail_refresh()
        self.assertFalse(bpy.app.timers.is_registered(inventory.refresh_thumbnails))
        self.assertEqual(inventory._thumbnail_images, set())

    def preview_window_context(self):
        area = SimpleNamespace(type='VIEW_3D')
        original = SimpleNamespace(screen=SimpleNamespace(areas=[area]))
        preview_area = SimpleNamespace(
            type='VIEW_3D', spaces=SimpleNamespace(active=SimpleNamespace(show_region_header=False)),
            regions=[SimpleNamespace(type='WINDOW')])
        preview = SimpleNamespace(screen=SimpleNamespace(areas=[preview_area]))
        context = SimpleNamespace(
            scene=self.source, area=area, window=original,
            window_manager=SimpleNamespace(windows=[original]),
            temp_override=Mock(return_value=nullcontext()))
        return context, preview

    def test_open_preview_uses_full_packed_image_without_changing_original_editor(self):
        image = bpy.data.images.new('Packed preview', width=648, height=258, alpha=True)
        image.pixels[:] = [0, 1, 0, 0.5] * (648 * 258)
        image.pack()
        self.source.arsenal_cfg.inventory_image = image
        packed = bytes(image.packed_file.data)
        properties = SimpleNamespace(family='inventory', magazine_index=-1, attachment_index=-1,
                                     stock_attachment='NONE', upgrade_index=-1)
        context, preview = self.preview_window_context()

        def duplicate(*_args):
            context.window_manager.windows.append(preview)
            return {'FINISHED'}

        with patch.object(bpy.ops, 'screen') as screen, patch.object(bpy.ops, 'image') as images:
            screen.area_dupli.side_effect = duplicate
            images.view_all.return_value = {'FINISHED'}
            self.assertEqual(inventory.ARSENAL_OT_InventoryImageView.execute(properties, context), {'FINISHED'})
            screen.area_dupli.assert_called_once_with('INVOKE_DEFAULT')
            images.view_all.assert_called_once_with(fit_view=True)
        area = preview.screen.areas[0]
        space = area.spaces.active
        self.assertEqual(area.type, 'IMAGE_EDITOR')
        self.assertEqual(space.image, image)
        self.assertEqual(space.ui_mode, 'VIEW')
        self.assertTrue(space.use_image_pin)
        self.assertEqual(space.display_channels, 'COLOR_ALPHA')
        self.assertTrue(space.show_region_header)
        self.assertFalse(space.show_region_ui)
        self.assertFalse(space.show_region_toolbar)
        context.temp_override.assert_called_once_with(window=preview, area=area, region=area.regions[0])
        self.assertEqual(context.area.type, 'VIEW_3D')
        self.assertEqual(self.source.arsenal_cfg.inventory_image, image)
        self.assertEqual(tuple(image.size), (648, 258))
        self.assertEqual(bytes(image.packed_file.data), packed)

    def test_native_image_editor_can_fit_a_packed_rgba_image(self):
        image = bpy.data.images.new('Native editor preview', width=648, height=258, alpha=True)
        image.pixels[:] = [0.2, 0.5, 0.8, 0.5] * (648 * 258)
        image.pack()
        self.assertIsNotNone(image.packed_file)
        area = next(area for area in bpy.context.screen.areas if area.type == 'PROPERTIES')
        previous = area.type
        try:
            area.type = 'IMAGE_EDITOR'
            space = area.spaces.active
            space.ui_mode = 'VIEW'
            space.image = image
            space.use_image_pin = True
            space.display_channels = 'COLOR_ALPHA'
            space.show_region_header = True
            space.show_region_ui = False
            space.show_region_toolbar = False
            region = next(region for region in area.regions if region.type == 'WINDOW')
            with bpy.context.temp_override(area=area, region=region):
                self.assertEqual(bpy.ops.image.view_all(fit_view=True), {'FINISHED'})
            self.assertEqual(space.image, image)
            self.assertEqual(space.display_channels, 'COLOR_ALPHA')
            self.assertEqual(tuple(image.size), (648, 258))
        finally:
            area.type = previous

    def test_open_preview_validates_selection_and_window_creation(self):
        properties = SimpleNamespace(family='inventory', magazine_index=-1, attachment_index=-1,
                                     stock_attachment='NONE', upgrade_index=-1)
        context, _preview = self.preview_window_context()
        with patch.object(bpy.ops, 'screen') as screen, patch.object(inventory, 'report') as report:
            self.assertEqual(inventory.ARSENAL_OT_InventoryImageView.execute(properties, context), {'CANCELLED'})
            self.assertIn('Render or select', report.call_args.args[2])
            screen.area_dupli.assert_not_called()
            self.source.arsenal_cfg.inventory_image = bpy.data.images.new('Preview', width=8, height=4)
            screen.area_dupli.return_value = {'CANCELLED'}
            self.assertEqual(inventory.ARSENAL_OT_InventoryImageView.execute(properties, context), {'CANCELLED'})
            self.assertIn('could not open', report.call_args.args[2])
            screen.area_dupli.return_value = {'FINISHED'}
            self.assertEqual(inventory.ARSENAL_OT_InventoryImageView.execute(properties, context), {'CANCELLED'})
            self.assertIn('unique preview window', report.call_args.args[2])

    def test_open_preview_uses_upgrade_illustration_and_reports_fit_failure(self):
        self.source.arsenal_cfg.inventory_image = bpy.data.images.new('Other image', width=648, height=258)
        upgrade = self.source.arsenal_cfg.upgrades.add()
        upgrade.image = bpy.data.images.new('Module illustration', width=120, height=80, alpha=True)
        properties = SimpleNamespace(family='upgrade', magazine_index=-1, attachment_index=-1,
                                     stock_attachment='NONE', upgrade_index=0)
        context, preview = self.preview_window_context()

        def duplicate(*_args):
            context.window_manager.windows.append(preview)
            return {'FINISHED'}

        with patch.object(bpy.ops, 'screen') as screen, patch.object(bpy.ops, 'image') as images, \
                patch.object(inventory, 'report') as report:
            screen.area_dupli.side_effect = duplicate
            images.view_all.return_value = {'CANCELLED'}
            self.assertEqual(inventory.ARSENAL_OT_InventoryImageView.execute(properties, context), {'CANCELLED'})
            self.assertIn('Press Home', report.call_args.args[2])
        self.assertEqual(preview.screen.areas[0].spaces.active.image, upgrade.image)

    def test_withdrawn_texture_wrappers_are_cleaned_without_removing_images_or_user_textures(self):
        image = bpy.data.images.new('Original packed image', width=8, height=4, alpha=True)
        image.pixels[:] = [0.2, 0.5, 0.8, 0.5] * (8 * 4)
        image.pack()
        self.assertIsNotNone(image.packed_file)
        self.source.arsenal_cfg.inventory_image = image
        wrappers = []
        for owned, adopted in ((True, False), (True, True), (False, False)):
            texture = bpy.data.textures.new('Preview wrapper', type='IMAGE')
            texture.image = image
            texture['arsenal_inventory_preview'] = owned
            texture.use_fake_user = adopted
            wrappers.append(texture.name)
        inventory.cancel_thumbnail_refresh()
        self.assertNotIn(wrappers[0], bpy.data.textures)
        self.assertIn(wrappers[1], bpy.data.textures)
        self.assertIn(wrappers[2], bpy.data.textures)
        self.assertEqual(self.source.arsenal_cfg.inventory_image, image)
        self.assertIsNotNone(image.packed_file)

    def test_file_selected_images_resize_pack_and_export_every_inventory_slot(self):
        cfg = self.source.arsenal_cfg
        attachment = cfg.attachments.add()
        attachment.name = 'Quiet'
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'user_icon.jpg')
            original = bpy.data.images.new('Original user image', width=12, height=8, alpha=False)
            original.pixels[:] = [0.8, 0.2, 0.1, 1] * (12 * 8)
            original.file_format = 'JPEG'
            original.save(filepath=path)
            before = Path(path).read_bytes()
            for magazine, custom, families in (
                    (-1, -1, ('inventory', 'upgrade')), (1, -1, ('inventory', 'upgrade', 'standalone')),
                    (-1, 0, ('inventory', 'upgrade', 'standalone'))):
                for family in families:
                    self.assertEqual(bpy.ops.arsenal.inventory_image_file(
                        filepath=path, family=family, magazine_index=magazine, attachment_index=custom,
                        upgrade_index=-1), {'FINISHED'})
                    target, prop = inventory.image_target(self.source, magazine, family, custom)
                    image = getattr(target, prop)
                    self.assertEqual(tuple(image.size), inventory.canvas_size(cfg, family, target))
                    self.assertEqual(image.channels, 4)
                    self.assertIsNotNone(image.packed_file)
                    self.assertGreater(image.preview_ensure().image_size[0], 0)
                    self.assertGreater(max(list(image.pixels)[3::4]), 0.9)
            self.assertEqual(Path(path).read_bytes(), before)
            self.assertEqual(tuple(original.size), (12, 8))
            self.assertIsNone(self.source.arsenal_inventory.render_scene)
            info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod', 'output_root': folder,
                    'magazines': [{'settings': cfg.magazines[1], 'name': 'Extended', 'preinstalled': False}],
                    'attachments': [{'settings': attachment, 'name': 'Quiet', 'sid': 'GunTest_AttachQuiet'}]}
            self.assertEqual(len(inventory.export_images(info)), 8)
            first = cfg.inventory_image
            self.assertEqual(bpy.ops.arsenal.inventory_image_file(
                filepath=path, family='inventory', magazine_index=-1, attachment_index=-1,
                upgrade_index=-1), {'FINISHED'})
            self.assertNotIn(first, bpy.data.images.values())

    def test_rifle_render_and_export_use_native_canvas_not_pistol_size(self):
        cfg = self.source.arsenal_cfg
        cfg.setup_template = 'TemplateM16'
        cfg.inventory_image = bpy.data.images.new('Obsolete rifle image', width=258, height=128, alpha=True)
        with tempfile.TemporaryDirectory() as folder:
            info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                    'output_root': folder, 'magazines': [], 'attachments': []}
            with self.assertRaisesRegex(RuntimeError, r'expected \(648, 258\)'):
                inventory.export_images(info)
            scene = inventory.ensure_scene(bpy.context, self.source)
            camera = scene.arsenal_inventory.inventory_camera
            before = camera.matrix_world.copy()
            image = inventory.render_preview(bpy.context, self.source, 'inventory')
            self.assertEqual(tuple(image.size), (648, 258))
            self.assertEqual(camera.matrix_world, before)
            entries = inventory.export_images(info)
            self.assertEqual(len(entries), 1)
            exported = bpy.data.images.load(os.path.join(folder, entries[0]['file']))
            self.assertEqual(tuple(exported.size), (648, 258))
            selected = bpy.ops.arsenal.inventory_image_file(
                filepath=os.path.join(folder, entries[0]['file']), family='inventory',
                magazine_index=-1, attachment_index=-1, upgrade_index=-1)
            self.assertEqual(selected, {'FINISHED'})
            self.assertEqual(tuple(cfg.inventory_image.size), (648, 258))

    def test_canvas_sizes_follow_weapon_templates_and_attachment_grids(self):
        cfg = self.source.arsenal_cfg
        for template, expected in (('TemplateSMG', (648, 258)), ('TemplateObrez', (648, 258)),
                                   ('TemplateSVU', (908, 258)), ('TemplateGauss', (908, 258)),
                                   ('TemplatePistol', (258, 128)), ('TemplatePKP', (778, 258))):
            cfg.setup_template = template
            self.assertEqual(inventory.canvas_size(cfg, 'inventory'), expected, template)
        item = cfg.attachments.add()
        for kind, template, expected in (('silencer', '', (262, 128)), ('scope', 'EN_GoloScope_1', (128, 128)),
                                         ('scope', 'EN_X8Scope_1', (388, 128)),
                                         ('scope', 'ModOnlyScope', (128, 128))):
            item.kind, item.template_sid = kind, template
            self.assertEqual(inventory.canvas_size(cfg, 'standalone', item), expected, template)
        self.assertEqual(inventory.canvas_size(cfg, 'standalone', cfg.magazines[1]), (128, 128))

    def test_template_guides_back_standard_and_upgrade_cameras_only(self):
        cfg = self.source.arsenal_cfg
        cfg.setup_template = 'TemplateM16'
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory

        def guides(camera):
            return [background.image.get(inventory.TEMPLATE_MARKER) if background.image else None
                    for background in camera.data.background_images]

        self.assertEqual(guides(state.inventory_camera), ['rifle_inventory.png'])
        self.assertEqual(guides(state.upgrade_camera), ['rifle_upgrade.png'])
        self.assertFalse(state.standalone_camera.data.background_images)
        guide = state.inventory_camera.data.background_images[0]
        self.assertEqual((guide.alpha, guide.display_depth, guide.frame_method), (0.5, 'BACK', 'FIT'))
        self.assertTrue(state.inventory_camera.data.show_background_images)
        self.assertEqual(tuple(guide.image.size), inventory.canvas_size(cfg, 'inventory'))
        self.assertIsNotNone(guide.image.packed_file)
        rifle = guide.image.name
        inventory.ensure_scene(bpy.context, self.source)
        self.assertEqual(guides(state.inventory_camera), ['rifle_inventory.png'])
        cfg.setup_template = 'TemplateSVD'
        inventory.ensure_scene(bpy.context, self.source)
        self.assertEqual(guides(state.inventory_camera), ['sniper_inventory.png'])
        self.assertNotIn(rifle, bpy.data.images)
        custom = bpy.data.images.new('My own guide', width=4, height=4)
        state.upgrade_camera.data.background_images.clear()
        state.upgrade_camera.data.background_images.new().image = custom
        cfg.setup_template = 'TemplatePKP'
        inventory.ensure_scene(bpy.context, self.source)
        self.assertEqual(guides(state.inventory_camera), [])
        self.assertEqual([bg.image for bg in state.upgrade_camera.data.background_images], [custom])

    def test_standalone_render_frames_item_in_the_centre_of_its_grid_canvas(self):
        item = self.source.arsenal_cfg.attachments.add()
        item.name, item.kind, item.mesh_object = 'Quiet', 'silencer', self.silencer
        marker = bpy.data.objects.new('Standalone socket', None)
        self.source.collection.objects.link(marker)
        marker.parent, marker.parent_type, marker.parent_bone = self.rig, 'BONE', 'Weapon'
        entry = self.source.arsenal_sockets.entries.add()
        entry.socket_name, entry.marker = item.socket, marker
        scene = inventory.ensure_scene(bpy.context, self.source)
        camera = scene.arsenal_inventory.standalone_camera
        camera.location += Vector((40, 25, -15))
        image = inventory.render_preview(bpy.context, self.source, 'standalone', attachment_index=0)
        width, height = image.size
        self.assertEqual((width, height), (262, 128))
        alpha = list(image.pixels)[3::4]
        columns = [i % width for i, value in enumerate(alpha) if value > 0.5]
        rows = [i // width for i, value in enumerate(alpha) if value > 0.5]
        self.assertTrue(columns)
        self.assertAlmostEqual((min(columns) + max(columns) + 1) / 2, width / 2, delta=2)
        self.assertAlmostEqual((min(rows) + max(rows) + 1) / 2, height / 2, delta=2)
        fill = max((max(columns) - min(columns) + 1) / width, (max(rows) - min(rows) + 1) / height)
        self.assertGreater(fill, 0.8)
        self.assertLess(fill, 0.92)
        placed = camera.matrix_world.copy()
        inventory.render_preview(bpy.context, self.source, 'standalone', attachment_index=0)
        for a, b in zip(placed, camera.matrix_world):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=3)

    def test_render_all_attachment_images_renders_both_layers_and_skips_meshless_items(self):
        cfg = self.source.arsenal_cfg
        referenced, missing = cfg.attachments.add(), cfg.attachments.add()
        referenced.name, referenced.mesh_object = 'Scope', self.laser
        missing.name = 'NoMesh'
        calls = []

        def fake(context, source, family, attachment_index=-1):
            calls.append((attachment_index, family))
            if family == 'upgrade':
                raise RuntimeError('No geometry is available for this preview.')

        with patch.object(inventory, 'render_preview', fake):
            rendered, skipped = inventory.render_attachment_images(bpy.context, self.source)
        self.assertEqual(calls, [(0, 'inventory'), (0, 'upgrade')])
        self.assertEqual(rendered, ['Scope inventory'])
        self.assertEqual(len(skipped), 2)
        self.assertIn('NoMesh: no mesh', skipped[1])

        def cancel(*args, **kwargs):
            raise RuntimeError('Inventory render was cancelled.')

        with patch.object(inventory, 'render_preview', cancel), self.assertRaisesRegex(RuntimeError, 'cancelled'):
            inventory.render_attachment_images(bpy.context, self.source)

    def test_referenced_attachment_has_weapon_layers_but_no_standalone_image(self):
        cfg = self.source.arsenal_cfg
        item = cfg.attachments.add()
        item.name, item.kind = 'Scope', 'scope'
        item.use_existing, item.existing_sid, item.mesh_object = True, 'EN_X4Scope_1', self.laser
        item.socket = 'ScopeSocket'
        for family in ('inventory', 'upgrade'):
            self.assertEqual(inventory.image_target(self.source, -1, family, 0), (item, f'{family}_image'))
        with self.assertRaisesRegex(RuntimeError, 'owning item'):
            inventory.image_target(self.source, -1, 'standalone', 0)

        class Layout:
            families = []

            def row(self, **kwargs):
                return self

            box = column = row

            def label(self, **kwargs):
                pass



            def template_icon(self, **kwargs):
                pass

            def operator(self, name, **kwargs):
                properties = SimpleNamespace()
                if kwargs.get('text') == 'Render':
                    self.families.append(properties)
                return properties

        layout = Layout()
        inventory.draw_images(layout, bpy.context, attachment_index=0)
        self.assertEqual([props.family for props in layout.families], ['inventory', 'upgrade'])
        item.inventory_image = bpy.data.images.new('Scope layer', width=258, height=128, alpha=True)
        item.upgrade_image = bpy.data.images.new('Scope upgrade', width=1940, height=800, alpha=True)
        item.standalone_image = bpy.data.images.new('Ignored standalone', width=262, height=128, alpha=True)
        with tempfile.TemporaryDirectory() as folder:
            info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                    'output_root': folder, 'magazines': [],
                    'attachments': weapon_cfg.collect_attachments(cfg, [])}
            info['attachments'][0]['sid'] = 'EN_X4Scope_1'
            entries = inventory.export_images(info)
        self.assertEqual([(entry['family'], entry['sid']) for entry in entries],
                         [('inventory', 'EN_X4Scope_1'), ('upgrade', 'EN_X4Scope_1')])
        self.assertTrue(entries[0]['asset'].endswith('/T_inv_w_Test_AttachScope'))

    def test_technician_only_parts_ignore_saved_standalone_images_but_keep_weapon_layers(self):
        cfg = self.source.arsenal_cfg
        item = cfg.attachments.add()
        item.name, item.kind, item.mesh_object = 'BuiltInLaser', 'laser', self.laser
        item.technician_only = True
        item.inventory_image = bpy.data.images.new('Laser layer', width=258, height=128, alpha=True)
        item.standalone_image = bpy.data.images.new('Obsolete standalone', width=3, height=5, alpha=True)
        with self.assertRaisesRegex(RuntimeError, 'Technician-only'):
            inventory.image_target(self.source, -1, 'standalone', 0)
        self.assertEqual(inventory.image_target(self.source, -1, 'inventory', 0), (item, 'inventory_image'))
        with tempfile.TemporaryDirectory() as folder:
            info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                    'output_root': folder, 'magazines': [],
                    'attachments': weapon_cfg.collect_attachments(cfg, [(self.laser, ())])}
            info['attachments'][0]['sid'] = 'GunTest_AttachBuiltInLaser'
            inventory.check_export_images(info)
            entries = inventory.export_images(info)
        self.assertEqual([entry['family'] for entry in entries], ['inventory'])

    def test_both_iron_sight_meshes_render_in_one_attachment_layer(self):
        item = self.source.arsenal_cfg.attachments.add()
        item.kind = 'iron_sight'
        item.mesh_object, item.front_object = self.silencer, self.laser
        item.socket = item.front_socket = 'Test sight socket'
        marker = bpy.data.objects.new('Sight socket', None)
        self.source.collection.objects.link(marker)
        marker.parent, marker.parent_type, marker.parent_bone = self.rig, 'BONE', 'Weapon'
        entry = self.source.arsenal_sockets.entries.add()
        entry.socket_name, entry.marker = item.socket, marker
        scene = inventory.ensure_scene(bpy.context, self.source)

        def cancelled(**kwargs):
            shown = {obj['arsenal_inventory_source'] for obj in scene.arsenal_inventory.geometry.objects
                     if not obj.hide_render}
            self.assertEqual(shown, {self.body, self.full, self.silencer, self.laser})
            return {'CANCELLED'}

        stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(render=cancelled)))
        with patch.object(inventory, 'bpy', stub):
            with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                inventory.render_preview(bpy.context, self.source, 'inventory', attachment_index=0)

    def test_socket_previews_stay_in_rest_pose_for_inventory_without_resetting_animation(self):
        from stalker2_arsenal import weapon_sockets
        marker = bpy.data.objects.new('Test socket marker', None)
        self.source.collection.objects.link(marker)
        marker.arsenal_socket_id = 'inventory-socket'
        marker.parent, marker.parent_type, marker.parent_bone = self.rig, 'BONE', 'Weapon'
        marker.location = (1, 2, 3)
        item = self.source.arsenal_cfg.attachments.add()
        item.mesh_object = self.silencer
        entry = self.source.arsenal_sockets.entries.add()
        entry.socket_name, entry.marker = item.socket, marker
        bpy.context.view_layer.update()
        weapon_sockets.parent_preview(self.silencer, marker, self.rig)
        bpy.context.view_layer.update()
        rest = self.silencer.matrix_world.copy()
        scene = inventory.ensure_scene(bpy.context, self.source)
        self.rig.pose.bones['Weapon'].location = (3, 5, 7)
        self.rig.pose.bones['Weapon'].rotation_mode = 'XYZ'
        self.rig.pose.bones['Weapon'].rotation_euler.z = 0.4
        bpy.context.view_layer.update()
        posed = self.silencer.matrix_world.copy()
        self.assertGreater((posed.translation - rest.translation).length, 1)
        inventory.sync_geometry(bpy.context, self.source)
        clone = next(obj for obj in scene.arsenal_inventory.geometry.objects
                     if obj.get('arsenal_inventory_source') == self.silencer)
        self.assertLess((clone.matrix_world.translation - rest.translation).length, 0.00001)
        self.assertEqual(self.rig.pose.bones['Weapon'].location, Vector((3, 5, 7)))
        # Original-object matrices cache the last evaluated scene; inspect the source depsgraph.
        self.source.view_layers[0].update()
        self.assertEqual(self.silencer.matrix_world, posed)
        marker.location.x += 2
        bpy.context.view_layer.update()
        inventory.sync_geometry(bpy.context, self.source)
        clone = next(obj for obj in scene.arsenal_inventory.geometry.objects
                     if obj.get('arsenal_inventory_source') == self.silencer)
        self.assertLess((clone.matrix_world.translation - rest.translation - Vector((2, 0, 0))).length, 0.00001)

    def test_invalid_file_selection_preserves_previous_image_and_reports_error(self):
        original = bpy.data.images.new('Keep this preview', width=258, height=128, alpha=True)
        self.source.arsenal_cfg.inventory_image = original
        with self.assertRaisesRegex(RuntimeError, 'Cannot read|could not|Unable|Error'):
            bpy.ops.arsenal.inventory_image_file(
                filepath=r'Z:\ArsenalMissingImage.png', family='inventory',
                magazine_index=-1, attachment_index=-1, upgrade_index=-1)
        self.assertEqual(self.source.arsenal_cfg.inventory_image, original)

    def test_every_preview_button_resets_last_used_image_action_and_target(self):
        class Layout:
            def __init__(self):
                self.buttons = []

            def row(self, **kwargs):
                return self

            box = column = row

            def label(self, **kwargs):
                pass

            def prop(self, *args, **kwargs):
                pass

            def operator(self, name, **kwargs):
                properties = SimpleNamespace(clear=True, upgrade_index=9, magazine_index=9, attachment_index=9)
                self.buttons.append((name, kwargs, properties))
                return properties

        for magazine in (-1, 0, 1):
            layout = Layout()
            inventory.draw_images(layout, bpy.context, magazine_index=magazine)
            selections = [p for name, _kw, p in layout.buttons if name == 'arsenal.inventory_image_file']
            self.assertEqual(len(selections), 3 if magazine == 1 else 2)
            for selection in selections:
                self.assertEqual((selection.upgrade_index, selection.magazine_index, selection.attachment_index),
                                 (-1, magazine, -1))
            for name, kwargs, props in layout.buttons:
                if name == 'arsenal.inventory_image' and kwargs['text'] == 'Render':
                    self.assertFalse(props.clear)

    def test_attachment_add_button_overrides_last_used_remove_action(self):
        self.source.arsenal_cfg.advanced_editing = True
        class Layout:
            def __init__(self):
                self.operators = []

            def row(self, **kwargs):
                return self

            column = box = row

            def label(self, **kwargs):
                pass

            def prop(self, *args, **kwargs):
                pass

            def template_list(self, *args, **kwargs):
                pass

            def operator(self, name, **kwargs):
                props = SimpleNamespace(remove=True)
                self.operators.append((name, kwargs, props))
                return props

        for icon, count in (('ADD', 1), ('ADD', 2), ('REMOVE', 1), ('ADD', 2),
                            ('REMOVE', 1), ('REMOVE', 0), ('ADD', 1)):
            layout = Layout()
            panel = SimpleNamespace(layout=layout, props=lambda *args: None)
            with patch.object(inventory, 'draw_images'):
                weapon_cfg.ARSENAL_PT_CfgAttachments.draw(panel, bpy.context)
            button = next(props for name, kwargs, props in layout.operators
                          if name == 'object.arsenal_cfg_attachment_edit' and kwargs['icon'] == icon)
            self.assertEqual(button.remove, icon == 'REMOVE')
            self.assertEqual(bpy.ops.object.arsenal_cfg_attachment_edit(remove=button.remove), {'FINISHED'})
            self.assertEqual(len(self.source.arsenal_cfg.attachments), count)

    def test_render_failure_restores_render_settings_and_geometry_visibility(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        hidden = {obj: obj.hide_render for obj in scene.arsenal_inventory.geometry.objects}
        camera = scene.camera
        resolution = (scene.render.resolution_x, scene.render.resolution_y)
        path = scene.render.filepath
        stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(
            render=lambda **kwargs: {'CANCELLED'})))
        with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
            with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                inventory.render_preview(bpy.context, self.source, 'upgrade', 1)
        self.assertEqual(scene.camera, camera)
        self.assertEqual((scene.render.resolution_x, scene.render.resolution_y), resolution)
        self.assertEqual(scene.render.filepath, path)
        self.assertEqual({obj: obj.hide_render for obj in hidden}, hidden)
        self.assertIsNone(self.source.arsenal_cfg.magazines[1].upgrade_image)

    def test_render_visibility_is_body_or_single_selected_full_magazine(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        for family, index, expected in (
                ('inventory', -1, {self.body}), ('inventory', 0, {self.body, self.full}),
                ('upgrade', 1, {self.body, self.extended}), ('standalone', 1, {self.extended})):
            with self.subTest(family=family, magazine=index):
                scene = inventory.ensure_scene(bpy.context, self.source, family)
                def cancelled(**kwargs):
                    shown = {obj['arsenal_inventory_source']
                             for obj in scene.arsenal_inventory.geometry.objects if not obj.hide_render}
                    self.assertEqual(shown, expected)
                    expected_camera = getattr(scene.arsenal_inventory, f'{family}_camera')
                    self.assertEqual(scene.camera, expected_camera)
                    if family != 'standalone' and index >= 0:
                        body = next(obj for obj in scene.arsenal_inventory.geometry.objects
                                    if obj['arsenal_inventory_source'] == self.body)
                        self.assertIn('ShaderNodeHoldout', {
                            node.bl_idname for node in body.data.materials[0].node_tree.nodes})
                    return {'CANCELLED'}

                stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(
                    render=SimpleNamespace(render=cancelled)))
                with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
                    with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                        inventory.render_preview(bpy.context, self.source, family, index)
        camera = scene.arsenal_inventory.inventory_camera
        camera.location.x += 3
        location = camera.location.copy()
        with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
            with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                inventory.render_preview(bpy.context, self.source, 'standalone', 1)
        self.assertEqual(camera.location, location)

    def test_weapon_render_creates_default_layers_without_baking_parts_into_the_body(self):
        cfg = self.source.arsenal_cfg
        for mesh, installed in ((self.silencer, True), (self.laser, False)):
            item = cfg.attachments.add()
            item.name = mesh.name
            item.mesh_object, item.preinstalled = mesh, installed
        self.mount(item.socket)
        scene = inventory.ensure_scene(bpy.context, self.source)
        for family, attachment, expected in (
                ('inventory', -1, {self.body}),
                ('upgrade', -1, {self.body}),
                ('upgrade', 1, {self.body, self.full, self.laser}),
                ('standalone', 1, {self.laser})):
            with self.subTest(family=family, attachment=attachment):
                scene = inventory.ensure_scene(bpy.context, self.source, family)
                def cancelled(**kwargs):
                    shown = {obj['arsenal_inventory_source'] for obj in scene.arsenal_inventory.geometry.objects
                             if not obj.hide_render}
                    self.assertEqual(shown, expected)
                    return {'CANCELLED'}

                stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(
                    render=SimpleNamespace(render=cancelled)))
                with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
                    with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                        inventory.render_preview(bpy.context, self.source, family, attachment_index=attachment)
        default = cfg.magazines[0]
        default.use_existing = True
        default.weapon_image_layers = False
        for family in ('inventory', 'upgrade'):
            with self.subTest(family=family), patch.object(inventory, 'render_preview') as render:
                self.assertEqual(bpy.ops.arsenal.inventory_image(family=family), {'FINISHED'})
                self.assertEqual(render.call_count, 3)
                self.assertEqual(render.call_args_list[1].kwargs, {'magazine_index': 0})
                self.assertEqual(render.call_args_list[2].kwargs, {'attachment_index': 0})
        saved = bpy.data.images.new('Authored default layer', width=258, height=128, alpha=True)
        default.inventory_image = cfg.attachments[0].inventory_image = saved
        default.weapon_image_layers = False
        with patch.object(inventory, 'render_preview') as render:
            self.assertEqual(bpy.ops.arsenal.inventory_image(family='inventory'), {'FINISHED'})
            render.assert_called_once()
        self.assertEqual(default.inventory_image, saved)
        self.assertEqual(cfg.attachments[0].inventory_image, saved)

    def test_existing_named_cameras_are_preserved_during_migration(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory
        camera_b, camera_a = state.inventory_camera, state.upgrade_camera
        state.inventory_camera = camera_a
        state.camera_layout = 0
        before = camera_a.matrix_world.copy()
        inventory.ensure_scene(bpy.context, self.source)
        self.assertEqual(state.inventory_camera, camera_b)
        self.assertEqual(state.upgrade_camera, camera_a)
        self.assertEqual(camera_a.matrix_world, before)
        self.assertEqual(state.camera_layout, inventory.CAMERA_LAYOUT)

    def test_legacy_ab_scene_loads_three_authored_cameras_without_moving_old_ones(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory
        camera_b, camera_a = state.inventory_camera, state.upgrade_camera
        state.inventory_camera = camera_a
        camera_b.name = 'Camera_ArsenalInventoryB'
        camera_a.name = 'Camera_ArsenalInventoryA'
        old = {camera: camera.matrix_world.copy() for camera in (camera_a, camera_b)}
        world, compositor = scene.world, scene.compositing_node_group
        bpy.data.objects.remove(state.standalone_camera, do_unlink=True)
        state.camera_layout = 1
        inventory.ensure_scene(bpy.context, self.source)
        self.assertIsNotNone(state.inventory_camera)
        self.assertNotEqual(state.inventory_camera, state.upgrade_camera)
        self.assertNotEqual(state.upgrade_camera, camera_a)
        self.assertEqual(scene.camera, state.inventory_camera)
        for camera, matrix in old.items():
            self.assertEqual(camera.matrix_world, matrix)
        self.assertEqual(scene.world, world)
        self.assertEqual(scene.compositing_node_group, compositor)
        for family, role in inventory.CAMERAS.items():
            camera = getattr(state, f'{family}_camera')
            self.assertEqual(camera, inventory.template_camera(scene, role))
            self.assertEqual(camera.data.clip_start, 1.0)

    def test_custom_attachment_layers_use_weapon_holdout_but_standalone_does_not(self):
        attachment = self.source.arsenal_cfg.attachments.add()
        attachment.name, attachment.mesh_object, attachment.kind = 'Silencer', self.silencer, 'silencer'
        self.mount(attachment.socket)
        scene = inventory.ensure_scene(bpy.context, self.source)
        original_material = bpy.data.materials.new('Body Material')
        body = next(obj for obj in scene.arsenal_inventory.geometry.objects
                    if obj['arsenal_inventory_source'] == self.body)
        body.data.materials.append(original_material)
        for family in ('inventory', 'upgrade', 'standalone'):
            scene = inventory.ensure_scene(bpy.context, self.source, family)
            def cancelled(**kwargs):
                visible = {obj['arsenal_inventory_source'] for obj in scene.arsenal_inventory.geometry.objects
                           if not obj.hide_render}
                self.assertEqual(visible, {self.silencer} if family == 'standalone'
                                 else {self.body, self.full, self.silencer})
                self.assertEqual(scene.camera, {'upgrade': state.upgrade_camera,
                                                'standalone': state.standalone_camera}.get(
                    family, state.inventory_camera))
                return {'CANCELLED'}
            state = scene.arsenal_inventory
            stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(render=cancelled)))
            with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
                with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                    inventory.render_preview(bpy.context, self.source, family, attachment_index=0)
            self.assertEqual(list(body.data.materials), [original_material])
        self.assertNotIn('Arsenal Render Holdout', bpy.data.materials)

    def test_default_part_layers_occlude_each_other_but_not_their_replacements(self):
        from stalker2_arsenal import weapon_references as refs
        cfg = self.source.arsenal_cfg
        for name, kind, mesh in (('StandardHandguard', 'handguard', self.silencer),
                                 ('StandardBarrel', 'barrel', self.laser)):
            item = cfg.attachments.add()
            item.name, item.kind, item.mesh_object, item.preinstalled = name, kind, mesh, True
            item.socket = 'SilencerMuzzleSocket'
        replacement = cfg.attachments.add()
        replacement.name, replacement.kind = 'SDBarrel', 'silencer'
        replacement.mesh_object = self.mesh('SD barrel', 'Weapon', (0, 4, 0))
        replacement.hide_default_mesh = refs.token(cfg.attachments[0])
        cfg.keep_upgrades = False
        cfg.upgrades.clear()
        upgrade = cfg.upgrades.add()
        upgrade.name, upgrade.attachments = 'SDBarrel', refs.token(replacement)
        upgrade.replace_default_mesh = 'GunOldProject_AttachStandardBarrel'
        self.mount(replacement.socket)
        for family in ('inventory', 'upgrade'):
            scene = inventory.ensure_scene(bpy.context, self.source, family)
            for index, expected in (
                    (0, {self.body, self.full, self.silencer, self.laser}),
                    (1, {self.body, self.full, self.silencer, self.laser}),
                    (2, {self.body, self.full, replacement.mesh_object})):
                with self.subTest(family=family, attachment=index):
                    selected = cfg.attachments[index].mesh_object
                    def cancelled(**kwargs):
                        visible = {obj['arsenal_inventory_source']: obj
                                   for obj in scene.arsenal_inventory.geometry.objects if not obj.hide_render}
                        self.assertEqual(set(visible), expected)
                        for original, obj in visible.items():
                            is_holdout = any(material and material.use_nodes and any(
                                node.type == 'HOLDOUT' for node in material.node_tree.nodes)
                                for material in obj.data.materials)
                            self.assertEqual(is_holdout, original != selected)
                        return {'CANCELLED'}
                    stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(
                        render=SimpleNamespace(render=cancelled)))
                    with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
                        with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                            inventory.render_preview(bpy.context, self.source, family, attachment_index=index)
        self.assertNotIn('Arsenal Render Holdout', bpy.data.materials)

    def test_default_layer_pixels_follow_depth_from_both_render_directions(self):
        cfg = self.source.arsenal_cfg
        self.silencer.location, self.laser.location = (5, 0, 0), (5, 2, 0)
        for name, kind, mesh in (('Handguard', 'handguard', self.silencer),
                                 ('Barrel', 'barrel', self.laser)):
            item = cfg.attachments.add()
            item.name, item.kind, item.mesh_object, item.preinstalled = name, kind, mesh, True
            item.socket = 'SilencerMuzzleSocket'
        self.mount(item.socket)
        for family, position, direction, front in (
                ('inventory', (5, -10, 0), (0, 1, 0), 0),
                ('upgrade', (5, 12, 0), (0, -1, 0), 1)):
            scene = inventory.ensure_scene(bpy.context, self.source, family)
            camera = getattr(scene.arsenal_inventory, family + '_camera')
            camera.data.type, camera.data.ortho_scale = 'ORTHO', 2
            camera.location = position
            camera.rotation_euler = Vector(direction).to_track_quat('-Z', 'Y').to_euler()
            for index in (0, 1):
                with self.subTest(family=family, attachment=index), patch.object(
                        inventory, 'canvas_size', return_value=(128, 128)):
                    image = inventory.render_preview(bpy.context, self.source, family, attachment_index=index)
                    alpha = image.pixels[4 * (64 * 128 + 64) + 3]
                    if index == front:
                        self.assertGreater(alpha, 0.95)
                    else:
                        self.assertLess(alpha, 0.05)

    def test_stock_attachment_layers_share_camera_and_holdouts(self):
        cfg = self.source.arsenal_cfg
        cfg.allow_silencer = True
        cfg.stock_silencer_images.mesh_object = self.silencer
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory
        self.assertNotIn(self.silencer, {
            obj['arsenal_inventory_source'] for obj in state.geometry.objects if not obj.hide_render})
        for family in ('inventory', 'upgrade'):
            scene = inventory.ensure_scene(bpy.context, self.source, family)
            state = scene.arsenal_inventory
            def cancelled(**kwargs):
                visible = {obj['arsenal_inventory_source'] for obj in state.geometry.objects
                           if not obj.hide_render}
                self.assertEqual(visible, {self.body, self.full, self.silencer})
                self.assertEqual(scene.camera, state.upgrade_camera if family == 'upgrade'
                                 else state.inventory_camera)
                self.assertEqual((scene.render.resolution_x, scene.render.resolution_y), inventory.SIZES[family])
                return {'CANCELLED'}
            stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(render=cancelled)))
            with patch.object(inventory, 'sync_geometry'), patch.object(inventory, 'bpy', stub):
                with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                    inventory.render_preview(bpy.context, self.source, family, stock_attachment='silencer')

    def test_stock_layer_selection_export_clearing_and_custom_replacement(self):
        cfg = self.source.arsenal_cfg
        cfg.allow_silencer = True
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'stock.png')
            image = bpy.data.images.new('Stock source', width=10, height=10, alpha=True)
            image.file_format = 'PNG'
            image.save(filepath=path)
            for family in ('inventory', 'upgrade'):
                self.assertEqual(bpy.ops.arsenal.inventory_image_file(
                    filepath=path, family=family, stock_attachment='silencer',
                    magazine_index=-1, attachment_index=-1, upgrade_index=-1), {'FINISHED'})
                target, prop = inventory.image_target(self.source, -1, family, stock_attachment='silencer')
                self.assertEqual(tuple(getattr(target, prop).size), inventory.SIZES[family])
            info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                    'output_root': folder, 'magazines': [], 'attachments': []}
            entries = inventory.export_images(info)
            self.assertEqual(len(entries), 2)
            self.assertTrue(all(entry['sid'] == 'EN_Silen_2' and 'StockSilencer' in entry['asset']
                                for entry in entries))
            self.assertEqual(bpy.ops.arsenal.inventory_image(
                family='inventory', stock_attachment='silencer', clear=True,
                magazine_index=-1, attachment_index=-1), {'FINISHED'})
            self.assertIsNone(cfg.stock_silencer_images.inventory_image)
            self.assertEqual(len(inventory.export_images(info)), 1)
            custom = cfg.attachments.add()
            custom.kind = 'silencer'
            self.assertEqual(inventory.export_images(info), [])
            with self.assertRaisesRegex(RuntimeError, 'Enable this stock attachment'):
                inventory.image_target(self.source, -1, 'inventory', stock_attachment='silencer')

    def test_exported_pngs_and_cfg_references_match_without_using_old_files(self):
        cfg = self.source.arsenal_cfg
        cfg.inventory_image = bpy.data.images.new('Export body', width=258, height=128, alpha=True)
        magazine = cfg.magazines[1]
        magazine.inventory_image = bpy.data.images.new('Export magazine', width=258, height=128, alpha=True)
        magazine.standalone_image = bpy.data.images.new('Export standalone', width=128, height=128, alpha=True)
        info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'Test', 'mount': '/TestMod',
                'player_sid': 'GunTest_Player', 'parts': [],
                'magazines': weapon_cfg.collect_magazines(cfg, [])}
        for item in info['magazines']:
            item['socket'] = 'jnt_magazine'
        with tempfile.TemporaryDirectory() as folder:
            info['output_root'] = folder
            entries = inventory.export_images(info)
            self.assertEqual(len(entries), 3)
            self.assertEqual(inventory.image_asset(info, 'body', 'upgrade'),
                             inventory.image_asset(info, 'body', 'inventory') + '_upgrade')
            for entry, size in zip(entries, ((258, 128), (258, 128), (128, 128))):
                path = os.path.join(folder, entry['file'])
                self.assertTrue(os.path.isfile(path))
                loaded = bpy.data.images.load(path)
                self.assertEqual(tuple(loaded.size), size)
                self.assertEqual(loaded.channels, 4)
                self.assertTrue(entry['asset'].startswith('/TestMod/UI/Arsenal/Test/'))
            reference = weapon_cfg.image_reference(info, magazine, 'inventory', 'MagExtended')
            self.assertIn(entries[1]['asset'], reference)
            self.assertIn(f'Icon = {weapon_cfg.image_reference(info, cfg, "inventory", "body")}',
                          weapon_cfg.weapon_prototypes(info))
            self.assertIn(f'WeaponSpecificIcon = {reference}', weapon_cfg.general_setup(info))
            self.assertIn(f'Icon = {weapon_cfg.image_reference(info, magazine, "standalone", "MagExtended")}',
                          weapon_cfg.attach_prototypes(info))
            magazine.inventory_image = None
            self.assertEqual(weapon_cfg.image_reference(info, magazine, 'inventory', 'MagExtended'), '')
            self.assertEqual(len(inventory.export_images(info)), 2)
            cfg.inventory_image.scale(8, 8)
            with self.assertRaisesRegex(RuntimeError, 'Re-render'):
                inventory.export_images(info)

    def test_holdout_really_masks_hidden_attachment_pixels(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        state = scene.arsenal_inventory
        state.inventory_camera.rotation_euler = (0, 0, 0)
        state.inventory_camera.location = (0, 0, 10)
        state.inventory_camera.data.type = 'ORTHO'
        state.inventory_camera.data.ortho_scale = 4
        scene.render.film_transparent = False
        state.standalone_camera.rotation_euler = (0, 0, 0)
        state.standalone_camera.location = (0, 0, 10)
        state.standalone_camera.data.type = 'ORTHO'
        state.standalone_camera.data.ortho_scale = 4
        # Put the magazine directly behind the weapon body from the Standard camera.
        self.extended.location = (0, 0, -2)
        bpy.context.view_layer.update()
        layer = inventory.render_preview(bpy.context, self.source, 'inventory', 1)
        standalone = inventory.render_preview(bpy.context, self.source, 'standalone', 1)
        self.assertLess(max(list(layer.pixels)[3::4]), 0.01)
        self.assertGreater(max(list(standalone.pixels)[3::4]), 0.9)
        self.assertEqual(state.inventory_camera.location, Vector((0, 0, 10)))
        self.assertFalse(scene.render.film_transparent)

    def test_import_manifest_exports_ui_and_attachment_localization_together(self):
        cfg = self.source.arsenal_cfg
        cfg.inventory_image = bpy.data.images.new('Export body', width=258, height=128, alpha=True)
        item = cfg.attachments.add()
        item.name, item.mesh_object, item.kind = 'Quiet', self.silencer, 'silencer'
        item.text_name = 'Quiet silencer'
        item.upgrade_image = bpy.data.images.new('Upgrade silencer', width=1940, height=800, alpha=True)
        magazine = cfg.magazines[1]
        magazine.use_existing, magazine.existing_sid = True, 'SharedMagazine30'
        magazine.text_name = 'Must not be exported'
        magazine.inventory_image = bpy.data.images.new('Magazine icon', width=258, height=128, alpha=True)
        magazine.upgrade_image = bpy.data.images.new('Magazine upgrade', width=1940, height=800, alpha=True)
        magazine.standalone_image = bpy.data.images.new('Owner icon', width=1, height=1, alpha=True)
        self.source.arsenal_export.unreal_mount = 'TestMod'
        info = {'cfg': cfg, 'sid': 'GunTest', 'weapon_id': 'test', 'mod': 'TestMod', 'mount': '/TestMod',
                'world_mesh': "StaticMesh'/TestMod/SM_test.SM_test'",
                'magazines': [weapon_cfg.collect_magazines(cfg, [])[1]], 'attachments': [
                    {'settings': item, 'sid': 'GunTest_AttachQuiet', 'name': 'Quiet', 'kind': 'silencer'}]}
        with tempfile.TemporaryDirectory() as folder:
            info['output_root'] = folder
            self.source.arsenal_export.output_folder = folder
            donor_root = Path(folder, 'donor')
            donor_root.joinpath('Textures').mkdir(parents=True)
            image = bpy.data.images.new('SM_smg_vip_D', 2, 2)
            image.filepath_raw = str(donor_root / 'Textures' / 'SM_smg_vip_D.png')
            image.file_format = 'PNG'
            image.save()
            bpy.data.images.remove(image)
            (donor_root / 'materials.json').write_text(
                json.dumps({'MI_smg_vip': {'Diffuse_VT': 'Textures/SM_smg_vip_D.png'}}), encoding='utf-8')
            material = bpy.data.materials.new('MI_smg_vip')
            self.body.data.materials.append(material)
            import_weapon.apply_materials(str(donor_root), [self.body])
            del material['arsenal_template_material']
            self.source.stalker2_animation_importer.animation_root = str(donor_root)
            static = os.path.join(folder, 'SM_Test.fbx')
            Path(static).touch()
            animations = Path(folder, '_STALKER2', 'Animations', 'Weapons', 'pt', 'test', 'AnimSequences', 'fp')
            animations.mkdir(parents=True)
            fresh = animations / 'AS_test_fp_idle.fbx'
            fresh.touch()
            (animations / 'AS_test_fp_stale_reload.fbx').touch()
            world_sockets = {'version': 1, 'units': 'cm', 'mesh': '/TestMod/SM_test',
                             'entries': [{'name': 'jnt_magazine', 'location': [0, 0, -3],
                                          'rotation': [0, 0, 0], 'scale': [1, 1, 1]}]}
            with patch.object(export_unreal.static_mesh, 'world_mesh_sockets',
                              return_value=world_sockets), \
                    patch.object(export_unreal.animation_export, '_build_static_plan', return_value=(
                    self.rig, None, {}, [('test', 'SM_Test', static)])), \
                    patch.object(export_unreal.animation_export, 'weapon_name', return_value='test'), \
                    patch.object(export_unreal.static_mesh, 'plan_static_meshes', return_value=('test', [])), \
                    patch.object(export_unreal.static_mesh, 'classify_meshes', return_value=(self.body, [], [])), \
                    patch.object(export_unreal.export_skeleton, 'plan_skeleton', side_effect=ValueError('no donor')), \
                    patch.object(weapon_cfg, 'build_context', return_value=info):
                export_unreal.write_unreal_import(bpy.context, animation_paths=[str(fresh)])
                with self.assertRaisesRegex(RuntimeError, 'Fresh animation files are missing'):
                    export_unreal.write_unreal_import(bpy.context, animation_paths=[str(fresh) + '.missing'])
            manifest = json.loads(Path(folder, 'import_test.json').read_text(encoding='utf-8'))
            self.assertEqual(len(manifest['ui_images']), 4)
            self.assertEqual(manifest['game_materials'], ['MI_smg_vip'])
            self.assertEqual(manifest['materials'], [])
            self.assertEqual(manifest['textures'], [])
            self.assertEqual(manifest['animations']['player'], [])
            self.assertEqual(manifest['animations']['weapon'], [fresh.relative_to(folder).as_posix()])
            self.assertEqual(manifest['world_mesh_sockets'], world_sockets)
            self.assertEqual(manifest['magazines'], [
                {'sid': 'SharedMagazine30', 'name': 'Extended', 'preinstalled': False}])
            self.assertEqual(len(manifest['localization']), 1)
            self.assertEqual(manifest['localization'][0]['SID'], 'sid_items_GunTest_AttachQuiet_name')
            self.assertTrue(Path(folder, 'import_test.py').is_file())
            script = Path(folder, 'import_test.py').read_text(encoding='utf-8')
            self.assertIn('def import_ui_images', script)
            self.assertEqual(manifest['setup']['weapon'], 'test')
            self.assertEqual(manifest['setup']['mod'], 'TestMod')
            self.assertFalse(manifest['setup']['export'])
            self.assertFalse(manifest['setup']['dry_run'])
            self.assertEqual(manifest['distribution']['weapon'], 'test')
            self.assertEqual(manifest['distribution']['mod'], 'TestMod')
            parsed = ast.parse(script)
            composer = next(ast.literal_eval(node.value) for node in parsed.body
                            if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == 'DISTRIBUTION_SOURCE'
                                    for target in node.targets))
            compile(composer, 'embedded_distribution', 'exec')
            defaults = next(ast.literal_eval(node.value) for node in parsed.body
                            if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == 'DISTRIBUTION_DEFAULTS'
                                    for target in node.targets))
            self.assertIn('pistols', defaults)
            embedded = next(ast.literal_eval(node.value) for node in parsed.body
                            if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == 'SETUP_SOURCE'
                                    for target in node.targets))
            self.assertIn('def ensure_mod_assets', embedded)
            self.assertNotIn("if unreal is not None or __name__", embedded)
            setup_ast = ast.parse(embedded)
            patcher = next(ast.literal_eval(node.value) for node in setup_ast.body
                           if isinstance(node, ast.Assign)
                           and any(isinstance(target, ast.Name) and target.id == 'PATCHER_SOURCE'
                                   for target in node.targets))
            compile(patcher, 'embedded_patcher', 'exec')
        self.assertIsNotNone(magazine.inventory_image)
        for family in ('inventory', 'upgrade'):
            self.assertEqual(inventory.image_target(self.source, 1, family),
                             (magazine, f'{family}_image'))
        with self.assertRaisesRegex(RuntimeError, 'owning item'):
            inventory.image_target(self.source, 1, 'standalone')

    def test_render_recreates_deleted_scene_without_manual_setup(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        bpy.data.scenes.remove(scene, do_unlink=True)
        self.assertIsNone(self.source.arsenal_inventory.render_scene)

        def cancelled(**kwargs):
            recreated = self.source.arsenal_inventory.render_scene
            self.assertIsNotNone(recreated)
            self.assertEqual(recreated.arsenal_inventory.source_scene, self.source)
            self.assertTrue(recreated.arsenal_inventory.geometry.objects)
            self.assertEqual(recreated.camera, recreated.arsenal_inventory.standalone_camera)
            for family in inventory.CAMERAS:
                self.assertEqual(getattr(recreated.arsenal_inventory, f'{family}_camera').data.clip_start, 1.0)
            return {'CANCELLED'}

        stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(render=cancelled)))
        with patch.object(inventory, 'bpy', stub):
            with self.assertRaisesRegex(RuntimeError, 'Inventory render was cancelled'):
                bpy.ops.arsenal.inventory_image(family='standalone', magazine_index=1)
        self.assertEqual(bpy.context.scene, self.source)
        self.assertEqual(self.source.frame_current, 37)

    def test_render_from_manually_selected_scene_refreshes_geometry_and_preserves_cameras(self):
        scene = inventory.ensure_scene(bpy.context, self.source)
        bpy.context.window.scene = scene
        self.body.data.vertices[0].co.x += 2
        state = scene.arsenal_inventory
        state.inventory_camera.location.x += 7
        scene.view_layers[inventory.LAYER_NAME].update()
        cameras = {family: getattr(state, f'{family}_camera').matrix_world.copy()
                   for family in inventory.CAMERAS}

        def cancelled(**kwargs):
            clone = next(obj for obj in state.geometry.objects if obj['arsenal_inventory_source'] == self.body)
            self.assertEqual(clone.data.vertices[0].co, self.body.data.vertices[0].co)
            self.assertEqual(scene.camera, state.inventory_camera)
            return {'CANCELLED'}

        stub = SimpleNamespace(data=bpy.data, ops=SimpleNamespace(render=SimpleNamespace(render=cancelled)))
        with patch.object(inventory, 'bpy', stub):
            with self.assertRaisesRegex(RuntimeError, 'Inventory render was cancelled'):
                bpy.ops.arsenal.inventory_image(family='inventory')
        for family, matrix in cameras.items():
            self.assertEqual(getattr(state, f'{family}_camera').matrix_world, matrix)
        self.assertEqual(bpy.context.scene, scene)
        self.assertEqual(self.source.frame_current, 37)

    def test_import_rigged_weapon_creates_render_scene(self):
        del self.rig[import_weapon.RIG_MARKER]
        with patch.object(import_weapon, 'find_donor_files', return_value=('skeleton.fbx', [])), \
                patch.object(import_weapon, '_import_skeleton', return_value=self.rig), \
                patch.object(import_weapon, '_import_parts', return_value=(self.body, {}, [])), \
                patch.object(import_weapon, 'apply_bone_shapes'), \
                patch.object(import_weapon, 'find_attachment_files', return_value=[]), \
                patch.object(import_weapon, '_import_attachments', return_value=[self.full, self.empty]), \
                patch.object(weapon_cfg, 'fill_attachment_list'), \
                patch.object(import_weapon, 'apply_materials'), \
                patch.object(inventory, 'ensure_scene', wraps=inventory.ensure_scene) as ensure:
            # The actual skeleton importer sets this marker; expose it after the duplicate-import guard.
            def mark_rig(*args):
                self.rig[import_weapon.RIG_MARKER] = True
                return self.rig

            with patch.object(import_weapon, '_import_skeleton', side_effect=mark_rig):
                import_weapon.import_rigged_weapon(bpy.context, 'unused', 'Test')
        ensure.assert_called_once_with(bpy.context, self.source)
        self.assertIsNotNone(self.source.arsenal_inventory.render_scene)

    def test_real_render_packs_images_and_survives_blend_reload(self):
        self.source.arsenal_cfg.allow_silencer = True
        self.source.arsenal_cfg.stock_silencer_images.mesh_object = self.silencer
        scene = inventory.ensure_scene(bpy.context, self.source)
        inventory.fit_cameras(scene)
        cameras = {family: (getattr(scene.arsenal_inventory, f'{family}_camera').matrix_world.copy(),
                            getattr(scene.arsenal_inventory, f'{family}_camera').data.clip_start,
                            getattr(scene.arsenal_inventory, f'{family}_camera').data.clip_end)
                   for family in inventory.CAMERAS}
        self.assertEqual(bpy.ops.arsenal.inventory_image(family='inventory'), {'FINISHED'})
        body = self.source.arsenal_cfg.inventory_image
        self.assertIsNotNone(self.source.arsenal_cfg.magazines[0].inventory_image.packed_file)
        self.assertEqual(tuple(self.source.arsenal_cfg.magazines[0].inventory_image.size), (258, 128))
        self.assertEqual(tuple(body.size), (258, 128))
        self.assertIsNotNone(body.packed_file)
        self.assertGreater(body.preview_ensure().image_size[0], 0)
        alpha = list(body.pixels)[3::4]
        self.assertGreater(max(alpha), 0.1)
        self.assertLess(min(alpha), 0.01)
        self.assertEqual(self.source.arsenal_cfg.inventory_image, body)
        stock = inventory.render_preview(bpy.context, self.source, 'inventory', stock_attachment='silencer')
        self.assertEqual(tuple(stock.size), (258, 128))
        self.assertIsNotNone(stock.packed_file)
        self.assertEqual(self.source.arsenal_cfg.stock_silencer_images.inventory_image, stock)
        layer = inventory.render_preview(bpy.context, self.source, 'upgrade', 1)
        self.assertEqual(tuple(layer.size), (1940, 800))
        standalone = inventory.render_preview(bpy.context, self.source, 'standalone', 1)
        self.assertEqual(tuple(standalone.size), inventory.SIZES['standalone'])
        self.assertIsNotNone(standalone.packed_file)
        for family, (matrix, near, far) in cameras.items():
            camera = getattr(scene.arsenal_inventory, f'{family}_camera')
            if family != 'standalone':
                self.assertEqual(camera.matrix_world, matrix)
            self.assertEqual((camera.data.clip_start, camera.data.clip_end), (near, far))
        attachment = self.source.arsenal_cfg.attachments.add()
        attachment.name, attachment.mesh_object, attachment.kind = 'Quiet', self.silencer, 'silencer'
        attachment.text_name = 'Quiet silencer'
        attachment.text_language = 'fr'
        attachment.text_name = 'Silencieux'
        self.source.arsenal_cfg.magazines[1].text_name = 'Extended magazine'
        self.assertEqual(self.source.frame_current, 37)
        self.assertEqual(self.source.render.resolution_x, 333)
        self.assertEqual(bpy.context.scene, self.source)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'inventory_round_trip.blend')
            bpy.data.libraries.write(path, {self.source})
            with bpy.data.libraries.load(path, link=False) as (_available, loaded):
                loaded.scenes = [self.source.name]
            restored = loaded.scenes[0]
            self.assertIsNotNone(restored.arsenal_cfg.inventory_image.packed_file)
            self.assertGreater(restored.arsenal_cfg.inventory_image.preview_ensure().image_size[0], 0)
            self.assertIsNotNone(restored.arsenal_cfg.magazines[1].standalone_image.packed_file)
            self.assertIsNotNone(restored.arsenal_cfg.stock_silencer_images.inventory_image.packed_file)
            self.assertEqual(tuple(restored.arsenal_cfg.stock_silencer_images.inventory_image.size), (258, 128))
            self.assertIsNotNone(restored.arsenal_cfg.stock_silencer_images.mesh_object)
            self.assertEqual(restored.arsenal_inventory.render_scene.arsenal_inventory.source_scene, restored)
            self.assertNotEqual(restored.arsenal_inventory.render_scene, scene)
            self.assertEqual(restored.arsenal_cfg.attachments[0].text_name, 'Silencieux')
            self.assertEqual(restored.arsenal_cfg.attachments[0].texts[0].name, 'Quiet silencer')
            self.assertEqual(restored.arsenal_cfg.magazines[1].text_name, 'Extended magazine')
        result = bpy.ops.arsenal.inventory_image(family='inventory', clear=True)
        self.assertEqual(result, {'FINISHED'})
        self.assertIsNone(self.source.arsenal_cfg.inventory_image)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
