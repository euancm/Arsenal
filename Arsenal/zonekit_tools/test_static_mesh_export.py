"""Run with Blender; uses only a disposable scene, no weapon project or exports:
blender --background --factory-startup --python-exit-code 1 --python test_static_mesh_export.py
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from stalker2_arsenal import export_static_mesh as meshes


class WorldMeshTests(unittest.TestCase):
    def setUp(self):
        self.scene = bpy.data.scenes.new('WorldMeshTest')
        self.objects = []
        self.addCleanup(self.cleanup)
        self.rig = bpy.data.objects.new('TestRig', None)
        self.scene.collection.objects.link(self.rig)
        self.objects.append(self.rig)
        self.joints = {'Weapon': 'jnt_offset', 'Bullet': 'jnt_bullet', 'Shell': 'jnt_bullet_shell',
                       'Magazine': 'jnt_magazine'}

    def cleanup(self):
        for obj in self.objects:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None:
                bpy.data.meshes.remove(data)
        bpy.data.scenes.remove(self.scene)

    def mesh(self, name, owners):
        data = bpy.data.meshes.new(name)
        vertices = [(index, corner, 0) for index in range(len(owners)) for corner in range(3)]
        data.from_pydata(vertices, [], [tuple(range(3 * index, 3 * index + 3))
                                       for index in range(len(owners))])
        obj = bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(obj)
        obj.parent = self.rig
        for index, owner in enumerate(owners):
            group = obj.vertex_groups.get(owner) or obj.vertex_groups.new(name=owner)
            group.add(list(range(index * 3, index * 3 + 3)), 1.0, 'REPLACE')
        self.objects.append(obj)
        return obj

    def test_replacement_static_plan_is_namespaced_even_with_vanilla_or_artist_mesh_names(self):
        main = self.mesh('udp', ['Weapon', 'Bullet', 'Shell'])
        self.mesh('SM_pt_udp_mag_full', ['Magazine'])
        scene = SimpleNamespace(
            objects=self.scene.objects,
            arsenal_cfg=SimpleNamespace(replace_base_weapon=True, attachments=[],
                                        texts=[SimpleNamespace(language='en', name='UDP')]),
            arsenal_export=SimpleNamespace(unreal_mount='TestMod'),
            stalker2_animation_importer=SimpleNamespace(weapon_name='udp'))
        for object_name in ('udp', 'HandAuthored'):
            with self.subTest(object_name=object_name):
                main.name = object_name
                name, plan = meshes.plan_static_meshes(self.rig, self.joints, 'pistol', r'C:\export', scene)
                self.assertEqual(name, 'arsenal_testmod_udp')
                self.assertTrue(all(name in stem for _label, stem, _path in plan))
                self.assertTrue(all(f'{os.sep}p_{name}{os.sep}' in path
                                    for _label, _stem, path in plan))
                self.assertIn('SM_arsenal_testmod_udp', [stem for _label, stem, _path in plan])

    def test_plan_excludes_only_world_ammunition(self):
        main = self.mesh('custom', ['Weapon', 'Bullet', 'Shell'])
        bullet = self.mesh('round', ['Bullet'])
        shell = self.mesh('case', ['Shell'])
        magazine = self.mesh('mag_full', ['Magazine'])
        _name, plan = meshes.plan_static_meshes(self.rig, self.joints, 'pistol', 'C:\\export', self.scene)
        labels = {label for label, _stem, _path in plan}
        self.assertIn(meshes.WORLD_PREFIX + main.name, labels)
        self.assertIn(meshes.WORLD_PREFIX + magazine.name, labels)
        for obj in (bullet, shell):
            self.assertIn(obj.name, labels)
            self.assertNotIn(meshes.WORLD_PREFIX + obj.name, labels)
        self.assertTrue({'Bullet', 'Shell'} <= labels)

    def test_world_geometry_removes_embedded_bullets_and_shells(self):
        main = self.mesh('custom', ['Weapon', 'Bullet', 'Shell'])
        bone = SimpleNamespace(head_local=Vector((0, 0, 0)))
        rig = SimpleNamespace(matrix_world=self.rig.matrix_world, data=SimpleNamespace(bones={'Weapon': bone}))
        part, _materials = meshes.extract_whole(rig, self.rig, main, 'Weapon', self.joints)
        try:
            self.assertEqual(len(part.faces), 1)
            self.assertEqual(len(part.verts), 3)
        finally:
            part.free()
        part, _materials = meshes.extract_whole(rig, self.rig, main, 'Weapon')
        try:
            self.assertEqual(len(part.faces), 3)
        finally:
            part.free()

    def test_export_jobs_match_the_filtered_plan(self):
        self.mesh('custom', ['Weapon', 'Bullet', 'Shell'])
        self.mesh('round', ['Bullet'])
        self.mesh('case', ['Shell'])
        self.mesh('mag_full', ['Magazine'])
        part = SimpleNamespace(free=lambda: None)
        context = SimpleNamespace(scene=self.scene,
                                  view_layer=SimpleNamespace(objects=SimpleNamespace(active=None)))
        rig = SimpleNamespace(data=SimpleNamespace(bones={'Weapon': object()}))

        def temporary(_context, stem, _pieces):
            return bpy.data.objects.new(stem, bpy.data.meshes.new(stem))

        with patch.object(meshes, 'classify_meshes', return_value=meshes.classify_meshes(
                self.rig, self.scene, self.joints)), \
                patch.object(meshes, 'split_by_bone', return_value={
                    bone: (part, []) for bone in ('Weapon', 'Bullet', 'Shell')}), \
                patch.object(meshes, 'extract_whole', return_value=(part, [])) as extract, \
                patch.object(meshes, 'world_reference', return_value={}), \
                patch.object(meshes, 'create_part_object', side_effect=temporary), \
                patch.object(meshes, 'write_static_mesh'):
            written, skipped = meshes.export_static_meshes(
                context, rig, self.rig, self.joints, 'pistol', 'C:\\export')
        self.assertEqual(len(written), 8)
        self.assertEqual(skipped, [])
        world_calls = [call for call in extract.call_args_list if len(call.args) == 5]
        self.assertEqual([call.args[2].name for call in world_calls], ['custom', 'mag_full'])


    def test_world_magazine_socket_reconstructs_bone_local_mesh_at_rest(self):
        magazine = self.mesh('mag_full', ['Magazine'])
        root = Vector((18, -6, 148))
        head = root + Vector((-1, 2, -3.5))
        rig = SimpleNamespace(
            matrix_world=Matrix.Identity(4),
            data=SimpleNamespace(bones={
                'Weapon': SimpleNamespace(head_local=root),
                'Magazine': SimpleNamespace(head_local=head)}))
        payload = meshes.world_magazine_sockets(
            rig, self.rig, self.joints,
            [{'name': 'Default', 'socket': 'jnt_magazine', 'existing_sid': 'SharedMag'},
             {'name': 'Extended', 'socket': 'jnt_magazine'}],
            '/TestMod/SM_custom')
        self.assertEqual(payload['mesh'], '/TestMod/SM_custom')
        self.assertEqual(len(payload['entries']), 1)
        entry = payload['entries'][0]
        self.assertEqual(entry['name'], 'jnt_magazine')
        self.assertEqual(entry['location'], [-1, -2, -3.5])
        self.assertEqual(entry['rotation'], [0, 0, 0])
        part, _ = meshes.extract_whole(rig, self.rig, magazine, 'Magazine')
        world, _ = meshes.extract_whole(rig, self.rig, magazine, 'Weapon')
        try:
            displacement = Vector((entry['location'][0], -entry['location'][1], entry['location'][2]))
            for local, expected in zip(part.verts, world.verts):
                self.assertLess((local.co + displacement - expected.co).length, 1e-5)
        finally:
            part.free()
            world.free()

    def test_world_magazine_socket_rejects_unmapped_mount(self):
        rig = SimpleNamespace(data=SimpleNamespace(bones={'Weapon': object()}))
        with self.assertRaisesRegex(RuntimeError, 'UnknownMount'):
            meshes.world_magazine_sockets(
                rig, self.rig, self.joints, [{'name': 'Shared', 'socket': 'UnknownMount'}],
                '/TestMod/SM_custom')


class IdleWorldMeshTests(unittest.TestCase):
    def setUp(self):
        self.previous = bpy.context.window.scene
        self.scene = bpy.data.scenes.new('Idle world tests')
        bpy.context.window.scene = self.scene
        self.original = {name: set(getattr(bpy.data, name)) for name in
                         ('objects', 'meshes', 'armatures', 'actions')}
        self.addCleanup(self.cleanup)
        self.rig = bpy.data.objects.new('Idle test rig', bpy.data.armatures.new('Idle test rig'))
        self.scene.collection.objects.link(self.rig)
        bpy.context.view_layer.objects.active = self.rig
        self.rig.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        root = self.rig.data.edit_bones.new('Weapon')
        root.head, root.tail = (0, 0, 2), (0, 1, 2)
        magazine = self.rig.data.edit_bones.new('Magazine')
        magazine.head, magazine.tail, magazine.parent = (0, 10, 1), (0, 11, 1), root
        bpy.ops.object.mode_set(mode='OBJECT')
        root, magazine = self.rig.pose.bones['Weapon'], self.rig.pose.bones['Magazine']
        root.location = (20, 30, 40)
        root.rotation_mode = magazine.rotation_mode = 'XYZ'
        root.rotation_euler.z = 0.6
        magazine.location.y = -10
        magazine.rotation_euler.z = 0.25
        for bone in (root, magazine):
            bone.keyframe_insert('location', frame=-0.5)
            bone.keyframe_insert('rotation_euler', frame=-0.5)
        self.idle = self.rig.animation_data.action
        self.idle.name = 'idle'
        self.rig.animation_data.action = None
        magazine.location = (3, 5, 7)
        magazine.keyframe_insert('location', frame=11)
        self.other = self.rig.animation_data.action
        self.other.name = 'reload'
        self.scene.frame_set(11, subframe=0.25)
        root.scale = (1.2, 1.3, 1.4)
        self.rig.data.pose_position = 'REST'
        data = bpy.data.meshes.new('Idle magazine')
        data.from_pydata([(0, 10, 1), (1, 10, 1), (0, 11, 1)], [], [(0, 1, 2)])
        self.magazine = bpy.data.objects.new('Idle magazine', data)
        self.scene.collection.objects.link(self.magazine)
        self.magazine.parent = self.rig
        self.magazine.vertex_groups.new(name='Magazine').add([0, 1, 2], 1, 'REPLACE')
        self.joints = {'Weapon': 'jnt_offset', 'Magazine': 'jnt_clip_base'}

    def cleanup(self):
        bpy.context.window.scene = self.previous
        for name, old in self.original.items():
            blocks = getattr(bpy.data, name)
            for block in list(blocks):
                if block not in old:
                    blocks.remove(block, do_unlink=True)
        bpy.data.scenes.remove(self.scene)

    def test_idle_world_geometry_and_rotated_magazine_socket_match_without_carrier_motion(self):
        from stalker2_arsenal import weapon_sockets
        reference = meshes.world_reference(self.scene, self.rig, self.rig)
        local, _ = meshes.extract_whole(self.rig, self.rig, self.magazine, 'Magazine')
        world, _ = meshes.extract_whole(
            self.rig, self.rig, self.magazine, 'Weapon', self.joints, reference=reference)
        payload = meshes.world_magazine_sockets(
            self.rig, self.rig, self.joints, [{'socket': 'jnt_clip_base'}], '/TestMod/SM_weapon',
            reference=reference)
        try:
            socket = payload['entries'][0]
            self.assertLess((Vector(socket['location']) - Vector((0, 0, -1))).length, 1e-4)
            self.assertGreater(max(abs(value) for value in socket['rotation']), 10)
            mount = weapon_sockets.socket_matrix(socket)
            for vertex, expected in zip(local.verts, world.verts):
                self.assertLess((mount @ vertex.co - expected.co).length, 1e-4)
        finally:
            local.free()
            world.free()
        self.assertEqual(self.rig.animation_data.action, self.other)
        self.assertEqual(self.rig.data.pose_position, 'REST')
        self.assertEqual((self.scene.frame_current, self.scene.frame_subframe), (11, 0.25))
        self.assertLess((self.rig.pose.bones['Magazine'].location - Vector((3, 5, 7))).length, 1e-5)
        self.assertLess((self.rig.pose.bones['Weapon'].scale - Vector((1.2, 1.3, 1.4))).length, 1e-5)

    def test_missing_idle_and_evaluation_failure_do_not_leave_a_different_action_or_pose(self):
        from stalker2_arsenal import bone_functions
        self.idle.name = 'NotIdle'
        with self.assertRaisesRegex(RuntimeError, 'exactly one.*idle'):
            meshes.world_reference(self.scene, self.rig, self.rig)
        self.idle.name = 'idle'
        with patch.object(bone_functions, 'forced_pose_position', side_effect=RuntimeError('evaluation failed')):
            with self.assertRaisesRegex(RuntimeError, 'evaluation failed'):
                meshes.world_reference(self.scene, self.rig, self.rig)
        self.assertEqual(self.rig.animation_data.action, self.other)
        self.assertEqual(self.rig.data.pose_position, 'REST')
        self.assertEqual((self.scene.frame_current, self.scene.frame_subframe), (11, 0.25))

if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
